import json

import pytest
import rollback_preflight as rollback

CURRENT = "b" * 40
TARGET = "a" * 40


@pytest.fixture
def publications(monkeypatch):
    pairs = {
        2: {"backend": "new", "frontend": "same"},
        1: {"backend": "old", "frontend": "same"},
    }

    def verify(run, sha, invoke):
        assert (run, sha) in [(2, CURRENT), (1, TARGET)]
        return {"images": pairs[run], "commit": sha, "run_id": run}

    monkeypatch.setattr(rollback, "preflight", verify)
    return pairs


def compare(**changes):
    def invoke(*args):
        assert args[-1].endswith(f"/compare/{TARGET}...{CURRENT}?per_page=1")
        return json.dumps(
            {
                "status": "ahead",
                "ahead_by": 3,
                "behind_by": 0,
                "base_commit": {"sha": TARGET},
                "merge_base_commit": {"sha": TARGET},
                "untrusted": "private",
            }
            | changes
        )

    return invoke


def test_one_image_can_change(publications):
    result = rollback.review(2, CURRENT, 1, TARGET, compare())
    assert result["changed_components"] == ["backend"]
    assert result["rollback_candidate"]["images"] == publications[1]
    assert result["requires_operator_review"]
    assert result["commits_to_roll_back"] == 3
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(
    "change",
    [
        {"status": "behind"},
        {"ahead_by": True},
        {"ahead_by": 0},
        {"ahead_by": -1},
        {"behind_by": 1},
        {"behind_by": False},
        {"status": "diverged"},
        {"merge_base_commit": {"sha": CURRENT}},
        {"base_commit": {"sha": CURRENT}},
    ],
)
def test_rejects_wrong_history(publications, change):
    with pytest.raises(ValueError):
        rollback.review(2, CURRENT, 1, TARGET, compare(**change))


def test_rejects_noop(publications):
    publications[1] = publications[2]
    with pytest.raises(ValueError):
        rollback.review(2, CURRENT, 1, TARGET, compare())
    with pytest.raises(ValueError):
        rollback.review(2, CURRENT, 2, CURRENT, compare())


def test_verification_failure_stops_before_comparison(monkeypatch):
    def fail(*args):
        raise ValueError("missing publication")

    monkeypatch.setattr(rollback, "preflight", fail)
    with pytest.raises(ValueError, match="missing publication"):
        rollback.review(
            2, CURRENT, 1, TARGET, lambda *args: pytest.fail("unexpected lookup")
        )


@pytest.mark.parametrize(
    ("files", "signal"),
    [
        (None, "unknown"),
        ([], "unknown"),
        ([{"filename": "frontend/x"}] * 300, "unknown"),
        ([{"filename": "frontend/x", "status": "renamed"}], "unknown"),
        ([{"filename": "backend/alembic.ini"}], "changed"),
        (
            [{"filename": "backend/alembic/versions/private.py", "status": "removed"}],
            "changed",
        ),
        (
            [{"filename": "other", "previous_filename": "backend/alembic/private.py"}],
            "changed",
        ),
        ([{"filename": "backend/alembic_notes.md"}], "none_observed"),
    ],
)
def test_migration_signal_never_authorizes_rollback(publications, files, signal):
    result = rollback.review(2, CURRENT, 1, TARGET, compare(files=files))
    assert result["migration_changes"] == signal
    assert result["requires_operator_review"] is True
    assert "private" not in json.dumps(result)


def test_duplicate_history_status_rejected(publications):
    def ambiguous(*args):
        return '{"status":"diverged",' + compare()(*args)[1:]

    with pytest.raises(ValueError, match="Duplicate evidence field"):
        rollback.review(2, CURRENT, 1, TARGET, ambiguous)
