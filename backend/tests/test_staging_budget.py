import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/staging_budget.py"


def invoke(*args):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *args], text=True, capture_output=True, timeout=10
    )


def test_budget_compares_idle_cost_exact_limit_and_fractional_overrun():
    result = invoke(
        "--ceiling",
        "30",
        "--option",
        "short-sessions",
        "22",
        "1",
        "0",
        "3",
        "--option",
        "ec2",
        "20",
        "0.1",
        "100",
        "0",
        "--option",
        "public-ecs",
        "30",
        "0.00001",
        "1",
        "0",
    )
    assert result.returncode == 0
    assert "| short-sessions | 25.00 | 5.00 | Within |" in result.stdout
    assert "| ec2 | 30.00 | 0.00 | Within |" in result.stdout
    assert "| public-ecs | 30.01 | -0.01 | Over |" in result.stdout


@pytest.mark.parametrize(
    "field,value", [(1, "0"), (3, "other"), (4, "NaN"), (5, "-1"), (6, "745"), (7, "0.001")]
)
def test_invalid_inputs_produce_no_estimate(field, value):
    args = ["--ceiling", "100", "--option", "private-ecs", "10", "0.1", "744", "0"]
    args[field] = value
    result = invoke(*args)
    assert result.returncode == 2 and not result.stdout


def test_duplicate_estimate_is_not_overwritten():
    option = ["--option", "ec2", "1", "1", "1", "1"]
    assert invoke("--ceiling", "10", *option, *option).returncode == 2


@pytest.mark.parametrize(
    "fixed,rate,expected",
    [
        ("5", "0.30", "13"),
        ("9", "0", "744"),
        ("9", "1", "0"),
        ("10", "0", "Over at idle"),
        ("1", "0.00000001", "744"),
    ],
)
def test_maximum_whole_hours_after_extras(fixed, rate, expected):
    result = invoke("--ceiling", "10", "--option", "ec2", fixed, rate, "0", "1")
    assert result.returncode == 0
    assert result.stdout.rstrip().endswith(f"| {expected} |")
