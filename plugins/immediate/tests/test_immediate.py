from pathlib import Path

import pytest

from joseph_exec import ExecutionError
from joseph_exec.vectors import run_vectors

VECTORS = Path(__file__).parent / "vectors" / "immediate-001.json"


def test_vectors():
    assert len(run_vectors(VECTORS, "immediate")) == 6


def test_changed_algorithm_fails(monkeypatch):
    class Changed:
        algo_id = "immediate"
        capabilities = ()

        def on_order(self, order, context):
            pass

    monkeypatch.setattr("joseph_exec.host.discover_execution_algos", lambda: {"immediate": Changed})
    with pytest.raises(ExecutionError, match="case"):
        run_vectors(VECTORS, "immediate")


def test_no_view_read():
    from datetime import datetime

    from joseph_api.execution import OrderCommand

    from joseph_exec import PlannedOrder, open_execution

    class View:
        @property
        def as_of(self):
            raise AssertionError("read")

        def rows(self, capability):
            raise AssertionError("read")

    order = OrderCommand(
        order_id="a",
        symbol="ABC",
        side="BUY",
        offset="OPEN",
        type="MARKET",
        quantity=1,
        timing="same_close",
        as_of=datetime(2026, 1, 1),
    )
    output = []
    algo = open_execution("immediate")
    assert algo.capabilities == ()
    algo.execute(PlannedOrder(order, "decision", 0), data=View(), submit=output.append)
    assert output == [order]
