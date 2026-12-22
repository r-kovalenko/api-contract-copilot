import pytest

from release_inventory import inventory


def test_inventory_preserves_markers_and_omits_dev_and_urls():
    lock = {
        "lockfileVersion": 3,
        "packages": {
            "": {},
            "node_modules/dev": {"dev": True},
            "node_modules/a/node_modules/@org/lib": {
                "version": "2",
                "resolved": "private",
                "license": "MIT",
            },
        },
    }
    result = inventory('# pins\nfoo==1 ; sys_platform == "win32"', lock)
    assert result["python"] == [
        {"name": "foo", "version": "1", "marker": 'sys_platform == "win32"'}
    ]
    assert result["npm"] == [{"name": "@org/lib", "version": "2", "license": "MIT"}]


@pytest.mark.parametrize("line", ["foo>=1", "-r extra.txt", "foo @ https://example.com"])
def test_no_silent_omissions(line):
    with pytest.raises(ValueError):
        inventory(line, {})
