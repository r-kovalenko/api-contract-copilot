import hashlib
import json

import pytest

from app.model_provider import Claim, ProviderError, StructuredAnswer
from evaluation import live
from evaluation.metrics import score_contract, score_retrieval, summarize


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "OUTPUT", tmp_path / "live.json")
    monkeypatch.setattr(live, "BASELINE", tmp_path / "report.json")
    data = live.load_dataset()
    rows = [
        score_retrieval(c, mode, c.relevant_source_ids, set(c.relevant_source_ids))
        for c in data.retrieval_cases
        for mode in ("keyword", "hybrid")
    ]
    baseline = live.Report(
        dataset_version=data.dataset_version,
        dataset_sha256=hashlib.sha256(data.model_dump_json().encode()).hexdigest(),
        engine_version=data.oasdiff_version,
        status="passed",
        retrieval=rows,
        contracts=[score_contract(c, c.expected_changes) for c in data.contract_cases],
        summaries=summarize(rows),
    )
    live.BASELINE.write_text(baseline.model_dump_json(), encoding="utf-8")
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
    "field,value",
    [
        ("status", "failed"),
        ("dataset_sha256", "private"),
        ("engine_version", "other"),
        ("retrieval", []),
        ("contracts", []),
        ("summaries", []),
    ],
)
def test_rejects_inconsistent_baseline_before_provider(configured, field, value):
    data = json.loads(live.BASELINE.read_text())
    data[field] = value
    live.BASELINE.write_text(json.dumps(data))
    assert live.main() == 1
    assert json.loads(live.OUTPUT.read_text())["status"] == "configuration_error"
    assert "private" not in live.OUTPUT.read_text()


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
    assert report["dataset_sha256"] == json.loads(live.BASELINE.read_text())["dataset_sha256"]
    assert report["reserved_micro_usd"] <= live.CAP_MICRO_USD
    assert "external_ms" in report
    assert "sensitive-output" not in raw and "display_name" not in raw


@pytest.mark.parametrize(
    "field,value",
    [
        ("actual", []),
        ("expected", []),
        ("precision", 0.0),
        ("missed_breaking", 1),
        ("error", "private"),
    ],
)
def test_rescore_passing_contract_before_live_call(configured, monkeypatch, field, value):
    data = json.loads(live.BASELINE.read_text())
    row = next(item for item in data["contracts"] if item["expected"])
    row[field] = value
    live.BASELINE.write_text(json.dumps(data))
    monkeypatch.setattr(live, "provider_from_environment", lambda: pytest.fail("provider reached"))
    assert live.main() == 1
    assert json.loads(live.OUTPUT.read_text())["status"] == "configuration_error"
    assert "private" not in live.OUTPUT.read_text()
