# joseph-exec contributor instructions

This repository owns the execution seam host, the sink checks and the algorithm protocol. Discover
algorithms by entry point. Keep algorithm implementations in separate plugins. Orders, positions
and accounting belong to the order owner.

## Local checks

The root and `plugins/immediate` are separate distributions in one uv workspace. Run from the
repository root with Python 3.11 or newer. The development checks match CI.

```sh
python3 tools/check_public_boundary.py
uv lock --check
uv sync --locked --all-packages --extra dev
.venv/bin/pre-commit run --all-files
.venv/bin/ruff check src tests plugins tools
.venv/bin/ruff format --check src tests plugins tools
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

## Dependencies

Downstream repositories declare Joseph dependencies by release tag string
`pkg @ git+<url>@vX.Y.Z`, the same string per upstream within a train's verified combination,
with the resolved full commit SHA in the consumer's `uv.lock`; `@main` only after confirming
against the upstream's remote that it has no tags; before the owner confirms the formal review
the weekly train runs and every release is a patch, and a patch carrying a breaking change is
marked BREAKING in its release pull request and Release notes; a repository not yet released
under this rule may keep its existing declaration until its next release or re-pin. Declare
third-party dependencies with `>=` lower bounds; exact versions live in `uv.lock`. Regenerate
the lock with a dependency edit.

## Public contributions

Pull requests are reviewed before merge. Add each new file to `public-files.allow` in the same pull request.
In the public documentation repository, add new public-layer Markdown
files to `public-layer.allow` in the same pull request and keep them at or below 200 lines. Follow
its public evidence and claims contract.
