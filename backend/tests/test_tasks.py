import pytest
from pydantic import ValidationError

from app.task_schemas import ExecuteTask


@pytest.mark.parametrize(
    "extra",
    [
        {"payload": {}},
        {"principal": "other"},
        {"idempotency_key": "x"},
        {"expected_revision": True},
        {"digest": "bad"},
    ],
)
def test_execution_accepts_only_digest_and_revision(extra):
    with pytest.raises(ValidationError):
        ExecuteTask.model_validate({"digest": "a" * 64, "expected_revision": 2} | extra)
