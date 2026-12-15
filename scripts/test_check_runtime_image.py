import json
from unittest.mock import Mock

import pytest
from check_runtime_image import check


def inspect(user="nginx", env="PATH=/bin", uid="101"):
    return Mock(side_effect=[json.dumps({"User": user, "Env": [env]}), uid])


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
