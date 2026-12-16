import json

import pytest

from app.model_provider import Claim, ProviderError, StructuredAnswer
from evaluation import live


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "OUTPUT", tmp_path / "report.json")
    for key, value in {
        "LIVE_CONFIRM": "RUN",
        "LLM_PROVIDER": "openai",
        "LLM_ENABLE_LIVE": "1",
        "INPUT_RATE_CEILING": "1",
        "OUTPUT_RATE_CEILING": "5",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(
        live, "provider_from_environment", lambda: pytest.fail("unexpected provider")
    )


@pytest.mark.parametrize(
    "key,value",
    [
        ("LIVE_CONFIRM", ""),
        ("LLM_ENABLE_LIVE", "0"),
        ("LLM_PROVIDER", "fake"),
        ("OUTPUT_RATE_CEILING", "0"),
        ("INPUT_RATE_CEILING", "100"),
    ],
)
def test_no_dispatch_without_consent_and_budget(configured, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    assert live.main() == 1


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("passed", "passed"),
        ("sentence", "passed"),
        ("unsupported", "unsupported"),
        ("irrelevant", "unsupported"),
        ("fragment", "unsupported"),
        ("provider_error", "provider_error"),
    ],
)
def test_synthetic_report(configured, monkeypatch, mode, expected):
    class Synthetic:
        async def generate(self, request):
            item = request.evidence[0]
            if mode == "provider_error":
                raise ProviderError("sensitive-output")
            quote = {
                "passed": item.text,
                "sentence": "Customer migration v2: replace full_name with display_name.",
                "irrelevant": "Update the response mapping and consumer tests.",
                "fragment": "display_name",
            }.get(mode, "sensitive-output")
            return StructuredAnswer(
                claims=[Claim(text=quote, source_ids=[item.source_id])], evidence_gaps=[]
            )

    monkeypatch.setattr(live, "provider_from_environment", Synthetic)
    assert live.main() == int(expected != "passed")
    raw = live.OUTPUT.read_text()
    report = json.loads(raw)
    assert report["status"] == expected
    assert report["reserved_micro_usd"] <= live.CAP_MICRO_USD
    assert "external_ms" in report
    assert "sensitive-output" not in raw and "display_name" not in raw
