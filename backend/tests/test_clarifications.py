from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.clarification_schemas import Answer, ClarificationStart


@pytest.mark.parametrize(
    "context",
    [{}, {"notes": " "}, {"consumer_scope": "x" * 1001}, {"execute": True}, {"notes": "\u0000"}],
)
def test_answers_require_bounded_context(context):
    with pytest.raises(ValidationError):
        Answer(request_id=uuid4(), expected_revision=0, context=context)


def test_start_rejects_blank_and_invalid_revision():
    for data in ({"request": " "}, {"request": "x", "expected_revision": True}):
        with pytest.raises(ValidationError):
            ClarificationStart.model_validate(data)
