import pytest

from app.trace_smoke import verified_chain

TRACE = "a" * 32


def record(name, number, outcome):
    return {
        "traceID": TRACE,
        "spanID": f"{number:016x}",
        "operationName": name,
        "references": [{"refType": "CHILD_OF", "traceID": TRACE, "spanID": f"{number - 1:016x}"}]
        if number > 1
        else [],
        "tags": [{"key": "outcome", "value": outcome}],
    }


@pytest.fixture
def chain():
    return [
        record("retrieval.code", 3, "failed"),
        record("demo.check", 1, "ok"),
        record("tool.dispatch", 2, "rejected"),
    ]


def test_out_of_order_trace(chain):
    assert verified_chain({"data": [{"spans": chain}]}, TRACE)
    for incomplete in ([], chain[1:], chain + [chain[0]]):
        assert not verified_chain({"data": [{"spans": incomplete}]}, TRACE)


@pytest.mark.parametrize(
    "change",
    [
        {"traceID": "b" * 32},
        {"references": []},
        {"tags": []},
        {"references": None},
        {"references": [{"traceID": TRACE, "spanID": "0000000000000001", "refType": "CHILD_OF"}]},
    ],
)
def test_disconnected_or_wrong_search(chain, change):
    chain[0].update(change)
    assert not verified_chain({"data": [{"spans": chain}]}, TRACE)
