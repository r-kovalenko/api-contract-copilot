import re
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/live-evaluation.yml"
CONFIG = yaml.load(WORKFLOW.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
JOB = CONFIG["jobs"]["evaluate"]
STEPS = JOB["steps"]


def test_billed_run_requires_manual_confirmation_on_main():
    assert list(CONFIG["on"]) == ["workflow_dispatch"]
    assert CONFIG["on"]["workflow_dispatch"]["inputs"]["confirm"]["required"] == "true"
    assert CONFIG["permissions"] == {"contents": "read"}
    assert "permissions" not in JOB
    assert JOB["environment"] == "live-evaluation"
    assert JOB["if"] == (
        "github.repository == 'r-kovalenko/api-contract-copilot' && "
        "github.ref == 'refs/heads/main' && inputs.confirm == 'RUN' && github.run_attempt == 1"
    )


def test_only_live_step_receives_secret_after_successful_baseline():
    offline, live = [
        step for step in STEPS if step.get("run", "").startswith("python -m evaluation.")
    ]
    assert offline["run"] == "python -m evaluation.run"
    assert live["run"] == "python -m evaluation.live"
    for step in (offline, live):
        assert "if" not in step and "continue-on-error" not in step
    assert live["env"]["OPENAI_API_KEY"] == "${{ secrets.OPENAI_API_KEY }}"
    assert str(CONFIG).lower().count("secrets") == 1


def test_actions_are_pinned_and_only_reports_are_published():
    actions = [step for step in STEPS if "uses" in step]
    for action in actions:
        assert re.fullmatch(r"actions/[a-z-]+@[a-f0-9]{40}", action["uses"])
    (checkout,) = [a for a in actions if a["uses"].startswith("actions/checkout@")]
    assert checkout["with"]["persist-credentials"] == "false"
    (upload,) = [a for a in actions if a["uses"].startswith("actions/upload-artifact@")]
    assert upload["with"]["path"].splitlines() == [
        "backend/evaluation-results/report.json",
        "backend/evaluation-results/live.json",
    ]
