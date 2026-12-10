# joseph-exec

Execution for the joseph-* family: an algorithm host plus reference algorithms. The order owner
hands the host one planned order at a time; the attached algorithm, discovered by entry point,
hands child orders to a sink that forwards to the order owner. An algorithm never sees the order
owner, the host, the account or a gateway.

Status: scaffold. The public contract will be `contracts/execution-seam-protocol.md` in
[joseph-docs-public](https://github.com/hanzhichao2000/joseph-docs-public).
