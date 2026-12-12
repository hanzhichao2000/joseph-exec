from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from importlib.metadata import entry_points
from math import isfinite
from typing import Any, cast

from joseph_api.execution import OrderCommand

from .protocols import (
    ALGO_ENTRY_POINT_GROUP,
    ALGO_FEATURES,
    OWNER_FEATURES,
    AsOfView,
    ChildOrder,
    ExecutionAlgo,
    LaterCallState,
    LaterTrigger,
    OrderSink,
    PlanBatch,
    PlannedOrder,
)


class ExecutionError(Exception):
    pass


class ExecutionRefused(ExecutionError):
    pass


AlgoFactory = Callable[..., ExecutionAlgo]


def discover_execution_algos() -> dict[str, AlgoFactory]:
    entries = list(entry_points(group=ALGO_ENTRY_POINT_GROUP))
    names = [entry.name for entry in entries]
    if len(names) != len(set(names)):
        raise ExecutionError(f"duplicate algorithm entry points: {sorted(names)}")
    result = {}
    for entry in entries:
        factory = entry.load()
        if not callable(factory):
            raise ExecutionError(f"algorithm {entry.name!r} is not callable")
        result[entry.name] = cast(AlgoFactory, factory)
    return result


def open_execution(name: str, **inputs: Any) -> "Execution":
    factories = discover_execution_algos()
    if name not in factories:
        raise ExecutionError(f"unknown algorithm {name!r}; installed ids: {sorted(factories)}")
    algo = factories[name](**inputs)
    if not isinstance(algo, ExecutionAlgo):
        raise ExecutionError(f"algorithm {name!r} does not implement ExecutionAlgo")
    return Execution(algo)


class _MissingView:
    @property
    def as_of(self) -> datetime:
        raise ExecutionError("no bounded as-of view on this path")

    def rows(self, capability: str) -> Sequence[Mapping[str, object]]:
        raise ExecutionError("no bounded as-of view on this path")


class _Sink:
    def __init__(self, order_id: str) -> None:
        self._order_id = order_id
        self.children: list[ChildOrder] = []
        self.next_wakeup: datetime | None = None
        self._scheduled = False

    def submit(self, child: ChildOrder) -> None:
        self.children.append(child)

    def schedule_wakeup(self, at: datetime) -> None:
        if self._scheduled:
            raise ExecutionRefused(
                f"planned order {self._order_id!r}: next_wakeup scheduled more than once"
            )
        self._scheduled = True
        self.next_wakeup = at


@dataclass(frozen=True, slots=True)
class _Context:
    data: AsOfView
    sink: OrderSink


@dataclass(frozen=True, slots=True)
class _LaterContext:
    data: AsOfView
    sink: OrderSink
    state: LaterCallState
    trigger: LaterTrigger
    clock: datetime


def _same_time(a: object, b: datetime) -> bool:
    return (
        isinstance(a, datetime)
        and a == b
        and a.utcoffset() == b.utcoffset()
        and a.fold == b.fold
        and type(a.tzinfo) is type(b.tzinfo)
        and a.tzinfo == b.tzinfo
    )


def _instant(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.utcoffset() is not None else value


class Execution:
    def __init__(self, algo: ExecutionAlgo) -> None:
        self._algo = algo

    @property
    def algo_id(self) -> str:
        return self._algo.algo_id

    @property
    def capabilities(self) -> tuple[str, ...]:
        return self._algo.capabilities

    @property
    def features(self) -> tuple[str, ...]:
        return getattr(self._algo, "features", ())

    @property
    def owner_needs(self) -> tuple[str, ...]:
        return getattr(self._algo, "owner_needs", ())

    def execute(
        self, order: PlannedOrder, *, data: AsOfView | None, submit: Callable[[OrderCommand], None]
    ) -> None:
        if "split" in self.features:
            raise ExecutionRefused(
                f"algorithm {self.algo_id!r}: split algorithms require plan_batch/plan_later, not execute"
            )
        self.plan(order, data=data)
        submit(order.command)

    def plan(self, order: PlannedOrder, *, data: AsOfView | None) -> tuple[ChildOrder, ...]:
        return self.plan_batch(order, data=data).children

    def plan_batch(self, order: PlannedOrder, *, data: AsOfView | None) -> PlanBatch:
        sink = _Sink(order.command.order_id)
        self._algo.on_order(
            order, _Context(data if data is not None else cast(AsOfView, _MissingView()), sink)
        )
        prefix = f"algorithm {self.algo_id!r}, planned order {order.command.order_id!r}"
        if not sink.children:
            raise ExecutionRefused(f"{prefix}: no child order")
        if "split" in self.features:
            return self._split_batch(order, sink, order.command.as_of)
        if sink._scheduled:
            raise ExecutionRefused(f"{prefix}: next_wakeup not allowed")
        if len(sink.children) != 1:
            raise ExecutionRefused(f"{prefix}: more than one child order: {sink.children!r}")
        child = sink.children[0]
        if not isinstance(child, ChildOrder):
            raise ExecutionRefused(f"{prefix}: child {type(child).__name__} is not a ChildOrder")
        if child.deadline is not None:
            raise ExecutionRefused(f"{prefix}: deadline not allowed")
        differences = [
            f.name
            for f in fields(ChildOrder)
            if f.name not in {"order_id", "logical_order_id", "deadline"}
            and (
                type(getattr(child, f.name)) is not type(getattr(order.command, f.name))
                or getattr(child, f.name) != getattr(order.command, f.name)
            )
        ]
        legacy = not hasattr(self._algo, "features")
        if (child.logical_order_id is None and not legacy) or (
            child.logical_order_id is not None
            and (
                type(child.logical_order_id) is not str
                or child.logical_order_id != order.command.order_id
            )
        ):
            differences.append("logical_order_id")
        if (child.order_id is None and not legacy) or (
            child.order_id is not None and type(child.order_id) is not str
        ):
            differences.append("order_id")
        if isinstance(child.as_of, datetime) and (
            child.as_of.utcoffset() != order.command.as_of.utcoffset()
            or child.as_of.fold != order.command.as_of.fold
            or type(child.as_of.tzinfo) is not type(order.command.as_of.tzinfo)
            or child.as_of.tzinfo != order.command.as_of.tzinfo
        ):
            differences.append("as_of")
        if not isinstance(child.after, tuple) or any(type(item) is not str for item in child.after):
            differences.append("after")
        for name in ("quantity", "price"):
            value = getattr(child, name)
            if value is not None and isinstance(value, (float, int)) and not isfinite(value):
                differences.append(name)
        if differences:
            raise ExecutionRefused(f"{prefix}: child {child!r} differs in {', '.join(differences)}")
        return PlanBatch(
            (
                replace(
                    child,
                    order_id=order.command.order_id if child.order_id is None else child.order_id,
                    logical_order_id=(
                        order.command.order_id
                        if child.logical_order_id is None
                        else child.logical_order_id
                    ),
                ),
            )
        )

    def plan_later(
        self,
        order: PlannedOrder,
        *,
        state: LaterCallState,
        trigger: LaterTrigger,
        clock: datetime,
        data: AsOfView | None,
    ) -> PlanBatch:
        if "split" not in self.features:
            raise ExecutionRefused(f"algorithm {self.algo_id!r} requires split")
        if trigger == "delta":
            if "gap-fill" not in self.features:
                raise ExecutionRefused(f"algorithm {self.algo_id!r} requires gap-fill")
            if state.remainder is None or not state.remainder > 0:
                raise ExecutionRefused(f"algorithm {self.algo_id!r}: invalid remainder")
        if state.logical_order_id != order.command.order_id:
            raise ExecutionError(f"algorithm {self.algo_id!r}: logical_order_id mismatch")
        later = getattr(self._algo, "on_later", None)
        if not callable(later):
            raise ExecutionRefused(f"algorithm {self.algo_id!r}: missing on_later")
        if data is not None and not _same_time(data.as_of, clock):
            raise ExecutionRefused(f"algorithm {self.algo_id!r}: cutoff mismatch")
        sink = _Sink(order.command.order_id)
        later(
            order,
            _LaterContext(
                data if data is not None else _MissingView(), sink, state, trigger, clock
            ),
        )
        return self._split_batch(order, sink, clock)

    def _split_batch(self, order: PlannedOrder, sink: _Sink, cutoff: datetime) -> PlanBatch:
        prefix = f"algorithm {self.algo_id!r}, planned order {order.command.order_id!r}"

        def refuse(reason: str) -> None:
            raise ExecutionRefused(f"{prefix}: {reason}")

        if sink._scheduled:
            wakeup = sink.next_wakeup
            if (
                not isinstance(wakeup, datetime)
                or ((wakeup.utcoffset() is None) != (cutoff.utcoffset() is None))
                or _instant(wakeup) <= _instant(cutoff)
            ):
                refuse("invalid next_wakeup")
        ids: set[str] = set()
        for child in sink.children:
            if not isinstance(child, ChildOrder):
                refuse("child is not a ChildOrder")
                continue
            for name in ("symbol", "side", "offset", "timing", "after"):
                actual, expected = getattr(child, name), getattr(order.command, name)
                if type(actual) is not type(expected) or actual != expected:
                    refuse(f"invalid {name}")
            if not isinstance(child.after, tuple) or any(type(x) is not str for x in child.after):
                refuse("invalid after")
            if type(child.type) is not str or child.type not in ("MARKET", "LIMIT"):
                refuse("invalid type")
            if (
                type(child.quantity) not in (int, float)
                or not isfinite(child.quantity)
                or child.quantity <= 0
            ):
                refuse("invalid quantity")
            if child.price is not None and (
                type(child.price) not in (int, float)
                or not isfinite(child.price)
                or child.price <= 0
            ):
                refuse("invalid price")
            if child.type == "LIMIT" and child.price is None:
                refuse("invalid price")
            if type(child.order_id) is not str or not child.order_id or child.order_id in ids:
                refuse("invalid or duplicate order_id")
            ids.add(cast(str, child.order_id))
            if (
                type(child.logical_order_id) is not str
                or child.logical_order_id != order.command.order_id
            ):
                refuse("invalid logical_order_id")
            if not _same_time(child.as_of, cutoff):
                refuse("invalid as_of")
            if child.deadline is not None and (
                not isinstance(child.deadline, datetime)
                or type(child.deadline.tzinfo) is not type(cutoff.tzinfo)
                or child.deadline.tzinfo != cutoff.tzinfo
                or ((child.deadline.utcoffset() is None) != (cutoff.utcoffset() is None))
                or _instant(child.deadline) < _instant(cutoff)
            ):
                refuse("invalid deadline")
        return PlanBatch(tuple(sink.children), sink.next_wakeup)


def validate_declaration(execution: Execution) -> None:
    for values, allowed, label in (
        (execution.features, ALGO_FEATURES, "feature"),
        (execution.owner_needs, OWNER_FEATURES, "owner need"),
    ):
        seen: set[str] = set()
        for value in values:
            if value not in allowed or value in seen:
                raise ExecutionError(f"algorithm {execution.algo_id!r}: invalid {label} {value!r}")
            seen.add(value)
    features, needs = execution.features, execution.owner_needs
    if ("single-physical" in features) == ("split" in features):
        raise ExecutionError(
            f"algorithm {execution.algo_id!r}: require exactly one of single-physical and split"
        )
    if "gap-fill" in features and "split" not in features:
        raise ExecutionError(f"algorithm {execution.algo_id!r}: gap-fill requires split")
    if "split" in features and "stepping" not in needs:
        raise ExecutionError(f"algorithm {execution.algo_id!r}: split requires stepping")
    if "gap-fill" in features and "deadline-cancel" not in needs:
        raise ExecutionError(f"algorithm {execution.algo_id!r}: gap-fill requires deadline-cancel")


def check_capabilities(execution: Execution, admitted: Collection[str]) -> None:
    missing = set(execution.capabilities) - set(admitted)
    if missing:
        raise ExecutionError(
            f"algorithm {execution.algo_id!r} has unadmitted capabilities: {sorted(missing)}"
        )
