import json

import pytest

from joseph_exec import ExecutionError
from joseph_exec.vectors import digest, run_vectors


def test_vector_comparisons_and_refusals(monkeypatch, tmp_path):
    class Fake:
        algo_id = "fake"
        capabilities = ()

        def on_order(self, order, context):
            raise ExecutionError("deliberate refusal")

    monkeypatch.setattr("joseph_exec.host.discover_execution_algos", lambda: {"fake": Fake})
    order = {
        "order_id": "a",
        "symbol": "ABC",
        "side": "BUY",
        "offset": "OPEN",
        "type": "MARKET",
        "quantity": 1,
        "price": None,
        "timing": "same_close",
        "as_of": "2026-01-01T00:00:00",
        "after": [],
    }
    payload = {
        "order": order,
        "decision_id": "d",
        "leg": 0,
        "view": {"as_of": "2026-01-01T00:00:00", "rows": {}},
    }
    case = {"name": "refuse", "input": payload, "expect": {"refusal": "deliberate"}}
    vector = {
        "schema": 1,
        "algorithm": "fake",
        "cases": [case],
        "digests": {"refuse": digest(payload)},
    }
    path = tmp_path / "vector.json"

    def write():
        path.write_text(json.dumps(vector))

    write()
    assert len(run_vectors(path, "fake")) == 1
    case["expect"] = {"child_orders": [order]}
    write()
    with pytest.raises(ExecutionError, match="case refuse"):
        run_vectors(path, "fake")
    case["expect"] = {"refusal": "different"}
    write()
    with pytest.raises(ExecutionError, match="case refuse"):
        run_vectors(path, "fake")
    payload["leg"] = 1
    write()
    with pytest.raises(ExecutionError, match="case refuse.*digest"):
        run_vectors(path, "fake")
    vector["schema"] = 2
    write()
    with pytest.raises(ExecutionError, match="schema"):
        run_vectors(path, "fake")
    vector["schema"] = 1
    write()
    with pytest.raises(ExecutionError, match="algorithm"):
        run_vectors(path, "other")
