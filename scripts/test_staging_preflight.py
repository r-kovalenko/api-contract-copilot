import json
from pathlib import Path

import pytest
from staging_preflight import REPO, preflight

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
