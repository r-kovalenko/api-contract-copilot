import json

import pytest

from check_task_secrets import verify

ARN = "arn:aws:secretsmanager:us-east-1:123456789012:secret:stage/db-abcdef"


@pytest.mark.parametrize(
    "fault", [None, "frontend", "missing", "wrong", "plaintext", "duplicate", "file", "provider"]
)
def test_database_only_on_backend(fault):
    refs = [{"name": "DATABASE_URL", "valueFrom": ARN}]
    api = {"name": "backend", "secrets": refs}
    web = {"name": "frontend"}
    if fault == "frontend":
        web["secrets"] = refs
    if fault == "missing":
        api.pop("secrets")
    if fault == "wrong":
        refs[0]["valueFrom"] = ARN + "x"
    if fault == "plaintext":
        web["environment"] = [{"name": "VITE_DATABASE_URL", "value": "private"}]
    if fault == "duplicate":
        refs.extend(refs)
    if fault == "file":
        api["environmentFiles"] = [{"type": "s3"}]
    if fault == "provider":
        api["environment"] = [{"name": "OPENAI_API_KEY", "value": "private"}]
    raw = json.dumps({"containerDefinitions": [web, api]})
    if fault:
        with pytest.raises(ValueError):
            verify(raw, ARN)
    else:
        verify(raw, ARN)
