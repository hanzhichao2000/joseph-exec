from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable

from joseph_api.execution import OrderCommand, OrderOffset, OrderSide, OrderTiming, OrderType

ALGO_ENTRY_POINT_GROUP = "joseph_exec.algos"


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


@runtime_checkable
class AsOfView(Protocol):
    @property
    def as_of(self) -> datetime: ...

    def rows(self, capability: str) -> Sequence[Mapping[str, object]]: ...


class OrderSink(Protocol):
    def submit(self, child: ChildOrder) -> None: ...


class AlgoContext(Protocol):
    @property
    def data(self) -> AsOfView: ...

    @property
    def sink(self) -> OrderSink: ...


@runtime_checkable
class ExecutionAlgo(Protocol):
    algo_id: str
    capabilities: tuple[str, ...]
    features: tuple[str, ...]

    def on_order(self, order: PlannedOrder, context: AlgoContext) -> None: ...
