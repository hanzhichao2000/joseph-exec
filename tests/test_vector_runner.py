import json

import pytest

from joseph_exec import ExecutionError, ExecutionRefused
from joseph_exec.vectors import digest, run_vectors


def test_vector_comparisons_and_refusals(monkeypatch, tmp_path):
    class Fake:
        algo_id = "fake"
        capabilities = ()

        def on_order(self, order, context):
            raise ExecutionRefused("deliberate refusal")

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


def test_empty_and_duplicate_cases(tmp_path):
    path = tmp_path / "empty.json"
    vector = {"schema": 1, "algorithm": "fake", "cases": [], "digests": {}}
    path.write_text(json.dumps(vector))
    with pytest.raises(ExecutionError, match="cases"):
        run_vectors(path, "fake")
    vector["cases"] = [{"name": "duplicate"}, {"name": "duplicate"}]
    path.write_text(json.dumps(vector))
    with pytest.raises(ExecutionError, match="duplicate"):
        run_vectors(path, "fake")


def test_discovery_failure_cannot_satisfy_refusal(monkeypatch, tmp_path):
    monkeypatch.setattr("joseph_exec.host.discover_execution_algos", dict)
    order = {
        "order_id": "a",
        "symbol": "ABC",
        "side": "BUY",
        "offset": "OPEN",
        "type": "MARKET",
        "quantity": 1,
        "timing": "same_close",
        "as_of": "2026-01-01T00:00:00",
    }
    payload = {"order": order, "decision_id": "d", "leg": 0, "view": None}
    vector = {
        "schema": 1,
        "algorithm": "missing",
        "cases": [{"name": "case", "input": payload, "expect": {"refusal": "unknown algorithm"}}],
        "digests": {"case": digest(payload)},
    }
    path = tmp_path / "vector.json"
    path.write_text(json.dumps(vector))
    with pytest.raises(ExecutionError, match="unknown algorithm"):
        run_vectors(path, "missing")


def test_known_digest():
    assert (
        digest({"a": 1, "b": "hello"})
        == "d84ab9f85753473707229d00b92623f0f9a1b8b9bf69763fc5cfc692b56c236b"
    )


def test_changed_child_fails_vector(monkeypatch, tmp_path):
    from dataclasses import replace

    from joseph_exec import ChildOrder

    class Changed:
        algo_id = "changed"
        capabilities = ()

        def on_order(self, order, context):
            child = ChildOrder(**order.command.model_dump(exclude={"order_id"}))
            context.sink.submit(replace(child, quantity=child.quantity + 1))

    monkeypatch.setattr("joseph_exec.host.discover_execution_algos", lambda: {"changed": Changed})
    order = {
        "order_id": "a",
        "symbol": "ABC",
        "side": "BUY",
        "offset": "OPEN",
        "type": "MARKET",
        "quantity": 1,
        "timing": "same_close",
        "as_of": "2026-01-01T00:00:00",
    }
    payload = {"order": order, "decision_id": "d", "leg": 0, "view": None}
    vector = {
        "schema": 1,
        "algorithm": "changed",
        "cases": [{"name": "changed-child", "input": payload, "expect": {"child_orders": [order]}}],
        "digests": {"changed-child": digest(payload)},
    }
    path = tmp_path / "vector.json"
    path.write_text(json.dumps(vector))
    with pytest.raises(ExecutionError, match="case changed-child"):
        run_vectors(path, "changed")


def test_missing_view_error_cannot_satisfy_refusal(monkeypatch, tmp_path):
    class ReadsView:
        algo_id = "view"
        capabilities = ()

        def on_order(self, order, context):
            context.data.rows("prices")

    monkeypatch.setattr("joseph_exec.host.discover_execution_algos", lambda: {"view": ReadsView})
    order = {
        "order_id": "a",
        "symbol": "ABC",
        "side": "BUY",
        "offset": "OPEN",
        "type": "MARKET",
        "quantity": 1,
        "timing": "same_close",
        "as_of": "2026-01-01T00:00:00",
    }
    payload = {"order": order, "decision_id": "d", "leg": 0, "view": None}
    vector = {
        "schema": 1,
        "algorithm": "view",
        "cases": [
            {
                "name": "missing-view",
                "input": payload,
                "expect": {"refusal": "no bounded as-of view"},
            }
        ],
        "digests": {"missing-view": digest(payload)},
    }
    path = tmp_path / "vector.json"
    path.write_text(json.dumps(vector))
    with pytest.raises(ExecutionError, match="case missing-view.*no bounded as-of view"):
        run_vectors(path, "view")
