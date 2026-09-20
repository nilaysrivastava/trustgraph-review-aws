from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from backend.domain.models import AuditRecord, CaseRecord, Decision, ScanRecord
from backend.repositories.base import ConflictError


def _ddb(value: Any) -> Any:
    return json.loads(json.dumps(value), parse_float=Decimal)


def _plain(value: Any) -> Any:
    return json.loads(json.dumps(value, default=lambda item: float(item) if isinstance(item, Decimal) else str(item)))


def _serialized_item(value: dict[str, Any]) -> dict[str, Any]:
    serializer = TypeSerializer()
    return {key: serializer.serialize(item) for key, item in _ddb(value).items()}


class AwsRepository:
    """Single-table adapter. Request-path reads use GetItem/Query only, never Scan."""

    def __init__(self, table_name: str, bucket_name: str) -> None:
        self.table = boto3.resource("dynamodb").Table(table_name)
        self.s3 = boto3.client("s3")
        self.bucket_name = bucket_name

    def put_sanitized_input(self, scan_id: str, payload: dict[str, Any]) -> str:
        key = f"sanitized-inputs/{scan_id}.json"
        self.s3.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=json.dumps(payload).encode(),
            ContentType="application/json",
            ServerSideEncryption="AES256",
        )
        return key

    def put_scan(self, scan: ScanRecord) -> None:
        item = {
            "PK": f"SCAN#{scan.scanId}",
            "SK": "META",
            "entity": "SCAN",
            "GSI1PK": f"SCANSTATUS#{scan.status}",
            "GSI1SK": f"{scan.createdAt}#{scan.scanId}",
            **scan.model_dump(),
        }
        self.table.put_item(Item=_ddb(item))

    def get_scan(self, scan_id: str) -> ScanRecord | None:
        item = self.table.get_item(Key={"PK": f"SCAN#{scan_id}", "SK": "META"}, ConsistentRead=True).get("Item")
        return (
            ScanRecord.model_validate(
                _plain({key: value for key, value in item.items() if key not in {"PK", "SK", "entity", "GSI1PK", "GSI1SK"}})
            )
            if item
            else None
        )

    def put_case(self, case: CaseRecord) -> None:
        base = case.model_dump(exclude={"recommendation", "decision"})
        base.update(
            PK=f"CASE#{case.caseId}",
            SK="META",
            entity="CASE",
            GSI1PK=f"CASESTATUS#{case.status}",
            GSI1SK=f"{case.createdAt}#{case.caseId}",
            GSI2PK=f"SCAN#{case.scanId}",
            GSI2SK=f"CASE#{case.createdAt}#{case.caseId}",
        )
        recommendation = {
            "PK": f"CASE#{case.caseId}",
            "SK": f"RECOMMENDATION#{case.recommendation.createdAt}",
            "entity": "RECOMMENDATION",
            **case.recommendation.model_dump(),
        }
        try:
            self.table.meta.client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self.table.name,
                            "Item": _serialized_item(base),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self.table.name,
                            "Item": _serialized_item(recommendation),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                ]
            )
        except ClientError as error:
            raise ConflictError("Case already exists") from error

    def get_case(self, case_id: str) -> CaseRecord | None:
        response = self.table.query(KeyConditionExpression=Key("PK").eq(f"CASE#{case_id}"))
        items = response.get("Items", [])
        meta = next((item for item in items if item["SK"] == "META"), None)
        recommendation = next((item for item in items if str(item["SK"]).startswith("RECOMMENDATION#")), None)
        decision = next((item for item in items if str(item["SK"]).startswith("DECISION#")), None)
        if not meta or not recommendation:
            return None
        clean = {key: value for key, value in meta.items() if key not in {"PK", "SK", "entity", "GSI1PK", "GSI1SK", "GSI2PK", "GSI2SK"}}
        clean["recommendation"] = {key: value for key, value in recommendation.items() if key not in {"PK", "SK", "entity"}}
        clean["decision"] = {key: value for key, value in decision.items() if key not in {"PK", "SK", "entity"}} if decision else None
        return CaseRecord.model_validate(_plain(clean))

    def list_cases(
        self,
        limit: int,
        cursor: str | None,
        status: str | None,
        pattern: str | None,
        score_band: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        search: str | None = None,
    ) -> tuple[list[CaseRecord], str | None]:
        # GSI1 partitions by status; callers must supply a bounded status filter.
        status_key = status or "open"
        kwargs: dict[str, Any] = {
            "IndexName": "GSI1",
            "KeyConditionExpression": Key("GSI1PK").eq(f"CASESTATUS#{status_key}"),
            "Limit": limit,
            "ScanIndexForward": False,
        }
        if cursor:
            kwargs["ExclusiveStartKey"] = json.loads(cursor)
        response = self.table.query(**kwargs)
        cases = [
            case
            for item in response.get("Items", [])
            if (case := self.get_case(str(item["caseId"]))) and (not pattern or case.pattern == pattern)
        ]
        if score_band:
            cases = [case for case in cases if _in_score_band(case.score, score_band)]
        if date_from:
            cases = [case for case in cases if case.createdAt >= date_from]
        if date_to:
            cases = [case for case in cases if case.createdAt <= date_to]
        if search:
            needle = search.casefold()
            cases = [case for case in cases if needle in case.caseId.casefold() or needle in case.accountAlias.casefold()]
        return cases, json.dumps(response["LastEvaluatedKey"], default=str) if response.get("LastEvaluatedKey") else None

    def put_decision(self, case_id: str, decision: Decision, expected_version: int) -> CaseRecord:
        decision_item = {"PK": f"CASE#{case_id}", "SK": f"DECISION#{decision.createdAt}", "entity": "DECISION", **decision.model_dump()}
        try:
            self.table.meta.client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self.table.name,
                            "Item": _serialized_item(decision_item),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                    {
                        "Update": {
                            "TableName": self.table.name,
                            "Key": _serialized_item({"PK": f"CASE#{case_id}", "SK": "META"}),
                            "UpdateExpression": "SET #status = :resolved, version = :next, GSI1PK = :gsi",
                            "ConditionExpression": "version = :expected AND attribute_exists(PK)",
                            "ExpressionAttributeNames": {"#status": "status"},
                            "ExpressionAttributeValues": _serialized_item(
                                {
                                    ":resolved": "resolved",
                                    ":next": expected_version + 1,
                                    ":expected": expected_version,
                                    ":gsi": "CASESTATUS#resolved",
                                }
                            ),
                        }
                    },
                ]
            )
        except ClientError as error:
            raise ConflictError("The case changed before this decision was recorded") from error
        case = self.get_case(case_id)
        if case is None:
            raise KeyError(case_id)
        return case

    def put_audit(self, record: AuditRecord) -> None:
        month = record.occurredAt[:7]
        item = {
            "PK": f"AUDIT#{month}",
            "SK": f"{record.occurredAt}#{record.auditId}",
            "entity": "AUDIT",
            "GSI2PK": "AUDIT",
            "GSI2SK": f"{record.occurredAt}#{record.auditId}",
            **record.model_dump(),
        }
        self.table.put_item(Item=_ddb(item), ConditionExpression="attribute_not_exists(PK)")

    def list_audit(
        self,
        limit: int,
        cursor: str | None,
        case_id: str | None,
        actor_id: str | None = None,
        event_type: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> tuple[list[AuditRecord], str | None]:
        kwargs: dict[str, Any] = {
            "IndexName": "GSI2",
            "KeyConditionExpression": Key("GSI2PK").eq("AUDIT"),
            "Limit": limit,
            "ScanIndexForward": False,
        }
        if cursor:
            kwargs["ExclusiveStartKey"] = json.loads(cursor)
        response = self.table.query(**kwargs)
        records = []
        for item in response.get("Items", []):
            clean = {key: value for key, value in item.items() if key not in {"PK", "SK", "entity", "GSI2PK", "GSI2SK"}}
            record = AuditRecord.model_validate(_plain(clean))
            if (
                (not case_id or record.caseId == case_id)
                and (not actor_id or record.actorId == actor_id)
                and (not event_type or record.eventType == event_type)
                and (not date_from or record.occurredAt >= date_from)
                and (not date_to or record.occurredAt <= date_to)
            ):
                records.append(record)
        next_cursor = json.dumps(response["LastEvaluatedKey"], default=str) if response.get("LastEvaluatedKey") else None
        return records, next_cursor

    def claim_idempotency(self, event_id: str, expires_at: int) -> bool:
        try:
            self.table.put_item(
                Item={"PK": f"IDEMPOTENCY#{event_id}", "SK": "META", "expiresAt": expires_at},
                ConditionExpression="attribute_not_exists(PK)",
            )
            return True
        except ClientError:
            return False

    def claim_scan_request(self, request_key: str, scan_id: str, expires_at: int) -> str:
        key = {"PK": f"SCANREQUEST#{request_key}", "SK": "META"}
        try:
            self.table.put_item(
                Item={**key, "scanId": scan_id, "expiresAt": expires_at, "entity": "SCAN_REQUEST"},
                ConditionExpression="attribute_not_exists(PK)",
            )
            return scan_id
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            item = self.table.get_item(Key=key, ConsistentRead=True).get("Item")
            if not item or not item.get("scanId"):
                raise ConflictError("Scan idempotency record is unavailable") from error
            return str(item["scanId"])

    def list_resolved_cases(self, exclude_case_id: str, limit: int) -> list[CaseRecord]:
        cases, _ = self.list_cases(limit + 1, None, "resolved", None)
        return [case for case in cases if case.caseId != exclude_case_id][:limit]

    def all_scans(self) -> list[ScanRecord]:
        output: list[ScanRecord] = []
        for status in ("queued", "running", "succeeded", "failed"):
            response = self.table.query(IndexName="GSI1", KeyConditionExpression=Key("GSI1PK").eq(f"SCANSTATUS#{status}"), Limit=1000)
            for item in response.get("Items", []):
                clean = {key: value for key, value in item.items() if key not in {"PK", "SK", "entity", "GSI1PK", "GSI1SK"}}
                output.append(ScanRecord.model_validate(_plain(clean)))
        return output

    def all_cases(self) -> list[CaseRecord]:
        output: list[CaseRecord] = []
        for status in ("open", "resolved"):
            cases, _ = self.list_cases(1000, None, status, None)
            output.extend(cases)
        return output


def _in_score_band(score: float, band: str) -> bool:
    if band == "low":
        return score < 0.5
    if band == "medium":
        return 0.5 <= score < 0.75
    return score >= 0.75
