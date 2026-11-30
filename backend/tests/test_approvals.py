from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.approval_schemas import Decision
from app.approval_service import payload_digest
from app.principal import current_principal


def test_digest_is_canonical_and_binds_every_field():
    payload = {"task": {"title": "Review", "description": "Keep behavior"}, "principal": "alice"}
    assert payload_digest(payload) == payload_digest(dict(reversed(list(payload.items()))))
    assert payload_digest(payload) != payload_digest(payload | {"principal": "bob"})
    assert payload_digest(payload) != payload_digest(payload | {"task": {"title": "Changed"}})


@pytest.mark.parametrize(
    "changes",
    [
        {"decision": "yes"},
        {"decision": "execute"},
        {"payload": {}},
        {"principal": "other"},
        {"expected_revision": True},
        {"digest": "bad"},
    ],
)
def test_decision_is_explicit_and_cannot_replace_payload(changes):
    with pytest.raises(ValidationError):
        Decision.model_validate(
            {
                "request_id": str(uuid4()),
                "decision": "approve",
                "digest": "a" * 64,
                "expected_revision": 1,
            }
            | changes
        )


def test_local_principal_is_server_configured(monkeypatch):
    monkeypatch.delenv("COPILOT_LOCAL_PRINCIPAL", raising=False)
    assert current_principal() == "local-operator"
    monkeypatch.setenv("COPILOT_LOCAL_PRINCIPAL", "operator-2")
    assert current_principal() == "operator-2"
    monkeypatch.setenv("COPILOT_LOCAL_PRINCIPAL", " ")
    with pytest.raises(HTTPException) as error:
        current_principal()
    assert error.value.status_code == 503
