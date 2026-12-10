# joseph-exec contributor instructions

This repository owns the execution seam host, the sink checks and the algorithm protocol. Discover
algorithms by entry point. Keep algorithm implementations in separate plugins. Orders, positions
and accounting belong to the order owner.

## Local checks

The root and `plugins/immediate` are separate distributions in one uv workspace. Run from the
repository root with Python 3.11 or newer. The development checks match CI.

```sh
joseph-dev check-keywords keywords/public-boundary.txt .
uv lock --check
uv sync --locked --all-packages --extra dev
.venv/bin/pre-commit run --all-files
.venv/bin/ruff check src tests plugins
.venv/bin/ruff format --check src tests plugins
.venv/bin/mypy
.venv/bin/pytest -q tests plugins/immediate/tests
mkdir -p "$HOME/.cache"
check_dir=$(mktemp -d -p "$HOME/.cache")
uv build --wheel --out-dir "$check_dir/wheels" .
uv build --wheel --out-dir "$check_dir/wheels" plugins/immediate
python3 -m venv "$check_dir/clean"
uv pip install --python "$check_dir/clean/bin/python" "$check_dir"/wheels/*.whl
(cd "$check_dir" && ./clean/bin/python -c 'import joseph_exec; assert "immediate" in joseph_exec.discover_execution_algos()')
(cd "$check_dir" && ./clean/bin/python -c 'import importlib.resources as r, joseph_exec, joseph_exec_immediate; assert all(r.files(m).joinpath("py.typed").is_file() for m in (joseph_exec, joseph_exec_immediate))')
rm -rf "$check_dir"
```

The keyword check uses the installed `joseph-dev` and the publishable wordlist. It catches only
listed literals; review for uncovered private material separately. Run it from a clean checkout:
it reads paths from the Git index and content from the working tree.

## Dependencies and releases

Joseph dependencies are pinned to a full commit SHA, never to a branch or a version range: of a
released upstream tag, or, until the owner confirms the formal review (the dev phase), of a commit
on the upstream's `main` whose `main` CI is green. Pin `joseph-api` in `pyproject.toml` to its
released tag's commit or, in the dev phase, to such a `main` commit, recording the SHA and the
upstream pull request. In the dev phase no version bump, tag or Release is produced. The
dependency policy is the `jeco-dependency-versioning` skill in `joseph-dev`. Declare third-party
dependencies with `>=` lower bounds; exact versions live in `uv.lock`. Regenerate it in the same
change as a dependency edit.

A release is one `release/vX.Y.Z` pull request from `main` carrying the version bump and any
re-pin. After it merges and main CI is green on the merge commit, place the annotated `vX.Y.Z`
tag on that commit and create the release with changes, resolved dependency SHAs and CI run.
Bump patch when the API is unchanged, minor for backward-compatible additions, and major for a
breaking change or large rewrite. Never push a version bump to main directly.

## Public contributions

- Use `codex/<topic>` for the branch. Public PRs require approval from a project lead.
- In `joseph-docs-public` only, add new public-layer Markdown files to `public-layer.allow` in the
  same PR and keep each file at or below 200 lines.
- Scan public changes for vendor names, private paths and URLs, credentials and proprietary
  strategy identifiers. Keep internal roadmap details and evidence out of public files and PR text.
- Record verification commands, results, exact repository SHAs and CI run links in the owning
  issue. Include pinned revision IDs where relevant. Keep raw logs and generated reports out of
  this repository. Follow the public evidence and claims contract in `joseph-docs-public`.
