import json
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "infra/aws/staging-containers.example.json"
API, WEB = json.loads(TEMPLATE.read_text(encoding="utf8"))["containerDefinitions"]


def test_private_backend_and_staging_proxy():
    assert API["essential"] and WEB["essential"]
    assert not API.get("portMappings")
    assert WEB["portMappings"] == [{"containerPort": 8080, "protocol": "tcp"}]
    assert WEB["environment"] == [{"name": "COPILOT_PROXY_MODE", "value": "staging"}]
    assert WEB["dependsOn"] == [{"containerName": API["name"], "condition": "HEALTHY"}]
    assert "/api/ready" in API["healthCheck"]["command"][-1]


def test_backend_only_credentials_and_ca():
    env = {v["name"]: v["value"] for v in API["environment"]}
    assert env["APP_ENV"] == "staging" and env["LLM_ENABLE_LIVE"] == "0"
    assert env["LLM_PROVIDER"] == "fake"
    assert "DATABASE_URL" not in env and not WEB.get("secrets")
    assert API["secrets"] == [{"name": "DATABASE_URL", "valueFrom": "DATABASE_SECRET_ARN"}]
    (mount,) = API["mountPoints"]
    assert mount["readOnly"] and env["COPILOT_DB_CA_FILE"] == mount["containerPath"] + "/rds.pem"
