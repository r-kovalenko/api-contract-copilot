import json
from pathlib import Path

import pytest
from staging_preflight import EVIDENCE, REPO, handover, preflight

SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64


def fake(run_changes=None, frontend_changes=None, rerun=False):
    run = {
        "id": 12,
        "path": ".github/workflows/ci.yml",
        "event": "push",
        "head_repository": {"full_name": REPO},
        "head_sha": SHA,
        "head_branch": "main",
        "status": "completed",
        "conclusion": "success",
        "run_attempt": 2,
    } | (run_changes or {})

    def invoke(*args):
        if args[0] == "api":
            assert args[-1] == f"repos/{REPO}/actions/runs/12"
            result = json.dumps(run)
            if rerun:
                run["run_attempt"] += 1
            return result
        assert args[:5] == ("run", "download", "12", "--repo", f"github.com/{REPO}")
        component = args[6].split("-")[1]
        assert args[6] == f"publication-{component}-2"
        record = {
            "schema_version": 1,
            "run_id": 12,
            "attempt": 2,
            "commit": SHA,
            "component": component,
            "tested_image_id": DIGEST,
            "image": f"ghcr.io/{REPO}-{component}@{DIGEST}",
            "extra": "excluded",
        }
        if component == "frontend":
            record.update(frontend_changes or {})
        (Path(args[-1]) / "publication.json").write_text(
            json.dumps(record), encoding="utf8"
        )

    return invoke


def test_exact_pair_only():
    result = preflight(12, SHA, fake())
    assert result == {
        "commit": SHA,
        "run_id": 12,
        "attempt": 2,
        "images": {c: f"ghcr.io/{REPO}-{c}@{DIGEST}" for c in ("frontend", "backend")},
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"event": "pull_request"},
        {"head_branch": "feature"},
        {"head_sha": "c" * 40},
        {"path": "other.yml"},
        {"conclusion": "failure"},
        {"status": "in_progress"},
        {"head_repository": {"full_name": "other/repo"}},
        {"run_attempt": True},
    ],
)
def test_wrong_run(changes):
    with pytest.raises(ValueError):
        preflight(12, SHA, fake(run_changes=changes))


@pytest.mark.parametrize(
    "changes",
    [
        {"attempt": 1},
        {"commit": "c" * 40},
        {"component": "backend"},
        {"run_id": 13},
        {"image": f"ghcr.io/{REPO}-frontend:latest"},
        {"image": f"other@{DIGEST}"},
        {"tested_image_id": ""},
        {"schema_version": True},
    ],
)
def test_no_partial_pair(changes):
    with pytest.raises(ValueError):
        preflight(12, SHA, fake(frontend_changes=changes))


def test_rerun_during_download():
    with pytest.raises(ValueError, match="changed"):
        preflight(12, SHA, fake(rerun=True))


@pytest.fixture
def regression():
    return {
        "id": 87,
        "name": "Python tests",
        "conclusion": "success",
        "run_id": 12,
        "head_sha": SHA,
        "runner_name": "private-runner",
        "steps": [
            {"name": name, "number": n, "conclusion": "success"}
            for n, name in enumerate(EVIDENCE, 1)
        ],
    }


def render(jobs, count=1):
    def invoke(*args):
        assert args[-1].endswith("/runs/12/attempts/2/jobs?per_page=100")
        return json.dumps({"total_count": count, "jobs": jobs})

    return handover(preflight(12, SHA, fake()), invoke)


def test_handover_is_a_draft_with_only_verified_evidence(regression):
    output = render([regression])
    assert output.count("/job/87#step:") == 3
    assert output.count(DIGEST) == 2
    assert "owner approval pending" in output and "[x]" not in output
    assert "private-runner" not in output


@pytest.mark.parametrize(
    "change",
    [
        {"head_sha": "d" * 40},
        {"run_id": 13},
        {"conclusion": "failure"},
        {"steps": []},
        {"id": "unsafe"},
    ],
)
def test_rejects_inconsistent_handover(regression, change):
    with pytest.raises(ValueError):
        render([regression | change])


def test_rejects_skipped_or_ambiguous_evidence(regression):
    with pytest.raises(ValueError):
        render([regression], 2)
    with pytest.raises(ValueError):
        render([regression, regression], 2)
    regression["steps"][0]["conclusion"] = "skipped"
    with pytest.raises(ValueError):
        render([regression])
