import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "joseph_exec_immediate"


def violations(text, package="joseph_exec_immediate"):
    names = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = importlib.util.resolve_name("." * node.level + module, package)
            if module:
                names.append(module)
            for alias in node.names:
                names.extend((alias.name, f"{module}.{alias.name}"))
    allowed = {"joseph_exec", "joseph_api", "joseph_exec_immediate"}
    return [
        name for name in names if name.startswith("joseph_") and name.split(".")[0] not in allowed
    ]


def test_mutations():
    for source in (
        "import joseph_other",
        "from joseph_other import x",
        "from joseph_api import joseph_other",
        "from . import joseph_other",
        "import joseph_exec_other",
    ):
        assert violations(source), source
    assert not violations("from joseph_api.execution import OrderCommand")
    assert not violations("from joseph_exec import ChildOrder")


def test_boundary():
    for path in ROOT.rglob("*.py"):
        package = ".".join(("joseph_exec_immediate", *path.relative_to(ROOT).parent.parts))
        assert not violations(path.read_text(), package), path
