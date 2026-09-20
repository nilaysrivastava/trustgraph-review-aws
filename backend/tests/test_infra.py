from pathlib import Path

import yaml


class SamLoader(yaml.SafeLoader):
    pass


SamLoader.add_multi_constructor(
    "!",
    lambda loader, suffix, node: loader.construct_scalar(node)
    if isinstance(node, yaml.ScalarNode)
    else loader.construct_sequence(node)
    if isinstance(node, yaml.SequenceNode)
    else loader.construct_mapping(node),
)


def test_sam_security_and_resources() -> None:
    path = Path(__file__).parents[2] / "infra" / "template.yaml"
    text = path.read_text()
    template = yaml.load(text, Loader=SamLoader)
    resources = template["Resources"]
    assert resources["HttpApi"]["Properties"]["Auth"]["DefaultAuthorizer"] == "CognitoAuthorizer"
    assert resources["ApplicationTable"]["Properties"]["PointInTimeRecoverySpecification"]["PointInTimeRecoveryEnabled"] is True
    assert resources["ApplicationTable"]["Properties"]["TimeToLiveSpecification"]["Enabled"] is True
    assert len(resources["ApplicationTable"]["Properties"]["GlobalSecondaryIndexes"]) == 2
    block = resources["ArtifactBucket"]["Properties"]["PublicAccessBlockConfiguration"]
    assert all(block.values())
    assert resources["ArtifactBucket"]["Properties"]["BucketEncryption"]["ServerSideEncryptionConfiguration"]
    assert resources["ArtifactBucket"]["Properties"]["VersioningConfiguration"]["Status"] == "Enabled"
    assert resources["ApplicationTable"]["Properties"]["SSESpecification"]["SSEEnabled"] is True
    assert resources["ScanStateMachine"]["Properties"]["Type"] == "EXPRESS"
    assert resources["ApiFunction"]["Properties"]["Events"]["Webhook"]["Properties"]["Auth"]["Authorizer"] == "NONE"
    assert 'Action: "*"' not in text and 'Resource: "*"' not in text
    assert "WebhookSecretArn" in template["Parameters"] and "TokenizationSecretArn" in template["Parameters"]
    assert all("RetentionInDays" in value.get("Properties", {}) for key, value in resources.items() if key.endswith("LogGroup"))
    cors = resources["HttpApi"]["Properties"]["CorsConfiguration"]
    assert cors["AllowOrigins"] == ["AllowedOrigin"]
    assert "x-idempotency-key" in cors["AllowHeaders"]
    events = resources["ApiFunction"]["Properties"]["Events"]
    assert events["Webhook"]["Properties"]["Auth"]["Authorizer"] == "NONE"
    assert all(event["Properties"].get("Auth", {}).get("Authorizer") != "NONE" for name, event in events.items() if name != "Webhook")
    assert "ArtifactBucketPolicy" in resources
    assert resources["ArtifactBucket"]["DeletionPolicy"] == "Retain"
    assert resources["ApplicationTable"]["DeletionPolicy"] == "Retain"
    assert resources["ApiErrorsAlarm"]["Type"] == "AWS::CloudWatch::Alarm"
    assert resources["WorkflowFailuresAlarm"]["Type"] == "AWS::CloudWatch::Alarm"
    assert template["Parameters"]["InferenceImageUri"]["AllowedPattern"].endswith(":[0-9a-f]{40}$")
    assert resources["InferenceFunction"]["Properties"]["ImageUri"] == "InferenceImageUri"
    repository = (Path(__file__).parents[1] / "repositories" / "aws.py").read_text()
    assert ".scan(" not in repository
    assert repository.count('"expiresAt"') == 2
    assert repository.count('ConditionExpression="attribute_not_exists(PK)"') >= 3


def test_ecr_has_one_cloudformation_owner_and_immutable_image_input() -> None:
    root = Path(__file__).parents[2]
    full = yaml.load((root / "infra" / "template.yaml").read_text(), Loader=SamLoader)
    bootstrap = yaml.load((root / "infra" / "ecr-bootstrap.yaml").read_text(), Loader=SamLoader)
    full_repositories = {key: value for key, value in full["Resources"].items() if value["Type"] == "AWS::ECR::Repository"}
    assert set(full_repositories) == {"InferenceRepository"}
    assert set(bootstrap["Resources"]) == {
        "InferenceRepository",
        "DeploymentArtifactsBucket",
        "DeploymentArtifactsBucketPolicy",
    }
    assert bootstrap["Resources"]["InferenceRepository"] == full_repositories["InferenceRepository"]
    assert bootstrap["Resources"]["DeploymentArtifactsBucket"] == full["Resources"]["DeploymentArtifactsBucket"]
    assert bootstrap["Resources"]["DeploymentArtifactsBucketPolicy"] == full["Resources"]["DeploymentArtifactsBucketPolicy"]
    deployment = (root / "docs" / "DEPLOYMENT.md").read_text()
    assert "infra/ecr-bootstrap.yaml" in deployment
    assert "do not call `ecr create-repository`" in deployment.lower()
    assert "`--resolve-image-repos`" in deployment
    assert "single CloudFormation owner" in deployment


def test_amplify_monorepo_build_and_output_mapping() -> None:
    root = Path(__file__).parents[2]
    amplify = yaml.safe_load((root / "amplify.yml").read_text())
    application = amplify["applications"][0]
    assert application["appRoot"] == "frontend"
    assert "npm ci" in application["frontend"]["phases"]["preBuild"]["commands"]
    assert application["frontend"]["artifacts"]["baseDirectory"] == ".next"
    script = (root / "scripts" / "stack_outputs.sh").read_text()
    for output, environment in {
        "ApiUrl": "NEXT_PUBLIC_API_URL",
        "AwsRegion": "NEXT_PUBLIC_AWS_REGION",
        "UserPoolId": "NEXT_PUBLIC_COGNITO_USER_POOL_ID",
        "UserPoolClientId": "NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID",
    }.items():
        assert output in script and environment in script


def test_openapi_documents_every_handler_route_and_security_boundary() -> None:
    path = Path(__file__).parents[2] / "docs" / "openapi.yaml"
    document = yaml.safe_load(path.read_text())
    assert document["openapi"] == "3.1.0"
    expected = {
        "/health",
        "/v1/scans",
        "/v1/scans/{scanId}",
        "/v1/webhooks/razorpay",
        "/v1/cases",
        "/v1/cases/{caseId}",
        "/v1/cases/{caseId}/decision",
        "/v1/cases/{caseId}/chat",
        "/v1/audit",
        "/v1/metrics",
    }
    assert set(document["paths"]) == expected
    assert document["paths"]["/health"]["get"]["security"] == []
    assert document["paths"]["/v1/webhooks/razorpay"]["post"]["security"] == []
    assert document["security"] == [{"cognitoJwt": []}]
