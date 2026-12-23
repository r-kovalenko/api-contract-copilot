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


@pytest.mark.parametrize("existing", [True, False])
def test_render_only_explicit_image_slots(existing):
    names = ["frontend", "backend"]
    images = {
        n: f"ghcr.io/r-kovalenko/api-contract-copilot-{n}@sha256:" + ch * 64
        for n, ch in zip(names, "ab", strict=True)
    }
    candidate = json.dumps({"images": images})
    rows = [{"name": n, "image": n.upper() + "_ECR_DIGEST_URI"} for n in names]
    if existing:
        rows[1]["image"] = "preserve"
    task = json.dumps({"family": "review", "containerDefinitions": rows})
    args = (candidate, task, "123456789012", "us-east-1")
    if existing:
        with pytest.raises(ValueError):
            verify(*args, render=True)
        return
    result = json.loads(verify(*args, render=True))
    assert result["family"] == "review"
    for row in result["containerDefinitions"]:
        assert row["image"].endswith("@" + images[row["name"]].split("@")[1])
