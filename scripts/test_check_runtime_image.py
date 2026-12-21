import json
from unittest.mock import Mock

import pytest
from check_runtime_image import check


def inspect(user="nginx", env="PATH=/bin", uid="101", labels=None):
    return Mock(
        side_effect=[json.dumps({"User": user, "Env": [env], "Labels": labels}), uid]
    )


def test_allows_standard_oci_labels():
    check("local", inspect(labels={"org.opencontainers.image.revision": "a" * 40}))


@pytest.mark.parametrize(
    "labels",
    [
        {"DATABASE_URL": "synthetic-private"},
        {"example.app.aws-secret-access-key": "synthetic-private"},
        {"vite_openai_api_key": "synthetic-private"},
        {"example": 42},
        ["synthetic-private"],
    ],
)
def test_invalid_labels_stop_before_container_start(labels):
    command = inspect(labels=labels)
    with pytest.raises(ValueError) as error:
        check("local", command)
    assert command.call_count == 1
    assert "synthetic-private" not in str(error.value)


def test_nonroot_without_application_startup():
    command = inspect()
    check("local", command)
    command.assert_called_with(
        "run", "--rm", "--network", "none", "--entrypoint", "id", "local", "-u"
    )


@pytest.mark.parametrize(
    "user,uid", [("", "101"), ("root", "0"), ("alias", "0"), ("app", "unknown")]
)
def test_rejects_missing_or_root_identity(user, uid):
    with pytest.raises(ValueError):
        check("local", inspect(user=user, uid=uid))


@pytest.mark.parametrize(
    "key",
    [
        "DATABASE_URL",
        "VITE_OPENAI_API_KEY",
        "AWS_SESSION_TOKEN",
        "PGPASSWORD",
        "gh_token",
    ],
)
def test_secret_prevents_run_and_is_not_echoed(key):
    command = inspect(env=f"{key}=synthetic-private")
    with pytest.raises(ValueError) as error:
        check("local", command)
    assert command.call_count == 1
    assert "synthetic-private" not in str(error.value)


@pytest.mark.parametrize("field", ["Cmd", "Entrypoint"])
@pytest.mark.parametrize(
    "args",
    [
        ["env", "DATABASE_URL=private"],
        ["sh", "-c", "export VITE_OPENAI_API_KEY=private; exec app"],
        ["app", "--aws-secret-access-key=private"],
        "private",
    ],
)
def test_startup_metadata_rejected_before_run(field, args):
    config = {"Env": ["PATH=/bin"], "User": "app", field: args}
    command = Mock(return_value=json.dumps(config))
    with pytest.raises(ValueError) as error:
        check("local", command)
    assert "private" not in str(error.value)
    assert command.call_count == 1


def test_normal_startup_arguments():
    config = {
        "Env": [],
        "User": "app",
        "Cmd": ["app", "--port=8000"],
        "Entrypoint": None,
    }
    check("local", Mock(side_effect=[json.dumps(config), "101"]))
