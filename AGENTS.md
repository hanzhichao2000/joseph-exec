# Contributor instructions

## Local checks

Use Python 3.11 or newer and run from the repository root:

```sh
joseph-dev check-keywords keywords/public-boundary.txt .
uv lock --check
uv sync --locked --all-packages --extra dev
.venv/bin/pre-commit run --all-files
.venv/bin/ruff check src tests plugins
.venv/bin/ruff format --check src tests plugins
.venv/bin/mypy
.venv/bin/pytest -q tests plugins/immediate/tests
```

## Dependencies and releases

Pin Joseph dependencies to an immutable commit. Regenerate the lock after dependency changes.
Use versioned release branches and verify the resulting packages before publishing.

## Public contributions

Use `codex/<topic>` branches. Keep credentials and non-public material out of contributions.
