import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "joseph_exec_immediate"


def violations(text):
    names = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return [
        name for name in names if name.startswith("joseph_") and name.split(".")[0] != "joseph_exec"
    ]


def test_mutations():
    assert violations("import joseph_other")
    assert violations("from joseph_api import execution")
    assert not violations("from joseph_exec import ChildOrder")


def test_boundary():
    for path in ROOT.rglob("*.py"):
        assert not violations(path.read_text()), path
