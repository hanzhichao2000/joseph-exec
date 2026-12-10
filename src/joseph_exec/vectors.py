import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import rfc8785
from joseph_api.execution import OrderCommand

from .host import ExecutionError, open_execution
from .protocols import PlannedOrder


def canonicalize(value: object) -> bytes:
    return rfc8785.dumps(cast(Any, value))


def digest(value: object) -> str:
    return hashlib.sha256(canonicalize(value)).hexdigest()


@dataclass(frozen=True, slots=True)
class VectorResult:
    name: str


@dataclass(frozen=True, slots=True)
class _View:
    as_of: datetime
    data: dict[str, list[dict[str, object]]]

    def rows(self, capability: str) -> Sequence[Mapping[str, object]]:
        if capability not in self.data:
            raise ExecutionError(f"view does not contain {capability!r}")
        return self.data[capability]


def run_vectors(path: Path, name: str) -> list[VectorResult]:
    vector: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if vector.get("schema") != 1 or vector.get("algorithm") != name:
        raise ExecutionError("vector schema or algorithm mismatch")
    results = []
    for case in vector["cases"]:
        case_name = case["name"]
        payload = case["input"]
        if digest(payload) != vector["digests"].get(case_name):
            raise ExecutionError(f"case {case_name}: digest mismatch")
        order = PlannedOrder(
            OrderCommand.model_validate(payload["order"]), payload["decision_id"], payload["leg"]
        )
        view_data = payload["view"]
        view = (
            None
            if view_data is None
            else _View(datetime.fromisoformat(view_data["as_of"]), view_data["rows"])
        )
        actual: list[OrderCommand] = []
        expected = case["expect"]
        try:
            open_execution(name).execute(order, data=cast(Any, view), submit=actual.append)
        except ExecutionError as error:
            if "refusal" not in expected or expected["refusal"] not in str(error):
                raise ExecutionError(f"case {case_name}: unexpected refusal: {error}") from error
        else:
            if "refusal" in expected or actual != [
                OrderCommand.model_validate(item) for item in expected["child_orders"]
            ]:
                raise ExecutionError(f"case {case_name}: child orders differ")
        results.append(VectorResult(case_name))
    return results
