import subprocess
from pathlib import Path

MANIFEST = Path("public-files.allow")
WORDLIST = Path("keywords/public-boundary.txt")


def check(root: Path):
    entries = subprocess.check_output(["git", "ls-files", "-s", "-z"], cwd=root).split(b"\0")
    paths = set()
    symlinks = set()
    for entry in entries:
        if entry:
            metadata, raw_path = entry.split(b"\t", 1)
            path = Path(raw_path.decode())
            paths.add(path)
            if metadata.startswith(b"120000 "):
                symlinks.add(path)

    def is_symlink(path):
        return path in symlinks or (root / path).is_symlink()

    failed = False
    for path in sorted(paths):
        if is_symlink(path):
            print(f"tracked symlink: {path}")
            failed = True

    if is_symlink(MANIFEST) or not (root / MANIFEST).is_file():
        print(f"missing or symlinked manifest: {MANIFEST}")
        return 1
    listed = [
        line.strip()
        for line in (root / MANIFEST).read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not listed:
        print(f"empty manifest: {MANIFEST}")
        return 1
    tracked_names = {str(path) for path in paths}
    listed_paths = set(listed)
    for path in sorted(tracked_names - listed_paths):
        print(f"unlisted tracked path: {path}")
        failed = True
    for path in sorted(listed_paths - tracked_names):
        print(f"stale manifest entry: {path}")
        failed = True

    if is_symlink(WORDLIST) or not (root / WORDLIST).is_file():
        print(f"missing or symlinked wordlist: {WORDLIST}")
        return 1
    words = [
        (number, line.strip())
        for number, line in enumerate((root / WORDLIST).read_text().splitlines(), 1)
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not words:
        print(f"empty wordlist: {WORDLIST}")
        return 1
    for path in sorted(paths):
        if is_symlink(path):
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
