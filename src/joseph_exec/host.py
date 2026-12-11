from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import datetime
from importlib.metadata import entry_points
from math import isfinite
from typing import Any, cast

from joseph_api.execution import OrderCommand

from .protocols import (
    ALGO_ENTRY_POINT_GROUP,
    AsOfView,
    ChildOrder,
    ExecutionAlgo,
    OrderSink,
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
    if (
        not hasattr(algo, "algo_id")
        or not hasattr(algo, "capabilities")
        or not callable(getattr(algo, "on_order", None))
    ):
        raise ExecutionError(f"algorithm {name!r} does not implement ExecutionAlgo")
    return Execution(algo)


class _MissingView:
    @property
    def as_of(self) -> datetime:
        raise ExecutionError("no bounded as-of view on this path")

    def rows(self, capability: str) -> Sequence[Mapping[str, object]]:
        raise ExecutionError("no bounded as-of view on this path")


class _Sink:
    def __init__(self) -> None:
        self.children: list[ChildOrder] = []

    def submit(self, child: ChildOrder) -> None:
        self.children.append(child)


@dataclass(frozen=True, slots=True)
class _Context:
    data: AsOfView
    sink: OrderSink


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

    def execute(
        self, order: PlannedOrder, *, data: AsOfView | None, submit: Callable[[OrderCommand], None]
    ) -> None:
        self.plan(order, data=data)
        submit(order.command)

    def plan(self, order: PlannedOrder, *, data: AsOfView | None) -> tuple[ChildOrder, ...]:
        sink = _Sink()
        self._algo.on_order(
            order, _Context(data if data is not None else cast(AsOfView, _MissingView()), sink)
        )
        prefix = f"algorithm {self.algo_id!r}, planned order {order.command.order_id!r}"
        if not sink.children:
            raise ExecutionRefused(f"{prefix}: no child order")
        if len(sink.children) != 1:
            raise ExecutionRefused(f"{prefix}: more than one child order: {sink.children!r}")
        child = sink.children[0]
        if not isinstance(child, ChildOrder):
            raise ExecutionRefused(f"{prefix}: child {type(child).__name__} is not a ChildOrder")
        differences = [
            f.name
            for f in fields(ChildOrder)
            if f.name not in {"order_id", "logical_order_id", "deadline"}
            and (
                type(getattr(child, f.name)) is not type(getattr(order.command, f.name))
                or getattr(child, f.name) != getattr(order.command, f.name)
            )
        ]
        if child.logical_order_id is not None and (
            type(child.logical_order_id) is not str
            or child.logical_order_id != order.command.order_id
        ):
            differences.append("logical_order_id")
        if child.order_id is not None and (
            type(child.order_id) is not str
            or ("single-physical" in self.features and child.order_id != order.command.order_id)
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
        return (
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


def check_capabilities(execution: Execution, admitted: Collection[str]) -> None:
    missing = set(execution.capabilities) - set(admitted)
    if missing:
        raise ExecutionError(
            f"algorithm {execution.algo_id!r} has unadmitted capabilities: {sorted(missing)}"
        )
