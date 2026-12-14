Read `~/github/max-core/AGENTS.md` first (skip if missing).

mvw is a Python CLI that searches MediathekViewWeb and downloads results into Plex-style season folders. It ships as mvw-cli on PyPI with the command mvw, on Python 3.11+ with uv, typer, rich and httpx.

## Layout (src/mvw)

- query.py: query grammar to API payload
- api.py: MediathekClient, retries, paging
- models.py: result and query dataclasses, resolution fallback
- filters.py: exclude, dedup, latest season
- episodes.py: season and episode inference
- naming.py: filename templates, subtitle paths
- download.py: HTTP and HLS downloads, size checks
- config.py: config.toml load, set, validation
- display.py: Rich tables, panels, trees
- cli.py: Typer commands, exit codes, download pool

## Commands

- Gate: uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest -q
- Coverage (CI only): uv run pytest -q --cov=mvw --cov-fail-under=90
- Benchmark: uv run python scripts/bench.py (compares with bench/baseline.json)
- Release: scripts/release.sh [patch|minor|major] (bumps pyproject.toml, writes __version__, tags, pushes)

## Rules

- Results on stdout, progress and status on stderr.
- Keep the cli seam names: console, err_console, _make_client, download_file, download_hls, remote_size.
- Record user-visible changes in CHANGELOG.md under Unreleased.
