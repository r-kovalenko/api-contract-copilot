import subprocess
from unittest.mock import Mock

import pytest

from release_notes import draft

BASE = "a" * 40
HEAD = "b" * 40


def test_notes_preserve_changes_as_plain_text():
    run = Mock(side_effect=["", "abcd # heading\n1234 <script>\n"])
    text = draft(BASE, HEAD, run)
    assert "    abcd # heading\n    1234 <script>" in text
    assert f"/compare/{BASE}...{HEAD}" in text
    assert run.call_args_list[0].args == ("merge-base", "--is-ancestor", BASE, HEAD)


@pytest.mark.parametrize("bad", [BASE, "main", "--help"])
def test_invalid_range(bad):
    run = Mock()
    with pytest.raises(ValueError):
        draft(BASE, bad, run)
    run.assert_not_called()


def test_divergent_history():
    run = Mock(side_effect=subprocess.CalledProcessError(1, "git"))
    with pytest.raises(subprocess.CalledProcessError):
        draft(BASE, HEAD, run)
    assert run.call_count == 1


@pytest.mark.parametrize("log", ["", "entry\n" * 501])
def test_no_empty_or_truncated_notes(log):
    with pytest.raises(ValueError):
        draft(BASE, HEAD, Mock(side_effect=["", log]))
