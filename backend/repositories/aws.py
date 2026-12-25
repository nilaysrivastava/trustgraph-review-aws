from __future__ import annotations

import copy
import gzip
import json
import random
import time
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr, ConditionBase, Key
from boto3.dynamodb.types import TypeSerializer
from botocore.config import Config
from botocore.exceptions import ClientError
from pydantic import BaseModel

from backend.domain.auth import GUEST_SECONDS
from backend.domain.models import AuditFilter, AuditRecord, CaseFilter, CaseRecord, Decision, ScanRecord
from backend.repositories.base import SCORE_BANDS, TERMINAL, Claim, ConflictError, Counts, decode_cursor, encode_cursor
from backend.shared.clock import utc_now
from model_pipeline.contract import PAIR_LINK_CAP, RELATIONS

KEY_FIELDS = frozenset({"PK", "SK", "entity", "GSI1PK", "GSI1SK", "GSI2PK", "GSI2SK", "expiresAt"})
COUNTER_SHARDS = 10
AUDIT_MONTHS = 24
LAST = "\uffff"
_SERIALIZER = TypeSerializer()


def _to_dynamo(value: Any) -> Any:
    return json.loads(json.dumps(value), parse_float=Decimal)


def _serialize(item: dict[str, Any]) -> dict[str, Any]:
    return {key: _SERIALIZER.serialize(value) for key, value in _to_dynamo(item).items()}


def _number(value: Any) -> int | float:
    if not isinstance(value, Decimal):
        raise TypeError(f"Unexpected DynamoDB value {type(value).__name__}")
    return int(value) if value == value.to_integral_value() else float(value)


def _load[Model: BaseModel](model: type[Model], item: dict[str, Any]) -> Model:
    """Validate through JSON: strict models then accept enum values and keep integers as integers."""
    plain = {key: value for key, value in item.items() if key not in KEY_FIELDS}
    return model.model_validate_json(json.dumps(plain, default=_number))


def _condition_failed(error: ClientError) -> bool:
    """Only a failed condition is a conflict. Throttling and outages must surface as errors so callers retry."""
    if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
        return True
    reasons = error.response.get("CancellationReasons", [])
    return any(reason.get("Code") == "ConditionalCheckFailed" for reason in reasons)


class AwsRepository:
    """DynamoDB single table plus S3 documents. Reads use GetItem and Query, never Scan.

    A guest workspace is part of every partition key and object key, so one guest's query cannot return another's records.
    """

    workspace = ""

    def __init__(self, table_name: str, bucket_name: str) -> None:
        config = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 4, "mode": "adaptive"}, max_pool_connections=32)
        self.table = boto3.resource("dynamodb", config=config).Table(table_name)
        # A plain client: the resource's own client would serialise already-serialised transaction items again.
        self.client = boto3.client("dynamodb", config=config)
        self.s3 = boto3.client("s3", config=config)
        self.bucket_name = bucket_name

    def for_workspace(self, workspace: str) -> AwsRepository:
        scoped = copy.copy(self)
        scoped.workspace = workspace
        return scoped

    def _key(self, name: str) -> str:
        return f"GUEST#{self.workspace}#{name}" if self.workspace else name

    def _expiry(self) -> dict[str, int]:
        """Guest records delete themselves a day after they are written. Staff records stay."""
        return {"expiresAt": int(time.time()) + GUEST_SECONDS} if self.workspace else {}

    # Documents ---------------------------------------------------------------------------------------------------

    def _object_key(self, scan_id: str, kind: str) -> str:
        return f"guests/{self.workspace}/{kind}/{scan_id}.json.gz" if self.workspace else f"scans/{kind}/{scan_id}.json.gz"

    def put_document(self, scan_id: str, kind: str, payload: dict[str, Any]) -> None:
        self.s3.put_object(
            Bucket=self.bucket_name,
            Key=self._object_key(scan_id, kind),
            Body=gzip.compress(json.dumps(payload, separators=(",", ":")).encode()),
            ContentType="application/json",
            ContentEncoding="gzip",
        )

    def get_document(self, scan_id: str, kind: str) -> dict[str, Any]:
        body = self.s3.get_object(Bucket=self.bucket_name, Key=self._object_key(scan_id, kind))["Body"].read()
        document: dict[str, Any] = json.loads(gzip.decompress(body))
        return document

    # Scans -------------------------------------------------------------------------------------------------------

    def _scan_item(self, scan: ScanRecord) -> dict[str, Any]:
        return {
            "PK": self._key(f"SCAN#{scan.scanId}"),
            "SK": "META",
            "entity": "SCAN",
            "GSI1PK": self._key(f"SCANMONTH#{scan.createdAt[:7]}"),
            "GSI1SK": f"{scan.createdAt}#{scan.scanId}",
            # Nodes and edges can exceed DynamoDB's 400 KB item limit, so they live in S3.
            **scan.model_dump(mode="json", exclude={"nodes", "edges"}),
            **self._expiry(),
        }

    def create_scan(self, scan: ScanRecord) -> None:
        self._write_scan(scan, "attribute_not_exists(PK)", "scans.created", "Scan already exists")

    def update_scan(self, scan: ScanRecord) -> None:
        if scan.status == "succeeded":
            self.put_document(scan.scanId, "graph", {"nodes": scan.nodes, "edges": scan.edges})
        condition = "attribute_exists(PK) AND NOT #status IN (:succeeded, :failed)"
        self._write_scan(scan, condition, f"scans.{scan.status}" if scan.status in TERMINAL else None, "The scan is already finished")

    def _write_scan(self, scan: ScanRecord, condition: str, counter: str | None, conflict: str) -> None:
        put: dict[str, Any] = {"TableName": self.table.name, "Item": _serialize(self._scan_item(scan)), "ConditionExpression": condition}
        if "#status" in condition:
            put["ExpressionAttributeNames"] = {"#status": "status"}
            put["ExpressionAttributeValues"] = _serialize({":succeeded": "succeeded", ":failed": "failed"})
        self._transact([{"Put": put}, *([self._count(counter)] if counter else [])], conflict)

    def get_scan(self, scan_id: str) -> ScanRecord | None:
        item = self.table.get_item(Key={"PK": self._key(f"SCAN#{scan_id}"), "SK": "META"}, ConsistentRead=True).get("Item")
        if not item:
            return None
        scan = _load(ScanRecord, item)
        return scan.model_copy(update=self.get_document(scan_id, "graph")) if scan.status == "succeeded" else scan

    def recent_scans(self, limit: int) -> list[ScanRecord]:
        items: list[dict[str, Any]] = []
        for month in _months_back(None, None, 3):
            condition = Key("GSI1PK").eq(self._key(f"SCANMONTH#{month}"))
            items += self.table.query(IndexName="GSI1", KeyConditionExpression=condition, ScanIndexForward=False, Limit=limit)["Items"]
            if len(items) >= limit:
                break
        return [_load(ScanRecord, item) for item in items[:limit]]

    # Cases -------------------------------------------------------------------------------------------------------

    def create_case(self, case: CaseRecord, audit: AuditRecord) -> bool:
        key = self._key(f"CASE#{case.caseId}")
        meta = {
            "PK": key,
            "SK": "META",
            "entity": "CASE",
            "GSI1PK": self._key(f"CASESTATUS#{case.status}"),
            "GSI1SK": f"{case.createdAt}#{case.caseId}",
            **case.model_dump(mode="json"),
        }
        recommendation = {"PK": key, "SK": "RECOMMENDATION", "entity": "RECOMMENDATION", **case.recommendation.model_dump(mode="json")}
        writes = [self._insert(meta), self._insert(recommendation), self._insert(self._audit_item(audit)), self._count("cases.open")]
        try:
            self._transact(writes, "Case already exists")
        except ConflictError:
            return False
        return True

    def get_case(self, case_id: str) -> CaseRecord | None:
        item = self.table.get_item(Key={"PK": self._key(f"CASE#{case_id}"), "SK": "META"}, ConsistentRead=True).get("Item")
        return _load(CaseRecord, item) if item else None

    def list_cases(self, filters: CaseFilter, limit: int, cursor: str | None = None) -> tuple[list[CaseRecord], str | None]:
        conditions: list[ConditionBase] = []
        if filters.pattern:
            conditions.append(Attr("pattern").eq(filters.pattern))
        if filters.scoreBand:
            low, high = SCORE_BANDS[filters.scoreBand]
            conditions.append(Attr("score").gte(Decimal(str(low))) & Attr("score").lt(Decimal(str(high))))
        if filters.search:
            needle = filters.search.lower()
            conditions.append(Attr("caseId").contains(needle) | Attr("accountAlias").contains(needle))
        before = decode_cursor(cursor)
        found: list[dict[str, Any]] = []
        # One partition per status. Without a status filter both are read and merged newest first.
        for status in [filters.status] if filters.status else ["open", "resolved"]:
            partition = ("GSI1", "GSI1PK", "GSI1SK", self._key(f"CASESTATUS#{status}"))
            found += self._newest(partition, conditions, filters.dateFrom, filters.dateTo, before, limit + 1)
        found.sort(key=lambda item: str(item["GSI1SK"]), reverse=True)
        return [_load(CaseRecord, item) for item in found[:limit]], _next_cursor(found, limit, "GSI1SK")

    def record_decision(self, case: CaseRecord, decision: Decision, audit: AuditRecord) -> CaseRecord:
        updated = case.model_copy(update={"decision": decision, "status": "resolved", "version": case.version + 1})
        key = self._key(f"CASE#{case.caseId}")
        history = {
            "PK": key,
            "SK": f"DECISION#{updated.version:06d}",
            "entity": "DECISION",
            **decision.model_dump(mode="json"),
        }
        update = {
            "TableName": self.table.name,
            "Key": _serialize({"PK": key, "SK": "META"}),
            "UpdateExpression": "SET #status = :status, #version = :next, decision = :decision, GSI1PK = :partition",
            "ConditionExpression": "#version = :expected",
            "ExpressionAttributeNames": {"#status": "status", "#version": "version"},
            "ExpressionAttributeValues": _serialize(
                {
                    ":status": "resolved",
                    ":next": updated.version,
                    ":expected": case.version,
                    ":decision": decision.model_dump(mode="json"),
                    ":partition": self._key("CASESTATUS#resolved"),
                }
            ),
        }
        changes = {f"decisions.{decision.decision.value}": 1}
        if case.decision:
            changes[f"decisions.{case.decision.decision.value}"] = changes.get(f"decisions.{case.decision.decision.value}", 0) - 1
        else:
            changes |= {"cases.open": -1, "cases.resolved": 1}
        self._transact(
            [{"Update": update}, self._insert(history), self._insert(self._audit_item(audit)), self._count(changes=changes)],
            "The case changed before this decision was recorded",
        )
        return updated

    # Audit -------------------------------------------------------------------------------------------------------

    def _audit_item(self, record: AuditRecord) -> dict[str, Any]:
        sort_key = f"{record.occurredAt}#{record.auditId}"
        partition = self._key(f"AUDIT#{record.occurredAt[:7]}")
        item = {"PK": partition, "SK": sort_key, "entity": "AUDIT", **record.model_dump(mode="json")}
        if record.caseId:
            item |= {"GSI2PK": self._key(f"AUDITCASE#{record.caseId}"), "GSI2SK": sort_key}
        return item

    def put_audit(self, record: AuditRecord) -> None:
        self._transact([self._insert(self._audit_item(record))], "Audit event already exists")

    def list_audit(self, filters: AuditFilter, limit: int, cursor: str | None = None) -> tuple[list[AuditRecord], str | None]:
        conditions: list[ConditionBase] = []
        if filters.actorId:
            conditions.append(Attr("actorId").eq(filters.actorId))
        if filters.eventType:
            conditions.append(Attr("eventType").eq(filters.eventType))
        before = decode_cursor(cursor)
        found: list[dict[str, Any]] = []
        if filters.caseId:
            partitions = [("GSI2", "GSI2PK", "GSI2SK", self._key(f"AUDITCASE#{filters.caseId}"))]
        else:
            newest = min((bound for bound in (before, filters.dateTo) if bound), default=None)
            months = _months_back(newest, filters.dateFrom, AUDIT_MONTHS)
            partitions = [("", "PK", "SK", self._key(f"AUDIT#{month}")) for month in months]
        for partition in partitions:
            found += self._newest(partition, conditions, filters.dateFrom, filters.dateTo, before, limit + 1 - len(found))
            if len(found) > limit:
                break
        return [_load(AuditRecord, item) for item in found[:limit]], _next_cursor(found, limit, "SK")

    # Idempotency claims ------------------------------------------------------------------------------------------

    def claim(self, key: str, claim: Claim, now: int, expires_at: int) -> Claim | None:
        address = {"PK": self._key(f"CLAIM#{key}"), "SK": "META"}
        item = {**address, "scanId": claim.scan_id, "fingerprint": claim.fingerprint, "expiresAt": expires_at}
        try:
            # TTL deletion can lag by days, so an expired claim is also free to take.
            self.table.put_item(Item=item, ConditionExpression=Attr("PK").not_exists() | Attr("expiresAt").lte(now))
            return None
        except ClientError as error:
            if not _condition_failed(error):
                raise
        existing = self.table.get_item(Key=address, ConsistentRead=True).get("Item")
        if not existing:
            raise ConflictError("The request is being retried concurrently")
        return Claim(str(existing["scanId"]), str(existing["fingerprint"]))

    def extend_claim(self, key: str, expires_at: int) -> None:
        self.table.update_item(
            Key={"PK": self._key(f"CLAIM#{key}"), "SK": "META"},
            UpdateExpression="SET expiresAt = :expires",
            ExpressionAttributeValues={":expires": expires_at},
        )

    def release(self, key: str) -> None:
        self.table.delete_item(Key={"PK": self._key(f"CLAIM#{key}"), "SK": "META"})

    def take(self, allowance: str, limit: int, expires_at: int) -> bool:
        if limit < 1:
            return False  # the condition below always lets the first one through
        try:
            self.table.update_item(
                Key={"PK": self._key(f"ALLOWANCE#{allowance}"), "SK": "META"},
                UpdateExpression="ADD taken :one SET expiresAt = :expires",
                ConditionExpression=Attr("taken").not_exists() | Attr("taken").lt(limit),
                ExpressionAttributeValues={":one": 1, ":expires": expires_at},
            )
            return True
        except ClientError as error:
            if not _condition_failed(error):
                raise
            return False

    # Identifier history ------------------------------------------------------------------------------------------

    def save_links(self, events: list[dict[str, Any]], expires_at: int) -> None:
        with self.table.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as batch:
            for event in events:
                for relation in RELATIONS:
                    if token := event.get(f"{relation}Token"):
                        key = {"PK": self._key(f"LINK#{relation}#{token}"), "SK": event["accountToken"]}
                        item = {**key, "entity": "LINK", "event": _to_dynamo(event), "expiresAt": expires_at}
                        batch.put_item(Item=item | self._expiry())

    def linked_events(self, events: list[dict[str, Any]], now: int, limit: int) -> list[dict[str, Any]]:
        known = {event["eventId"] for event in events}
        tokens = sorted(
            {(relation, event[f"{relation}Token"]) for event in events for relation in RELATIONS if event.get(f"{relation}Token")}
        )

        def read(entry: tuple[str, str]) -> list[dict[str, Any]]:
            relation, token = entry
            condition = Key("PK").eq(self._key(f"LINK#{relation}#{token}"))
            items: list[dict[str, Any]] = self.table.query(KeyConditionExpression=condition, Limit=PAIR_LINK_CAP[relation])["Items"]
            return [json.loads(json.dumps(item["event"], default=_number)) for item in items if int(item["expiresAt"]) > now]

        with ThreadPoolExecutor(max_workers=24) as pool:
            found = {event["eventId"]: event for batch in pool.map(read, tokens) for event in batch if event["eventId"] not in known}
        return [found[key] for key in sorted(found)][:limit]

    # Counters ----------------------------------------------------------------------------------------------------

    def _count(self, name: str = "", changes: dict[str, int] | None = None) -> dict[str, Any]:
        """Add to one random shard, so concurrent transactions rarely touch the same counter item."""
        amounts = {key: value for key, value in (changes or {name: 1}).items() if value}
        names = {f"#n{index}": key for index, key in enumerate(amounts)}
        values = {f":n{index}": value for index, value in enumerate(amounts.values())}
        expiry = {f":{name}": value for name, value in self._expiry().items()}
        return {
            "Update": {
                "TableName": self.table.name,
                "Key": _serialize({"PK": self._key("COUNTERS"), "SK": f"SHARD#{random.randrange(COUNTER_SHARDS)}"}),
                "UpdateExpression": "ADD "
                + ", ".join(f"#n{index} :n{index}" for index in range(len(amounts)))
                + (" SET expiresAt = :expiresAt" if expiry else ""),
                "ExpressionAttributeNames": names,
                "ExpressionAttributeValues": _serialize(values | expiry),
            }
        }

    def counts(self) -> Counts:
        totals: dict[str, int] = {}
        for item in self.table.query(KeyConditionExpression=Key("PK").eq(self._key("COUNTERS")))["Items"]:
            for name, value in item.items():
                if name not in KEY_FIELDS:
                    totals[name] = totals.get(name, 0) + int(value)

        def group(prefix: str, *names: str) -> dict[str, int]:
            return {name: totals[f"{prefix}.{name}"] for name in names if totals.get(f"{prefix}.{name}")}

        scans = group("scans", "succeeded", "failed")
        unfinished = totals.get("scans.created", 0) - sum(scans.values())
        return Counts(
            scans | ({"running": unfinished} if unfinished else {}), group("cases", "open", "resolved"), group("decisions", "flag", "clear")
        )

    # Helpers -----------------------------------------------------------------------------------------------------

    def _insert(self, item: dict[str, Any]) -> dict[str, Any]:
        stored = _serialize(item | self._expiry())
        return {"Put": {"TableName": self.table.name, "Item": stored, "ConditionExpression": "attribute_not_exists(PK)"}}

    def _transact(self, writes: list[dict[str, Any]], conflict: str) -> None:
        for attempt in range(5):
            try:
                self.client.transact_write_items(TransactItems=writes)
                return
            except ClientError as error:
                if _condition_failed(error):
                    raise ConflictError(conflict) from error
                reasons = {reason.get("Code") for reason in error.response.get("CancellationReasons", [])}
                if "TransactionConflict" not in reasons or attempt == 4:
                    raise

    def _newest(
        self,
        partition: tuple[str, str, str, str],
        conditions: Iterable[ConditionBase],
        start: str | None,
        end: str | None,
        before: str | None,
        needed: int,
    ) -> list[dict[str, Any]]:
        """Newest matching items. DynamoDB applies Limit before filters, so keep reading until the page is full."""
        index, partition_name, sort_name, partition_value = partition
        upper = min(bound for bound in (before, f"{end}{LAST}" if end else None, LAST) if bound)
        query: dict[str, Any] = {
            "KeyConditionExpression": Key(partition_name).eq(partition_value) & Key(sort_name).between(start or " ", upper),
            "ScanIndexForward": False,
            "Limit": max(needed, 50),
        }
        if index:
            query["IndexName"] = index
        combined: ConditionBase | None = None
        for condition in conditions:
            combined = condition if combined is None else combined & condition
        if combined is not None:
            query |= {"FilterExpression": combined, "Limit": 500}
        found: list[dict[str, Any]] = []
        while True:
            response = self.table.query(**query)
            found += [item for item in response["Items"] if item[sort_name] != before]
            if len(found) >= needed or "LastEvaluatedKey" not in response:
                break
            query["ExclusiveStartKey"] = response["LastEvaluatedKey"]
        return found[:needed]


def _next_cursor(found: list[dict[str, Any]], limit: int, sort_name: str) -> str | None:
    if len(found) <= limit:
        return None
    last = found[limit - 1]
    return encode_cursor(str(last[sort_name]))


def _months_back(newest: str | None, oldest: str | None, maximum: int) -> Iterator[str]:
    year, month = (int(part) for part in (newest or utc_now())[:7].split("-"))
    for _ in range(maximum):
        label = f"{year:04d}-{month:02d}"
        if oldest and label < oldest[:7]:
            return
        yield label
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
