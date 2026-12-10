from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from joseph_exec import AsOfView


@dataclass(frozen=True)
class FrozenView:
    as_of: datetime

    def rows(self, capability: str) -> Sequence[Mapping[str, object]]:
        return ()


view: AsOfView = FrozenView(datetime.now())
