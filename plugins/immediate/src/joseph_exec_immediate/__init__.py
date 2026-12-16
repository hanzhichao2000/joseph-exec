from joseph_exec import AlgoContext, ChildOrder, ExecutionRefused, PlannedOrder


class Immediate:
    algo_id = "immediate"
    capabilities: tuple[str, ...] = ()
    features: tuple[str, ...] = ("single-physical",)

    def on_order(self, order: PlannedOrder, context: AlgoContext) -> None:
        command = order.command
        if command.quantity is None:
            raise ExecutionRefused("immediate requires quantity")
        context.sink.submit(
            ChildOrder(
                symbol=command.symbol,
                side=command.side,
                offset=command.offset,
                type=command.type,
                quantity=command.quantity,
                price=command.price,
                timing=command.timing,
                as_of=command.as_of,
                after=command.after,
                order_id=command.order_id,
                logical_order_id=command.order_id,
            )
        )
