import json

import pytest

from check_task_images import verify


@pytest.mark.parametrize(
    "fault", [None, "tag", "digest", "duplicate", "extra", "account", "region", "source"]
)
def test_exact_task_pair(fault):
    account = "123456789012"
    registry = f"{account}.dkr.ecr.us-east-1.amazonaws.com"
    images = {}
    containers = []
    for name, letter in (("backend", "a"), ("frontend", "b")):
        digest = "sha256:" + letter * 64
        images[name] = f"ghcr.io/r-kovalenko/api-contract-copilot-{name}@{digest}"
        containers.append(
            {"name": name, "image": f"{registry}/api-contract-copilot-staging/{name}@{digest}"}
        )
    if fault == "duplicate":
        containers[1] = containers[0]
    elif fault == "extra":
        containers.append(containers[0])
    elif fault == "source":
        images["backend"] = images["frontend"]
    elif fault == "tag":
        containers[0]["image"] = containers[0]["image"].split("@")[0] + ":latest"
    elif fault == "digest":
        containers[1]["image"] = containers[1]["image"][:-1] + "c"

    def run():
        verify(
            json.dumps({"images": images}),
            json.dumps({"containerDefinitions": containers}),
            "000000000000" if fault == "account" else account,
            "us-west-2" if fault == "region" else "us-east-1",
        )

    if fault:
        with pytest.raises(ValueError):
            run()
    else:
        run()
