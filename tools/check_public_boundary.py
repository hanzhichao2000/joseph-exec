import subprocess
from pathlib import Path

ROOT_FILES = {
    ".gitignore",
    ".pre-commit-config.yaml",
    "AGENTS.md",
    "LICENSE",
    "README.md",
    "pyproject.toml",
    "uv.lock",
}
SUFFIXES = {
    ".github": {".yml"},
    "keywords": {".txt"},
    "src": {".py", ".typed"},
    "tools": {".py"},
    "tests": {".py", ".json"},
    "plugins": {".py", ".typed", ".toml", ".json"},
}
WORDLIST = Path("keywords/public-boundary.txt")


def check(root: Path):
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).split(b"\0")
    entries = subprocess.check_output(["git", "ls-files", "-s", "-z"], cwd=root).split(b"\0")
    symlinks = {
        Path(entry.split(b"\t", 1)[1].decode()) for entry in entries if entry.startswith(b"120000 ")
    }
    if WORDLIST in symlinks or (root / WORDLIST).is_symlink():
        print(f"tracked symlink: {WORDLIST}")
        return 1
    if not (root / WORDLIST).is_file():
        print(f"missing wordlist: {WORDLIST}")
        return 1
    words = [
        (number, line.strip())
        for number, line in enumerate((root / WORDLIST).read_text().splitlines(), 1)
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not words:
        print(f"empty wordlist: {WORDLIST}")
        return 1
    failed = False
    for raw in paths:
        if not raw:
            continue
        path = Path(raw.decode())
        if not (len(path.parts) == 1 and str(path) in ROOT_FILES) and not (
            len(path.parts) > 1 and path.suffix in SUFFIXES.get(path.parts[0], set())
        ):
            print(f"disallowed path: {path}")
            failed = True
        if path in symlinks or (root / path).is_symlink():
            print(f"tracked symlink: {path}")
            failed = True
            continue
        try:
            content = (root / path).read_bytes()
        except OSError as error:
            print(f"cannot read {path}: {error}")
            failed = True
            continue
        if path.suffix.lower() == ".md" and len(content.splitlines()) > 200:
            print(f"Markdown exceeds 200 lines: {path}")
            failed = True
        for number, word in words:
            if path == WORDLIST:
                lines = content.splitlines()
                content_to_check = b"\n".join(
                    line for index, line in enumerate(lines, 1) if index != number
                )
            else:
                content_to_check = content
            if word.encode() in content_to_check:
                print(f"{path}: wordlist line {number}")
                failed = True
    return int(failed)


def main():
    return check(Path.cwd())


if __name__ == "__main__":
    raise SystemExit(main())
