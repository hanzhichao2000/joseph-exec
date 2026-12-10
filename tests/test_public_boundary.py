import subprocess
from pathlib import Path

import pytest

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


def manifest(root):
    paths = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
    (root / "public-files.allow").write_text(
        "\n".join(sorted(set(paths) | {"public-files.allow"})) + "\n"
    )
    stage(root)


def test_unlisted_nested_file(tmp_path):
    root = repo(tmp_path)
    stage(root)
    manifest(root)
    path = root / "src" / "unexpected" / "private.py"
    path.parent.mkdir(parents=True)
    path.write_text("ok")
    stage(root)
    result = run(root)
    assert result.returncode != 0 and "src/unexpected/private.py" in result.stdout


def test_stale_entry(tmp_path):
    root = repo(tmp_path)
    stage(root)
    manifest(root)
    with (root / "public-files.allow").open("a") as file:
        file.write("stale.py\n")
    result = run(root)
    assert result.returncode != 0 and "stale.py" in result.stdout


@pytest.mark.parametrize("kind", ["missing", "empty", "symlink"])
def test_invalid_manifest(tmp_path, kind):
    root = repo(tmp_path)
    path = root / "public-files.allow"
    if kind == "empty":
        path.write_text("# comment\n")
    elif kind == "symlink":
        path.symlink_to(root / "keywords" / "public-boundary.txt")
    stage(root)
    result = run(root)
    assert result.returncode != 0 and "manifest" in result.stdout.lower()


def test_literal_reported(tmp_path):
    root = repo(tmp_path)
    (root / "README.md").write_text("needle\n")
    stage(root)
    manifest(root)
    result = run(root)
    assert result.returncode != 0 and "README.md: wordlist line 1" in result.stdout


@pytest.mark.parametrize("wordlist", [None, "# comment\n\n"])
def test_missing_and_empty_wordlist(tmp_path, wordlist):
    root = repo(tmp_path, wordlist)
    stage(root)
    manifest(root)
    result = run(root)
    assert result.returncode != 0 and "wordlist" in result.stdout


def test_markdown_line_limit(tmp_path):
    root = repo(tmp_path)
    (root / "README.md").write_text("ok\n" * 201)
    stage(root)
    manifest(root)
    result = run(root)
    assert result.returncode != 0 and "Markdown" in result.stdout


def test_repository_passes():
    root = SCRIPT.parents[1]
    assert run(root).returncode == 0
    paths = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
    entries = (root / "public-files.allow").read_text().splitlines()
    assert entries == sorted(paths)


def test_tracked_symlink_not_read(tmp_path):
    root = repo(tmp_path)
    (root / "src").mkdir()
    (root / "src" / "link.py").symlink_to(root / "README.md")
    (root / "README.md").write_text("needle")
    stage(root)
    manifest(root)
    result = run(root)
    assert result.returncode != 0 and "src/link.py" in result.stdout
    assert "src/link.py: wordlist" not in result.stdout


def test_symlink_wordlist_not_read(tmp_path):
    root = repo(tmp_path, None)
    (root / "README.md").write_text("needle")
    (root / "keywords" / "public-boundary.txt").symlink_to(root / "README.md")
    stage(root)
    manifest(root)
    result = run(root)
    assert result.returncode != 0 and "symlink" in result.stdout


def test_staged_symlink_replaced_in_worktree(tmp_path):
    root = repo(tmp_path)
    (root / "src").mkdir()
    link = root / "src" / "link.py"
    link.symlink_to("missing")
    stage(root)
    manifest(root)
    link.unlink()
    link.write_text("ok")
    result = run(root)
    assert result.returncode != 0 and "symlink" in result.stdout


def test_worktree_symlink_replaces_indexed_file(tmp_path):
    root = repo(tmp_path)
    (root / "source.py").write_text("safe")
    stage(root)
    manifest(root)
    (root / "source.py").unlink()
    (root / "source.py").symlink_to(root / "keywords" / "public-boundary.txt")
    result = run(root)
    assert result.returncode != 0 and "symlink" in result.stdout
    assert "source.py: wordlist" not in result.stdout


def test_wordlist_own_line_only_is_excluded(tmp_path):
    root = repo(tmp_path, "needle\nneedle\n")
    stage(root)
    manifest(root)
    result = run(root)
    assert result.returncode != 0 and "keywords/public-boundary.txt: wordlist line" in result.stdout


def test_manifest_paths_are_exact(tmp_path):
    root = repo(tmp_path)
    stage(root)
    manifest(root)
    path = root / "public-files.allow"
    path.write_text(
        path.read_text().replace("keywords/public-boundary.txt", "keywords/./public-boundary.txt")
    )
    result = run(root)
    assert result.returncode != 0 and "unlisted" in result.stdout and "stale" in result.stdout
