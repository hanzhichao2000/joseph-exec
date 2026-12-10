import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "joseph_exec"


def violations(text):
    names = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                names.append(node.module)
            if not node.module or node.module == "joseph_exec":
                names.extend(alias.name for alias in node.names)
    return [
        name
        for name in names
        if name.startswith("joseph_") and name.split(".")[0] not in {"joseph_exec", "joseph_api"}
    ]


def test_mutations():
    assert violations("import joseph_exec_other")
    assert violations("from joseph_other import x")
    assert not violations("from joseph_api.execution import OrderCommand")


def test_boundary():
    for path in ROOT.rglob("*.py"):
        text = path.read_text()
        assert not violations(text), path
        assert "imme" + "diate" not in text.lower(), path
