from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol, runtime_checkable

from joseph_api.execution import (
    ExecutionReport,
    OrderCommand,
    OrderOffset,
    OrderSide,
    OrderTiming,
    OrderType,
    PhysicalOrder,
)

ALGO_ENTRY_POINT_GROUP = "joseph_exec.algos"
ALGO_FEATURES = frozenset({"single-physical", "split", "gap-fill"})
OWNER_FEATURES = frozenset({"stepping", "deadline-cancel", "bar", "tick"})
LaterTrigger = Literal["wakeup", "delta"]


@dataclass(frozen=True, slots=True)
class PlannedOrder:
    command: OrderCommand
    decision_id: str
    leg: int


@dataclass(frozen=True, slots=True)
class ChildOrder:
    symbol: str
    side: OrderSide
    offset: OrderOffset
    type: OrderType
    quantity: float
    price: float | None
    timing: OrderTiming
    as_of: datetime
    after: tuple[str, ...] = ()
    order_id: str | None = None
    logical_order_id: str | None = None
    deadline: datetime | None = None


@dataclass(frozen=True, slots=True)
class LaterCallState:
    logical_order_id: str
    requested_quantity: float
    filled_quantity: float
    remaining_quantity: float
    in_flight_orders: tuple[PhysicalOrder, ...]
    admitted_reports: tuple[ExecutionReport, ...]
    remainder: float | None = None


@dataclass(frozen=True, slots=True)
class PlanBatch:
    children: tuple[ChildOrder, ...] = ()
    next_wakeup: datetime | None = None


@runtime_checkable
class AsOfView(Protocol):
    @property
    def as_of(self) -> datetime: ...

    def rows(self, capability: str) -> Sequence[Mapping[str, object]]: ...


class OrderSink(Protocol):
    def submit(self, child: ChildOrder) -> None: ...


class WakeupSink(OrderSink, Protocol):
    def schedule_wakeup(self, at: datetime) -> None: ...


class LaterCallContext(Protocol):
    @property
    def data(self) -> AsOfView: ...

    @property
    def sink(self) -> OrderSink: ...

    @property
    def state(self) -> LaterCallState: ...

    @property
    def trigger(self) -> LaterTrigger: ...

    @property
    def clock(self) -> datetime: ...


class AlgoContext(Protocol):
    @property
    def data(self) -> AsOfView: ...

    @property
    def sink(self) -> OrderSink: ...


@runtime_checkable
class ExecutionAlgo(Protocol):
    algo_id: str
    capabilities: tuple[str, ...]

    def on_order(self, order: PlannedOrder, context: AlgoContext) -> None: ...
