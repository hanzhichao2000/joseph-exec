# joseph-exec

Execution for the joseph-* family: an algorithm host plus reference algorithms. The order owner
hands the host one planned order at a time; the attached algorithm, discovered by entry point,
hands child orders to a sink for validation. `Execution.plan` returns validated physical child
orders without submitting them; `Execution.execute` retains the legacy command-submission path.
Algorithms may expose `features` separately from view `capabilities`; immediate declares
`("single-physical",)` and emits the planned ID as its physical ID. Other algorithms may assign a
different physical ID, while the logical order ID must match the planned ID. Algorithms declaring
`features` must provide both IDs; missing IDs from legacy algorithms without `features` default
to the planned ID. An algorithm never sees the order owner,
the host, the account or a gateway.

Install both `joseph-exec` and `joseph-exec-immediate`; `open_execution("immediate")` discovers
its algorithm through the installed plugin. Immediate requires a quantity and raises
`ExecutionRefused` before submission for cash budgets or funding order references.

```python
from datetime import datetime, timezone
from joseph_api.execution import OrderCommand
from joseph_exec import PlannedOrder, open_execution

command = OrderCommand(order_id="one", symbol="ABC", side="BUY", offset="OPEN", type="MARKET",
                       quantity=1, timing="same_close", as_of=datetime.now(timezone.utc))
execution = open_execution("immediate")
execution.execute(PlannedOrder(command, "decision", 0), data=None, submit=print)
```

The public contract will be `contracts/execution-seam-protocol.md` in
[joseph-docs-public](https://github.com/hanzhichao2000/joseph-docs-public).
