from dataclasses import replace
from datetime import UTC, datetime, timedelta
from importlib.metadata import EntryPoint

import pytest
from joseph_api.execution import OrderCommand

from joseph_exec import (
    ChildOrder,
    ExecutionError,
    ExecutionRefused,
    PlannedOrder,
    check_capabilities,
    open_execution,
)

NOW = datetime(2026, 1, 1)


def planned():
    return PlannedOrder(
        OrderCommand(
            order_id="one",
            symbol="ABC",
            side="BUY",
            offset="OPEN",
            type="MARKET",
            quantity=2,
            timing="next_open",
            as_of=NOW,
            after=("prior",),
        ),
        "decision",
        0,
    )


def child(order):
    return ChildOrder(**order.command.model_dump(exclude={"order_id"}))


class Algo:
    algo_id = "fake"
    capabilities = ()

    def __init__(self, action):
        self.action = action

    def on_order(self, order, context):
        self.action(order, context)


def execution(monkeypatch, action):
    monkeypatch.setattr(
        "joseph_exec.host.discover_execution_algos", lambda: {"fake": lambda: Algo(action)}
    )
    return open_execution("fake")


def test_plan_fills_legacy_child_ids_without_submitting(monkeypatch):
    algo = execution(monkeypatch, lambda order, context: context.sink.submit(child(order)))
    children = algo.plan(planned(), data=None)
    assert len(children) == 1
    assert children[0].order_id == "one"
    assert children[0].logical_order_id == "one"
    assert children[0].deadline is None


@pytest.mark.parametrize("method", ["plan", "execute"])
def test_explicit_wrong_logical_id_refused(monkeypatch, method):
    field = "logical_order_id"
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(replace(child(order), **{field: "wrong"})),
    )
    submitted = []
    with pytest.raises(ExecutionRefused, match=field):
        if method == "plan":
            algo.plan(planned(), data=None)
        else:
            algo.execute(planned(), data=None, submit=submitted.append)
    assert not submitted


@pytest.mark.parametrize("features", [(), ("single-physical",)])
def test_physical_id_can_differ(monkeypatch, features):
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(
            replace(child(order), order_id="physical", logical_order_id="one")
        ),
    )
    algo._algo.features = features
    result = algo.plan(planned(), data=None)
    assert result[0].order_id == "physical"
    assert result[0].logical_order_id == "one"
    submitted = []
    algo.execute(planned(), data=None, submit=submitted.append)
    assert submitted == [planned().command]


def test_legacy_algo_satisfies_protocol():
    from joseph_exec.protocols import ExecutionAlgo

    assert isinstance(Algo(lambda order, context: None), ExecutionAlgo)


@pytest.mark.parametrize("field", ["order_id", "logical_order_id"])
@pytest.mark.parametrize("method", ["plan", "execute"])
def test_feature_algo_missing_id_refused(monkeypatch, field, method):
    ids = {"order_id": "physical", "logical_order_id": "one"}
    ids[field] = None
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(replace(child(order), **ids)),
    )
    algo._algo.features = ()
    submitted = []
    with pytest.raises(ExecutionRefused, match=field):
        if method == "plan":
            algo.plan(planned(), data=None)
        else:
            algo.execute(planned(), data=None, submit=submitted.append)
    assert not submitted


def test_submits_only_after_return_and_context_surface(monkeypatch):
    events = []

    def action(order, context):
        assert {x for x in dir(context) if not x.startswith("_")} == {"data", "sink"}
        context.sink.submit(child(order))
        events.append("return")

    execution(monkeypatch, action).execute(
        planned(), data=None, submit=lambda command: events.append(command)
    )
    assert events == ["return", planned().command]


@pytest.mark.parametrize(
    "field,value",
    [
        ("symbol", "XYZ"),
        ("side", "SELL"),
        ("offset", "CLOSE"),
        ("type", "LIMIT"),
        ("quantity", 1),
        ("quantity", 3),
        ("price", 3),
        ("timing", "same_close"),
        ("as_of", NOW + timedelta(seconds=1)),
        ("after", ()),
        ("after", ("other",)),
    ],
)
def test_changed_child_refused(monkeypatch, field, value):
    submitted = []
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(replace(child(order), **{field: value})),
    )
    with pytest.raises(ExecutionRefused, match=field):
        algo.execute(planned(), data=None, submit=submitted.append)
    assert not submitted


@pytest.mark.parametrize("count", [0, 2])
def test_wrong_count(monkeypatch, count):
    submitted = []

    def action(order, context):
        for _ in range(count):
            context.sink.submit(child(order))

    with pytest.raises(ExecutionRefused, match="one"):
        execution(monkeypatch, action).execute(planned(), data=None, submit=submitted.append)
    assert not submitted


def test_exception_propagates(monkeypatch):
    error = RuntimeError("failure")

    def action(order, context):
        context.sink.submit(child(order))
        raise error

    submitted = []
    with pytest.raises(RuntimeError) as caught:
        execution(monkeypatch, action).execute(planned(), data=None, submit=submitted.append)
    assert caught.value is error and not submitted


def test_no_view(monkeypatch):
    def action(order, context):
        context.data.rows("prices")

    with pytest.raises(ExecutionError, match="no bounded as-of view"):
        execution(monkeypatch, action).execute(planned(), data=None, submit=lambda _: None)


def test_capabilities(monkeypatch):
    algo = execution(monkeypatch, lambda order, context: None)
    algo._algo.capabilities = ("prices",)
    check_capabilities(algo, {"prices"})
    with pytest.raises(ExecutionError, match="prices"):
        check_capabilities(algo, set())


def test_discovery(monkeypatch):
    from joseph_exec import discover_execution_algos

    entry = EntryPoint(name="fake", value="fake:Algo", group="joseph_exec.algos")
    monkeypatch.setattr("joseph_exec.host.entry_points", lambda **kwargs: [entry])
    monkeypatch.setattr(EntryPoint, "load", lambda self: Algo)
    assert discover_execution_algos() == {"fake": Algo}
    monkeypatch.setattr("joseph_exec.host.entry_points", lambda **kwargs: [entry, entry])
    with pytest.raises(ExecutionError, match="duplicate"):
        discover_execution_algos()
    monkeypatch.setattr("joseph_exec.host.entry_points", lambda **kwargs: [entry])
    monkeypatch.setattr(EntryPoint, "load", lambda self: 3)
    with pytest.raises(ExecutionError, match="callable"):
        discover_execution_algos()


def test_bad_and_unknown(monkeypatch):
    monkeypatch.setattr(
        "joseph_exec.host.discover_execution_algos", lambda: {"bad": lambda: object()}
    )
    with pytest.raises(ExecutionError, match="installed"):
        open_execution("missing")
    with pytest.raises(ExecutionError, match="bad"):
        open_execution("bad")


def test_two_legs_and_same_view(monkeypatch):
    view = object()
    seen = []

    def action(order, context):
        assert context.data is view
        seen.append((order.decision_id, order.leg))
        context.sink.submit(child(order))

    algo = execution(monkeypatch, action)
    first = planned()
    second = PlannedOrder(
        first.command.model_copy(update={"order_id": "two"}), first.decision_id, 1
    )
    output = []
    for order in (first, second):
        algo.execute(order, data=view, submit=output.append)
    assert seen == [("decision", 0), ("decision", 1)]
    assert output == [first.command, second.command]


@pytest.mark.parametrize(
    "field,value",
    [
        ("quantity", True),
        ("quantity", 2),
        ("quantity", float("nan")),
        ("price", float("inf")),
        ("after", ["prior"]),
        ("after", (42,)),
        ("as_of", NOW.replace(fold=1)),
        ("as_of", NOW.replace(tzinfo=__import__("datetime").timezone.utc)),
    ],
)
def test_exact_child_identity(monkeypatch, field, value):
    submitted = []
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(replace(child(order), **{field: value})),
    )
    with pytest.raises(ExecutionError, match=f"fake.*one.*{field}"):
        algo.execute(planned(), data=None, submit=submitted.append)
    assert not submitted


def test_child_must_be_child_order(monkeypatch):
    from types import SimpleNamespace

    submitted = []
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(
            SimpleNamespace(**order.command.model_dump(exclude={"order_id"}))
        ),
    )
    with pytest.raises(ExecutionRefused, match="fake.*one.*SimpleNamespace.*ChildOrder"):
        algo.execute(planned(), data=None, submit=submitted.append)
    assert not submitted


def test_same_instant_different_offset_refused(monkeypatch):
    from datetime import timezone

    order = planned()
    aware = order.command.model_copy(update={"as_of": NOW.replace(tzinfo=UTC)})
    order = replace(order, command=aware)
    shifted = aware.as_of.astimezone(timezone(timedelta(hours=1)))
    submitted = []
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(replace(child(order), as_of=shifted)),
    )
    with pytest.raises(ExecutionError, match="fake.*one.*as_of"):
        algo.execute(order, data=None, submit=submitted.append)
    assert not submitted


@pytest.mark.parametrize("timing,waits", [("next_open", ("close",)), ("same_close", ())])
def test_roll_orders_keep_waits(monkeypatch, timing, waits):
    base = planned()
    close = PlannedOrder(
        base.command.model_copy(
            update={"order_id": "close", "offset": "CLOSE", "timing": timing, "after": ()}
        ),
        "roll",
        0,
    )
    opening = PlannedOrder(
        base.command.model_copy(
            update={"order_id": "open", "offset": "OPEN", "timing": timing, "after": waits}
        ),
        "roll",
        1,
    )
    observed = []
    algo = execution(monkeypatch, lambda order, context: context.sink.submit(child(order)))
    algo.execute(close, data=None, submit=observed.append)
    algo.execute(opening, data=None, submit=observed.append)
    assert observed == [close.command, opening.command]
    assert [item.after for item in observed] == [(), waits]


@pytest.mark.parametrize("value", [True, 1])
def test_one_float_refuses_boolean_and_integer(monkeypatch, value):
    order = planned()
    order = replace(order, command=order.command.model_copy(update={"quantity": 1.0}))
    submitted = []
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(replace(child(order), quantity=value)),
    )
    with pytest.raises(ExecutionError, match="fake.*one.*quantity"):
        algo.execute(order, data=None, submit=submitted.append)
    assert not submitted


@pytest.mark.parametrize(
    "planned_zone,child_zone,accepted",
    [
        (
            __import__("datetime").timezone(timedelta(hours=8)),
            __import__("zoneinfo").ZoneInfo("Asia/Shanghai"),
            False,
        ),
        (UTC, UTC, True),
        (__import__("zoneinfo").ZoneInfo("UTC"), __import__("zoneinfo").ZoneInfo("UTC"), True),
    ],
)
def test_timezone_representation(monkeypatch, planned_zone, child_zone, accepted):
    order = planned()
    order = replace(
        order, command=order.command.model_copy(update={"as_of": NOW.replace(tzinfo=planned_zone)})
    )
    submitted = []
    algo = execution(
        monkeypatch,
        lambda order, context: context.sink.submit(
            replace(child(order), as_of=order.command.as_of.replace(tzinfo=child_zone))
        ),
    )
    if accepted:
        algo.execute(order, data=None, submit=submitted.append)
        assert submitted == [order.command]
    else:
        with pytest.raises(ExecutionError, match="fake.*one.*as_of"):
            algo.execute(order, data=None, submit=submitted.append)
        assert not submitted
