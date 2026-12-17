"""One opt-in synthetic evaluation. No provider content enters the report."""

import asyncio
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
from evaluation.dataset import load_dataset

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


async def evaluate(report):
    if (
        os.getenv("LIVE_CONFIRM") != "RUN"
        or os.getenv("LLM_PROVIDER") != "openai"
        or os.getenv("LLM_ENABLE_LIVE") != "1"
    ):
        raise ValueError
    report["reserved_micro_usd"] = budget()
    data = load_dataset()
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
