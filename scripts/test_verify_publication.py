import json
from unittest.mock import Mock, call

import pytest
from verify_publication import verify

NAME = "ghcr.io/example/copilot-backend"
SHA = "a" * 40
TAG = NAME + ":" + SHA
ID = "sha256:" + "b" * 64
REF = NAME + "@sha256:" + "c" * 64
ENV = {
    "GITHUB_EVENT_NAME": "push",
    "GITHUB_REF": "refs/heads/main",
    "GITHUB_SHA": SHA,
    "GITHUB_REPOSITORY": "Example/Copilot",
    "GITHUB_RUN_ID": "123",
    "GITHUB_RUN_ATTEMPT": "2",
    "CONTEXT": "backend",
    "IMAGE": TAG,
    "TESTED_IMAGE_ID": ID,
}


@pytest.mark.parametrize("component", ["frontend", "backend"])
def test_verified_record(component):
    tag = TAG.replace("backend", component)
    ref = REF.replace("backend", component)
    command = Mock(side_effect=["", json.dumps([ref]), "", ID])
    env = dict(ENV, IMAGE=tag, CONTEXT=component, REGISTRY_TOKEN="synthetic")
    assert verify(env, command) == {
        "schema_version": 1,
        "commit": SHA,
        "component": component,
        "image": ref,
        "tested_image_id": ID,
        "run_id": 123,
        "attempt": 2,
    }
    assert command.call_args_list == [
        call("pull", tag),
        call("image", "inspect", "--format", "{{json .RepoDigests}}", tag),
        call("pull", ref),
        call("image", "inspect", "--format", "{{.Id}}", ref),
    ]


@pytest.mark.parametrize(
    "override",
    [
        {"GITHUB_EVENT_NAME": "pull_request"},
        {"GITHUB_REF": "refs/heads/test"},
        {"GITHUB_SHA": "short"},
        {"CONTEXT": "other"},
        {"IMAGE": NAME + ":latest"},
        {"TESTED_IMAGE_ID": ""},
    ],
)
def test_untrusted_context_stops_before_pull(override):
    command = Mock()
    with pytest.raises(ValueError):
        verify(ENV | override, command)
    command.assert_not_called()


@pytest.mark.parametrize(
    "refs", [None, [], [REF, NAME + "@" + ID], [REF[:-1]], ["other@" + ID]]
)
def test_requires_one_exact_digest(refs):
    command = Mock(side_effect=["", json.dumps(refs)])
    with pytest.raises(TypeError if refs is None else ValueError):
        verify(ENV, command)


def test_tag_replacement_fails():
    command = Mock(side_effect=["", json.dumps([REF]), "", "sha256:" + "d" * 64])
    with pytest.raises(ValueError, match="differs"):
        verify(ENV, command)
