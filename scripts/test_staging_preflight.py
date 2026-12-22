import json
from pathlib import Path

import pytest
from staging_preflight import JOB_EVIDENCE, REPO, demo_links, handover, preflight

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
        {"id": 12.0},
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


def evidence_job(name, job_id):
    return {
        "id": job_id,
        "name": name,
        "conclusion": "success",
        "run_id": 12,
        "head_sha": SHA,
        "runner_name": "private-runner",
        "steps": [
            {"name": name, "number": n, "conclusion": "success"}
            for n, name in enumerate(JOB_EVIDENCE[name], 1)
        ],
    }


@pytest.fixture
def regression():
    return evidence_job("Python tests", 87)


WORKFLOW = (Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml").read_text(
    encoding="utf8"
)


@pytest.mark.parametrize(
    "bad",
    [
        WORKFLOW.replace("api-provider-demo", "api-other-demo"),
        WORKFLOW.replace("          ref: ", "          ref: main # "),
        WORKFLOW + WORKFLOW,
        WORKFLOW.replace("Checkout reviewed consumer demo", "Skip consumer"),
    ],
)
def test_requires_unique_pinned_demo_checkouts(bad):
    with pytest.raises(ValueError):
        demo_links(SHA, lambda *args: bad)


def security_jobs():
    return [
        evidence_job(name, n)
        for n, name in enumerate(
            (k for k in JOB_EVIDENCE if k.startswith("Security /")), 90
        )
    ]


def build_jobs():
    return [
        evidence_job("Frontend tests and build", 101),
        evidence_job("AWS validation (foundation)", 102),
        evidence_job("AWS validation (state-bootstrap)", 103),
    ]


def render(jobs, count=1, containers=None, security=None, builds=None, final_run=None):
    if builds is None:
        builds = build_jobs()
    jobs = jobs + builds
    count += len(builds)
    if containers is None:
        containers = [
            evidence_job("Container (backend)", 88),
            evidence_job("Container (frontend)", 89),
        ]
    jobs = jobs + containers
    count += len(containers)
    if security is None:
        security = security_jobs()
    jobs += security
    count += len(security)

    def invoke(*args):
        if args[-1].endswith("/actions/runs/12"):
            return fake(run_changes=final_run)(*args)
        if "/contents/" in args[-1]:
            assert (
                args[-1] == f"repos/{REPO}/contents/.github/workflows/ci.yml?ref={SHA}"
            )
            return WORKFLOW
        assert args[-1].endswith("/runs/12/attempts/2/jobs?per_page=100")
        return json.dumps({"total_count": count, "jobs": jobs})

    return handover(preflight(12, SHA, fake()), invoke)


def test_handover_is_a_draft_with_only_verified_evidence(regression):
    output = render([regression])
    assert output.count("/job/87#step:") == 5
    for demo in ("provider", "consumer"):
        pin = WORKFLOW.split(f"api-{demo}-demo\n          ref: ")[1].splitlines()[0]
        assert f"https://github.com/r-kovalenko/api-{demo}-demo/commit/{pin}" in output
    assert "rollback](" in output and "/job/88#step:3:1" in output
    assert "proxy" in output and "/job/89#step:2:1" in output
    assert "[Frontend tests and build](" in output
    assert output.count("Test security boundaries with mocked AWS") == 2
    assert output.count("Publish tested image") == 2
    assert output.count("Verify published digest against smoke-tested image") == 2
    assert output.count(DIGEST) == 2
    assert "owner approval pending" in output and "[x]" not in output
    assert "private-runner" not in output
    assert output.count("[Security /") == 5
    assert "Audit all locked Python dependencies" in output
    assert "CodeQL (python)](" in output


def test_security_evidence_must_be_complete_and_successful(regression):
    jobs = security_jobs()
    with pytest.raises(ValueError):
        render([regression], security=jobs[:-1])
    with pytest.raises(ValueError):
        render([regression], security=jobs + [jobs[0]])
    jobs[-1]["conclusion"] = "failure"
    with pytest.raises(ValueError):
        render([regression], security=jobs)
    jobs = security_jobs()
    jobs[0]["steps"][0]["conclusion"] = "skipped"
    with pytest.raises(ValueError):
        render([regression], security=jobs)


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


def test_requires_both_container_rehearsals(regression):
    backend = evidence_job("Container (backend)", 88)
    frontend = evidence_job("Container (frontend)", 89)
    for jobs in (
        [backend],
        [backend, frontend, frontend],
        [backend | {"run_id": 13}, frontend],
    ):
        with pytest.raises(ValueError):
            render([regression], containers=jobs)
    frontend["steps"][-1]["conclusion"] = "skipped"
    with pytest.raises(ValueError):
        render([regression], containers=[backend, frontend])


@pytest.mark.parametrize("source", ["run", "backend", "frontend"])
def test_duplicate_identity_rejected_even_when_last_value_matches(source):
    normal = fake()

    def duplicate(*args):
        response = normal(*args)
        if args[0] == "api":
            if source == "run":
                return '{"conclusion":"failure",' + response[1:]
            return response
        if args[6] == f"publication-{source}-2":
            path = Path(args[-1]) / "publication.json"
            original = path.read_text(encoding="utf8")
            path.write_text('{"image":"private",' + original[1:], encoding="utf8")

    with pytest.raises(ValueError, match="^Duplicate evidence field$"):
        preflight(12, SHA, duplicate)


def test_duplicate_nested_job_field_stops_handover():
    result = preflight(12, SHA, fake())
    jobs = '{"total_count":1,"jobs":[{"id":2,"id":3}]}'
    with pytest.raises(ValueError, match="^Duplicate evidence field$"):
        handover(result, lambda *args: jobs)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_handover_requires_build_and_infrastructure_evidence(regression, index):
    jobs = build_jobs()
    with pytest.raises(ValueError):
        render([regression], builds=jobs[:index] + jobs[index + 1 :])
    jobs[index]["conclusion"] = "failure"
    with pytest.raises(ValueError):
        render([regression], builds=jobs)


def test_skipped_terraform_tests_cannot_supply_evidence(regression):
    jobs = build_jobs()
    jobs[1]["steps"][0]["conclusion"] = "skipped"
    with pytest.raises(ValueError):
        render([regression], builds=jobs)


@pytest.mark.parametrize(
    "change",
    [
        {"run_attempt": 3},
        {"status": "queued"},
        {"conclusion": "failure"},
        {"head_sha": "d" * 40},
    ],
)
def test_recheck_after_handover_collection(regression, change):
    with pytest.raises(ValueError):
        render([regression], final_run=change)


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("fault", ["skipped", "missing", "early", "duplicate"])
def test_publication_must_follow_smoke_checks(regression, index, fault):
    jobs = [
        evidence_job("Container (backend)", 88),
        evidence_job("Container (frontend)", 89),
    ]
    steps = jobs[index]["steps"]
    if fault == "skipped":
        steps[-2]["conclusion"] = "skipped"
    elif fault == "missing":
        steps.pop()
    elif fault == "early":
        steps[-2]["number"] = 1
    else:
        steps.append(steps[-1])
    with pytest.raises(ValueError):
        render([regression], containers=jobs)
