"""One opt-in synthetic evaluation. No provider content enters the report."""

import asyncio
import hashlib
import json
import os
import time
from pathlib import Path

from app.model_provider import (
    MAX_ATTEMPTS,
    MAX_OUTPUT_TOKENS,
    MAX_REQUEST_BYTES,
    Evidence,
    GenerationRequest,
    ProviderError,
    generate_evidence,
    provider_from_environment,
)
from evaluation.dataset import Dataset, load_dataset
from evaluation.metrics import score_contract, summarize
from evaluation.run import Report

BASELINE = Path("evaluation-results/report.json")
OUTPUT = Path("evaluation-results/live.json")
CAP_MICRO_USD = 100_000
EXPECTED_RENAME = "Customer migration v2: replace full_name with display_name."


def budget():
    # Operator-supplied upper bounds in whole USD per million tokens.
    rates = [int(os.environ[key]) for key in ("INPUT_RATE_CEILING", "OUTPUT_RATE_CEILING")]
    if min(rates) < 1:
        raise ValueError
    reserve = MAX_ATTEMPTS * ((MAX_REQUEST_BYTES + 2048) * rates[0] + MAX_OUTPUT_TOKENS * rates[1])
    if reserve > CAP_MICRO_USD:
        raise ValueError
    return reserve


def verify_baseline(data: Dataset) -> str:
    with BASELINE.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Oversized baseline")
    baseline = Report.model_validate_json(raw, strict=True)
    digest = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    contracts = {(case.id, case.split): case for case in data.contract_cases}
    expected = sorted(
        (case.id, case.split, mode)
        for case in data.retrieval_cases
        for mode in ("keyword", "hybrid")
    )
    if (
        baseline.schema_version != 1
        or baseline.status != "passed"
        or baseline.dataset_sha256 != digest
        or baseline.dataset_version != data.dataset_version
        or baseline.engine_version != data.oasdiff_version
        or sorted((r.case_id, r.split, r.mode) for r in baseline.retrieval) != expected
        or sorted((c.case_id, c.split) for c in baseline.contracts)
        != sorted((c.id, c.split) for c in data.contract_cases)
        or any(
            not row.passed
            or row != score_contract(contracts[row.case_id, row.split], row.actual, row.error)
            for row in baseline.contracts
        )
        or baseline.summaries != summarize(baseline.retrieval)
        or not all(s.passed for s in baseline.summaries)
    ):
        raise ValueError("Missing matching offline results")
    return digest


async def evaluate(report):
    if (
        os.getenv("LIVE_CONFIRM") != "RUN"
        or os.getenv("LLM_PROVIDER") != "openai"
        or os.getenv("LLM_ENABLE_LIVE") != "1"
    ):
        raise ValueError
    report["reserved_micro_usd"] = budget()
    data = load_dataset()
    report["dataset_sha256"] = verify_baseline(data)
    case = next(c for c in data.retrieval_cases if c.id == "name-migration")
    doc = next(d for d in data.documents if d.key == "rename")
    if (
        doc.source_id not in case.relevant_source_ids
        or doc.project_id != case.project_id
        or EXPECTED_RENAME not in doc.text
    ):
        raise ValueError
    request = GenerationRequest(
        question=case.question + " Quote the relevant sentence verbatim.",
        evidence=[Evidence(source_id=str(doc.source_id), text=doc.text)],
    )
    provider = provider_from_environment()
    start = time.monotonic()
    try:
        answer = await generate_evidence(provider, request)
    finally:
        elapsed = time.monotonic() - start
        report.update(external_ms=round(elapsed * 1000), external_outlier=elapsed >= 10)
    if not any(EXPECTED_RENAME in claim.text for claim in answer.claims) or not all(
        claim.text.strip() and claim.text in doc.text and claim.source_ids == [str(doc.source_id)]
        for claim in answer.claims
    ):
        report["status"] = "unsupported"
        return
    report["status"] = "passed"


def main():
    report = {"schema_version": 1, "case": "name-migration", "status": "configuration_error"}
    try:
        asyncio.run(evaluate(report))
    except ProviderError:
        report["status"] = "provider_error"
    except (KeyError, ValueError, RuntimeError, OSError):
        report["status"] = "configuration_error"
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
