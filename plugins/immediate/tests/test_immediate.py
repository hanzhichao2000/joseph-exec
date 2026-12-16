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
    assert algo.features == ("single-physical",)
    planned = PlannedOrder(order, "decision", 0)
    children = algo.plan(planned, data=View())
    assert len(children) == 1
    assert children[0].order_id == "a"
    assert children[0].logical_order_id == "a"
    assert children[0].deadline is None
    algo.execute(planned, data=View(), submit=output.append)
    assert output == [order]


def test_immediate_emits_ids_directly():
    from datetime import datetime

    from joseph_api.execution import OrderCommand
    from joseph_exec_immediate import Immediate

    from joseph_exec import PlannedOrder

    class Sink:
        def __init__(self):
            self.children = []

        def submit(self, child):
            self.children.append(child)

    class Context:
        sink = Sink()

    command = OrderCommand(
        order_id="physical-and-logical",
        symbol="ABC",
        side="BUY",
        offset="OPEN",
        type="MARKET",
        quantity=1,
        timing="same_close",
        as_of=datetime(2026, 1, 1),
    )
    context = Context()
    Immediate().on_order(PlannedOrder(command, "decision", 0), context)
    assert len(context.sink.children) == 1
    child = context.sink.children[0]
    assert child.order_id == "physical-and-logical"
    assert child.logical_order_id == "physical-and-logical"
    assert child.deadline is None


@pytest.mark.parametrize("amount", [{"cash_budget": 100}, {"funding_order_ids": ("x",)}])
def test_immediate_refuses_amount_before_submission(amount):
    from datetime import datetime

    from joseph_api.execution import OrderCommand

    from joseph_exec import ExecutionRefused, PlannedOrder, open_execution

    order = OrderCommand(
        order_id="amount",
        symbol="ABC",
        side="BUY",
        offset="OPEN",
        type="MARKET",
        timing="next_close",
        as_of=datetime(2026, 1, 1),
        **amount,
    )
    output = []
    with pytest.raises(ExecutionRefused, match="requires quantity"):
        open_execution("immediate").execute(
            PlannedOrder(order, "decision", 0), data=None, submit=output.append
        )
    assert output == []
