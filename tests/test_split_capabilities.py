from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from joseph_api.execution import OrderCommand

from joseph_exec import (
    ChildOrder,
    Execution,
    ExecutionError,
    ExecutionRefused,
    LaterCallState,
    PlannedOrder,
    validate_declaration,
)

NOW = datetime(2026, 1, 1, 10)


def order():
    return PlannedOrder(
        OrderCommand(
            order_id="logical",
            symbol="ABC",
            side="BUY",
            offset="OPEN",
            type="MARKET",
            quantity=3,
            timing="next_open",
            as_of=NOW,
            after=("prior",),
        ),
        "decision",
        0,
    )


def child(planned, **changes):
    return replace(
        ChildOrder(
            **planned.command.model_dump(exclude={"order_id"}),
            order_id="child",
            logical_order_id="logical",
        ),
        **changes,
    )


class Algo:
    algo_id = "test"
    capabilities = ()
    features = ("split",)
    owner_needs = ("stepping",)

    def __init__(self, action):
        self.action = action

    def on_order(self, order, context):
        self.action(order, context)

    def on_later(self, order, context):
        self.action(order, context)


def test_batch_and_wakeup():
    def action(o, c):
        for i in range(3):
            c.sink.submit(child(o, order_id=str(i), deadline=NOW))
        c.sink.schedule_wakeup(NOW + timedelta(minutes=1))

    batch = Execution(Algo(action)).plan_batch(order(), data=None)
    assert len(batch.children) == 3
    assert batch.next_wakeup == NOW + timedelta(minutes=1)


@pytest.mark.parametrize(
    "changes",
    [
        {"symbol": "OTHER"},
        {"side": "SELL"},
        {"offset": "CLOSE"},
        {"after": ()},
        {"after": ["prior"]},
        {"timing": "same_close"},
        {"as_of": NOW + timedelta(seconds=1)},
        {"quantity": 0},
        {"quantity": float("nan")},
        {"type": "LIMIT"},
        {"logical_order_id": "other"},
        {"deadline": NOW - timedelta(seconds=1)},
    ],
)
def test_bad_batch_is_refused(changes):
    def action(o, c):
        c.sink.submit(child(o))
        c.sink.submit(child(o, order_id="second", **changes))

    with pytest.raises(ExecutionRefused, match="logical"):
        Execution(Algo(action)).plan_batch(order(), data=None)


def test_duplicate_and_empty():
    def duplicate(o, c):
        c.sink.submit(child(o))
        c.sink.submit(child(o))

    with pytest.raises(ExecutionRefused, match="order_id"):
        Execution(Algo(duplicate)).plan_batch(order(), data=None)
    with pytest.raises(ExecutionRefused, match="logical"):
        Execution(Algo(lambda o, c: None)).plan_batch(order(), data=None)


def test_later_empty_delta_and_scoped_context():
    def action(o, c):
        assert {x for x in dir(c) if not x.startswith("_")} == {
            "data",
            "sink",
            "state",
            "trigger",
            "clock",
        }
        assert c.state.remainder == 1

    algo = Algo(action)
    algo.features = ("split", "gap-fill")
    state = LaterCallState("logical", 3, 2, 1, (), (), 1)
    assert (
        not Execution(algo)
        .plan_later(order(), state=state, trigger="delta", clock=NOW, data=None)
        .children
    )
    algo.features = ("split",)
    with pytest.raises(ExecutionRefused, match="gap-fill"):
        Execution(algo).plan_later(order(), state=state, trigger="delta", clock=NOW, data=None)


def test_declarations():
    algo = Algo(lambda o, c: None)
    validate_declaration(Execution(algo))
    algo.owner_needs = ()
    with pytest.raises(ExecutionError, match="test.*stepping"):
        validate_declaration(Execution(algo))


@pytest.mark.parametrize(
    "kind,price,valid",
    [
        ("MARKET", None, True),
        ("MARKET", 1.0, True),
        ("LIMIT", 1.0, True),
        ("LIMIT", None, False),
        ("LIMIT", float("inf"), False),
        ("MARKET", 0, False),
        ("MARKET", True, False),
    ],
)
def test_split_prices(kind, price, valid):
    execution = Execution(Algo(lambda o, c: c.sink.submit(child(o, type=kind, price=price))))
    if valid:
        assert execution.plan_batch(order(), data=None).children[0].price == price
    else:
        with pytest.raises(ExecutionRefused, match="logical.*price"):
            execution.plan_batch(order(), data=None)


def test_duplicate_wakeup_names_order():
    def action(o, c):
        c.sink.schedule_wakeup(NOW + timedelta(minutes=1))
        c.sink.schedule_wakeup(NOW + timedelta(minutes=2))

    with pytest.raises(ExecutionRefused, match="logical.*next_wakeup"):
        Execution(Algo(action)).plan_batch(order(), data=None)


def test_cutoff_isolation_for_decision_and_later_slice():
    at_1003 = NOW + timedelta(minutes=3)
    at_1005 = NOW + timedelta(minutes=5)
    at_1007 = NOW + timedelta(minutes=7)
    source = [
        {"time": NOW, "value": 1, "field_clock": NOW, "field": "old"},
        {"time": at_1003, "value": 3, "field_clock": at_1007, "field": "future"},
        {"time": at_1007, "value": 7, "field_clock": at_1007, "field": "future"},
    ]

    class View:
        def __init__(self, as_of):
            self.as_of = as_of

        def rows(self, capability):
            assert capability == "prices"
            return [
                {
                    k: v
                    for k, v in row.items()
                    if k not in ("field", "field_clock") or row["field_clock"] <= self.as_of
                }
                for row in source
                if row["time"] <= self.as_of
            ]

    decision_view, slice_view = View(NOW), View(at_1005)
    outputs = []

    def action(o, c):
        rows = c.data.rows("prices")
        outputs.append(rows)
        c.sink.submit(child(o, as_of=c.data.as_of, quantity=rows[-1]["value"]))

    execution = Execution(Algo(action))
    state = LaterCallState("logical", 3, 0, 3, (), ())

    def run():
        decision = execution.plan_batch(order(), data=decision_view)
        later = execution.plan_later(
            order(), state=state, trigger="wakeup", clock=at_1005, data=slice_view
        )
        return decision, later, outputs[-2:]

    baseline = run()
    assert [row["time"] for row in baseline[2][0]] == [NOW]
    assert [row["time"] for row in baseline[2][1]] == [NOW, at_1003]
    assert "field" not in baseline[2][1][-1]
    source[1]["field"] = "changed"
    source[2]["value"] = 999
    source.append(
        {
            "time": at_1007 + timedelta(minutes=1),
            "value": 1000,
            "field_clock": at_1007,
            "field": "added",
        }
    )
    assert run() == baseline
    source.pop(2)
    assert run() == baseline
    assert [row["time"] for row in decision_view.rows("prices")] == [NOW]


def test_recording_owner_batch_validation_and_per_child_risk():
    class Owner:
        def __init__(self):
            self.submitted = []
            self.refused = []

        def run(self, execution, allowance):
            batch = execution.plan_batch(order(), data=None)
            if sum(item.quantity for item in batch.children) > allowance:
                raise ExecutionRefused("allowance")
            for item in batch.children:
                if item.order_id == "unfunded":
                    self.refused.append(item.order_id)
                else:
                    self.submitted.append(item.order_id)

    def execute_children(children, allowance):
        owner = Owner()

        def action(o, c):
            for item in children:
                c.sink.submit(item)

        execution = Execution(Algo(action))
        return owner, lambda: owner.run(execution, allowance)

    good = child(order(), order_id="funded", quantity=1)
    for bad, allowance in [
        (child(order(), order_id="bad", symbol="OTHER"), 10),
        (good, 10),
        (child(order(), order_id="unfunded", quantity=2), 2),
    ]:
        owner, invoke = execute_children([good, bad], allowance)
        with pytest.raises(ExecutionRefused):
            invoke()
        assert owner.submitted == [] and owner.refused == []
    owner, invoke = execute_children([good, child(order(), order_id="unfunded", quantity=2)], 3)
    invoke()
    assert owner.submitted == ["funded"]
    assert owner.refused == ["unfunded"]


def test_split_execute_refuses_without_calling_algorithm_or_submitting():
    called = []
    execution = Execution(Algo(lambda o, c: called.append("algorithm")))
    with pytest.raises(
        ExecutionRefused, match="test.*split algorithms require plan_batch/plan_later, not execute"
    ):
        execution.execute(order(), data=None, submit=called.append)
    assert called == []


def test_fold_wakeup_and_deadline_compare_instants():
    from zoneinfo import ZoneInfo

    zone = ZoneInfo("America/New_York")
    first = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0)
    second = first.replace(fold=1)
    planned = replace(order(), command=order().command.model_copy(update={"as_of": first}))

    def run(cutoff, deadline, wakeup):
        current = replace(planned, command=planned.command.model_copy(update={"as_of": cutoff}))

        def action(o, c):
            c.sink.submit(child(o, deadline=deadline))
            c.sink.schedule_wakeup(wakeup)

        return Execution(Algo(action)).plan_batch(current, data=None)

    assert run(first, second, second).next_wakeup.fold == 1
    with pytest.raises(ExecutionRefused, match="next_wakeup"):
        run(second, second, first)
    with pytest.raises(ExecutionRefused, match="deadline"):
        run(second, first, second + timedelta(hours=1))
    assert run(second, second, second + timedelta(hours=1)).children[0].deadline.fold == 1
