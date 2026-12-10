import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "check_public_boundary.py"


def run(root):
    return subprocess.run(
        ["python3", str(SCRIPT)], cwd=root, text=True, capture_output=True, check=False
    )


def repo(tmp_path, wordlist="needle\n"):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "keywords").mkdir()
    if wordlist is not None:
        (tmp_path / "keywords" / "public-boundary.txt").write_text(wordlist)
    return tmp_path


def stage(root):
    subprocess.run(["git", "add", "."], cwd=root, check=True)


def test_literal_reported(tmp_path):
    root = repo(tmp_path)
    (root / "README.md").write_text("needle\n")
    stage(root)
    result = run(root)
    assert result.returncode != 0 and "README.md" in result.stdout and "1" in result.stdout


def test_missing_and_empty_lists(tmp_path):
    root = repo(tmp_path, None)
    stage(root)
    assert run(root).returncode != 0
    (root / "keywords" / "public-boundary.txt").write_text("# comment\n\n")
    stage(root)
    assert run(root).returncode != 0


def test_disallowed_entry(tmp_path):
    root = repo(tmp_path)
    (root / "bad").write_text("ok")
    stage(root)
    assert run(root).returncode != 0


def test_markdown_line_limit(tmp_path):
    root = repo(tmp_path)
    (root / "README.md").write_text("ok\n" * 201)
    stage(root)
    assert run(root).returncode != 0


def test_repository_passes():
    assert run(SCRIPT.parents[1]).returncode == 0


def test_disallowed_descendant_suffixes(tmp_path):
    root = repo(tmp_path)
    (root / "src").mkdir()
    (root / "src" / "notes.md").write_text("ok")
    (root / "src" / "data.json").write_text("ok")
    stage(root)
    result = run(root)
    assert result.returncode != 0
    assert "src/notes.md" in result.stdout and "src/data.json" in result.stdout


def test_tracked_symlink_not_read(tmp_path):
    root = repo(tmp_path)
    (root / "src").mkdir()
    (root / "src" / "link.py").symlink_to(root / "README.md")
    (root / "README.md").write_text("needle")
    stage(root)
    result = run(root)
    assert result.returncode != 0 and "src/link.py" in result.stdout
    assert "src/link.py: wordlist" not in result.stdout


def test_symlink_wordlist_not_read(tmp_path):
    root = repo(tmp_path, None)
    (root / "README.md").write_text("needle")
    (root / "keywords" / "public-boundary.txt").symlink_to(root / "README.md")
    stage(root)
    result = run(root)
    assert result.returncode != 0 and "symlink" in result.stdout


def test_staged_symlink_replaced_in_worktree(tmp_path):
    root = repo(tmp_path)
    (root / "src").mkdir()
    link = root / "src" / "link.py"
    link.symlink_to("missing")
    stage(root)
    link.unlink()
    link.write_text("ok")
    result = run(root)
    assert result.returncode != 0 and "symlink" in result.stdout
