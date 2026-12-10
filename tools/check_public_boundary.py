import subprocess
from pathlib import Path

ALLOWED = {
    ".github",
    ".gitignore",
    ".pre-commit-config.yaml",
    "AGENTS.md",
    "LICENSE",
    "README.md",
    "keywords",
    "plugins",
    "pyproject.toml",
    "src",
    "tests",
    "tools",
    "uv.lock",
}
WORDLIST = Path("keywords/public-boundary.txt")


def main():
    if not WORDLIST.is_file():
        print(f"missing wordlist: {WORDLIST}")
        return 1
    words = [
        (number, line.strip())
        for number, line in enumerate(WORDLIST.read_text().splitlines(), 1)
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not words:
        print(f"empty wordlist: {WORDLIST}")
        return 1
    paths = subprocess.check_output(["git", "ls-files", "-z"]).split(b"\0")
    failed = False
    for raw in paths:
        if not raw:
            continue
        path = Path(raw.decode())
        if path.parts[0] not in ALLOWED:
            print(f"disallowed top-level entry: {path}")
            failed = True
        try:
            content = path.read_bytes()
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


if __name__ == "__main__":
    raise SystemExit(main())
