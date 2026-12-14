from __future__ import annotations

import json as jsonlib
import os
from enum import StrEnum
from pathlib import Path
from typing import Literal, NoReturn

import typer
from rich.console import Console, Group
from rich.live import Live
from rich.progress import (
    BarColumn,
    DownloadColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

from mvw import __version__, display, episodes, filters, naming, query
from mvw import config as configmod
from mvw.api import MediathekClient, MediathekError
from mvw.download import (
    DownloadError,
    FFmpegMissingError,
    download_hls,
    is_hls,
    remote_size,
    verify_size,
)
from mvw.download import (
    download as download_file,
)
from mvw.models import QueryResult

app = typer.Typer(
    help="Search and download from MediathekViewWeb.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)
console = Console()
err_console = Console(stderr=True)

Outcome = Literal["downloaded", "skipped", "redownloaded", "failed", "ffmpeg_missing"]


class SortField(StrEnum):
    timestamp = "timestamp"
    duration = "duration"
    channel = "channel"


class SortOrder(StrEnum):
    asc = "asc"
    desc = "desc"


class Resolution(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    best = "best"


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"mvw {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Search and download from MediathekViewWeb."""


def _fail(message: str) -> NoReturn:
    err_console.print(display.error_panel(message))
    raise typer.Exit(2)


def _load_config() -> dict:
    try:
        return configmod.load()
    except configmod.ConfigError as exc:
        _fail(str(exc))


def _make_client(cfg: dict) -> MediathekClient:
    return MediathekClient(user_agent=cfg["user_agent"], timeout=cfg["request_timeout"])


def _query(payload: dict) -> QueryResult:
    client = _make_client(_load_config())
    try:
        return client.query(payload)
    except MediathekError as exc:
        _fail(str(exc))


@app.command()
def search(
    query_str: str = typer.Argument("", help="MVW query string, e.g. '!ARD #Tatort >80'"),
    channel: str | None = typer.Option(None, "--channel"),
    topic: str | None = typer.Option(None, "--topic"),
    title: str | None = typer.Option(None, "--title"),
    description: str | None = typer.Option(None, "--description"),
    min_duration: int | None = typer.Option(None, "--min-duration", help="minutes"),
    max_duration: int | None = typer.Option(None, "--max-duration", help="minutes"),
    sort: SortField = typer.Option(SortField.timestamp, "--sort"),
    order: SortOrder = typer.Option(SortOrder.desc, "--order"),
    future: bool = typer.Option(False, "--future"),
    limit: int = typer.Option(15, "--limit", min=1),
    offset: int = typer.Option(0, "--offset"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    payload = query.build_payload(
        query_str or None,
        channel=channel,
        topic=topic,
        title=title,
        description=description,
        min_duration=min_duration,
        max_duration=max_duration,
        sort_by=sort.value,
        sort_order=order.value,
        future=future,
        offset=offset,
        size=limit,
    )
    result = _query(payload)

    if json_out:
        console.print_json(jsonlib.dumps([r.__dict__ for r in result.results]))
        return

    if not result.results:
        console.print("No results.")
        return

    console.print(display.results_table(result.results, start_index=offset + 1))
    total = result.query_info.total_results
    a = offset + 1
    b = offset + len(result.results)
    console.print(
        f"[dim]showing {a}–{b} of {total} · {result.query_info.search_engine_time:.1f} ms[/]"
    )


@app.command()
def download(
    query_str: str = typer.Argument("", help="MVW query string"),
    channel: str | None = typer.Option(None, "--channel"),
    topic: str | None = typer.Option(None, "--topic"),
    title: str | None = typer.Option(None, "--title"),
    min_duration: int | None = typer.Option(None, "--min-duration", help="minutes"),
    max_duration: int | None = typer.Option(None, "--max-duration", help="minutes"),
    season: bool = typer.Option(False, "--season", help="group into Plex season folders"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    resolution: Resolution | None = typer.Option(None, "--resolution"),
    output: Path | None = typer.Option(None, "--output", "-o"),
    template: str | None = typer.Option(None, "--template"),
    exclude: list[str] = typer.Option([], "--exclude", help="regex (repeatable)"),
    dedup: bool = typer.Option(False, "--dedup"),
    latest_season: bool = typer.Option(False, "--latest-season"),
    season_number: int | None = typer.Option(None, "--season-number"),
    subtitles: bool = typer.Option(False, "--subtitles"),
    force: bool = typer.Option(False, "--force", help="redownload even if a valid file exists"),
    limit: int = typer.Option(200, "--limit", min=1, help="max entries to resolve"),
    jobs: int = typer.Option(4, "--jobs", min=1, max=16, help="parallel downloads"),
) -> None:
    cfg = _load_config()
    pref = resolution.value if resolution else str(cfg["resolution"])
    tmpl = template or cfg["template"]
    out_dir = output or Path(cfg["download_dir"])

    # The flag is enum-validated by typer; the config value is free text.
    if pref not in Resolution.__members__:
        valid = ", ".join(Resolution.__members__)
        _fail(f"invalid resolution {pref!r} (from config); valid: {valid}")

    # Validate user-supplied patterns before any network round trip.
    try:
        patterns = filters.compile_patterns(exclude)
    except ValueError as exc:
        _fail(str(exc))

    payload = query.build_payload(
        query_str or None,
        channel=channel,
        topic=topic,
        title=title,
        min_duration=min_duration,
        max_duration=max_duration,
    )
    client = _make_client(cfg)

    try:
        with err_console.status("Searching…", spinner="dots"):
            rows = list(client.iter_all(payload, page_size=cfg["page_size"], cap=limit))
    except MediathekError as exc:
        _fail(str(exc))

    rows = filters.exclude(rows, patterns)
    if dedup:
        rows = filters.dedup(rows)
    if latest_season:
        rows = filters.latest_season(rows)

    if not rows:
        _print_line("No matching entries to download.")
        return

    eps = episodes.assign(rows, season_override=season_number)
    if season:
        ordered = [e for _s, lst in episodes.group_by_season(eps).items() for e in lst]
    else:
        ordered = eps

    # Build plan: (dest_path, url, tier, subtitle_url)
    plan: list[tuple[Path, str, str, str]] = []
    claimed: set[str] = set()
    for ep in ordered:
        url, tier = ep.result.resolve_video(pref)
        if not url or not tier:
            err_console.print(
                display.error_panel(f"{ep.result.title}: no video URL available for this entry")
            )
            continue
        ext = "mp4"
        try:
            rendered = naming.render(ep, template=tmpl, tier=tier, ext=ext)
        except naming.TemplateError as exc:
            _fail(str(exc))
        dest = out_dir / rendered if season else out_dir / rendered.name
        if not _claim(claimed, dest):
            _print_line(f"[yellow]⚠[/] duplicate target {dest.name} — skipping (consider --dedup)")
            continue
        sub_url = ep.result.url_subtitle if subtitles else ""
        if sub_url:
            try:
                sidecar = naming.subtitle_dest(dest, sub_url)
            except ValueError:
                _print_line(f"[yellow]⚠[/] {dest.name} (subtitle) — invalid URL, skipping")
                sub_url = ""
            else:
                if not _claim(claimed, sidecar):
                    _print_line(f"[yellow]⚠[/] duplicate target {sidecar.name} — skipping subtitle")
                    sub_url = ""
        plan.append((dest, url, tier, sub_url))

    if dry_run:
        console.print(display.dry_run_tree([(d, u, t) for d, u, t, _ in plan]))
        console.print(f"[dim]{len(plan)} file(s) planned[/]")
        return

    _run_downloads(plan, subtitles=subtitles, force=force, jobs=jobs)


def _claim(claimed: set[str], path: Path) -> bool:
    """Claim a path and its ``.part`` twin; False when either is already taken.

    The key is the resolved parent plus the file name, case-folded, so no two
    workers write one file on any file system.
    """
    try:
        parent = os.path.realpath(path.parent)
    except OSError:
        parent = str(path.parent)
    keys = {os.path.join(parent, name).casefold() for name in (path.name, path.name + ".part")}
    if keys & claimed:
        return False
    claimed.update(keys)
    return True


def _make_progress() -> tuple[Progress, Progress, Group]:
    """Build the download progress display.

    Two separate ``Progress`` instances are used because a single ``Progress``
    applies one column set to every task, yet the two task kinds carry different
    units: the overall bar counts *files*, while per-file bars count *bytes*.
    Rendering a file count through byte/speed columns produced the nonsensical
    "10/10 bytes" / "0 bytes/s" overall display. They are stacked in a ``Group``
    so both still render under a single ``Live``.
    """
    overall = Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),  # "12/78", a count — no bogus byte unit
        TimeRemainingColumn(),
    )
    per_file = Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        DownloadColumn(),  # bytes — correct here
        TransferSpeedColumn(),
    )
    return overall, per_file, Group(overall, per_file)


def _print_line(text: str) -> None:
    """Print a one-line status to stderr without wrapping (keeps Live output stable)."""
    err_console.print(text, no_wrap=True, overflow="ignore", crop=False)


def _fetch_video(
    dest: Path, url: str, client, file_progress: Progress, check_stop, *, force: bool
) -> Outcome:
    """Skip a valid existing file, else transfer it; errors propagate."""
    hls = is_hls(url)
    probe: int | None = None
    outcome: Outcome = "downloaded"
    if not force and dest.exists():
        # Probe the real size of the tier we'd fetch; HLS has no single
        # size, so fall back to "exists and non-empty".
        probe = None if hls else remote_size(url, client=client)
        check_stop()
        expected = 0 if (hls or probe is None) else probe
        if verify_size(dest, expected):
            _print_line(f"[green]✓[/] {dest.name} — already exists, skipped")
            return "skipped"
        _print_line(f"[yellow]⚠[/] {dest.name} — corrupted (size mismatch), redownloading")
        dest.unlink(missing_ok=True)
        outcome = "redownloaded"

    task = file_progress.add_task(dest.name, total=None)

    def cb(done: int, total: int | None) -> None:
        check_stop()
        file_progress.update(task, completed=done, total=total)

    try:
        if hls:
            file_progress.update(task, description=f"{dest.name} (ffmpeg)")
            download_hls(url, dest, on_progress=cb)
        else:
            download_file(url, dest, on_progress=cb, expected_size=probe, client=client)
    finally:
        file_progress.update(task, visible=False)
    check_stop()
    _print_line(f"[cyan]↓[/] {dest.name} — downloaded")
    return outcome


def _download_one(
    entry, client, file_progress: Progress, stop, *, subtitles: bool, force: bool
) -> Outcome | None:
    """Handle one plan entry in a worker thread; None when the run was stopped."""
    import httpx

    dest, url, _tier, sub_url = entry
    errors = (DownloadError, OSError, httpx.HTTPError, httpx.InvalidURL)

    def check_stop(done: int = 0, total: int | None = None) -> None:
        if stop.is_set():
            raise DownloadError("cancelled")

    try:
        check_stop()
        outcome = _fetch_video(dest, url, client, file_progress, check_stop, force=force)
        if subtitles and sub_url:
            sidecar = naming.subtitle_dest(dest, sub_url)
            if outcome != "skipped" or not sidecar.exists():
                try:
                    check_stop()
                    download_file(sub_url, sidecar, on_progress=check_stop, client=client)
                except errors as exc:
                    if not stop.is_set():
                        _print_line(f"[yellow]⚠[/] {dest.name} (subtitle) — failed: {exc}")
        check_stop()
        return outcome
    except FFmpegMissingError as exc:
        err_console.print(
            display.error_panel(
                f"{dest.name}: {exc}\nInstall ffmpeg: https://ffmpeg.org/download.html"
            )
        )
        return "ffmpeg_missing"
    except errors as exc:
        if stop.is_set():
            return None
        _print_line(f"[red]✗[/] {dest.name} — failed: {exc}")
        return "failed"
    except BaseException:
        stop.set()
        raise


def _run_downloads(plan, *, subtitles: bool, force: bool = False, jobs: int = 4) -> None:
    import concurrent.futures
    import threading

    import httpx

    stop = threading.Event()
    overall_progress, file_progress, group = _make_progress()
    counts = dict.fromkeys(("downloaded", "skipped", "redownloaded", "failed", "ffmpeg_missing"), 0)
    with (
        httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0), follow_redirects=True) as client,
        Live(group, console=err_console),
    ):
        overall = overall_progress.add_task("Overall", total=len(plan))
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=jobs)
        try:
            pending = {
                pool.submit(
                    _download_one,
                    entry,
                    client,
                    file_progress,
                    stop,
                    subtitles=subtitles,
                    force=force,
                )
                for entry in plan
            }
            while pending:
                # A short timeout keeps the main thread responsive to Ctrl-C on Windows.
                done, pending = concurrent.futures.wait(
                    pending, timeout=0.2, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for future in done:
                    outcome = future.result()
                    if outcome is not None:
                        counts[outcome] += 1
                    overall_progress.advance(overall)
        except BaseException:
            stop.set()
            pool.shutdown(wait=True, cancel_futures=True)
            raise
        pool.shutdown()
    _print_line(
        f"[bold]Done:[/] {counts['downloaded']} downloaded, "
        f"{counts['skipped']} skipped, {counts['redownloaded']} redownloaded, "
        f"{counts['failed']} failed"
    )
    if counts["ffmpeg_missing"]:
        raise typer.Exit(4)
    elif counts["failed"]:
        raise typer.Exit(5)


@app.command()
def info(target: str = typer.Argument(..., help="query string; shows the first match")) -> None:
    result = _query(query.build_payload(target, size=1))
    if not result.results:
        console.print("No results.")
        raise typer.Exit(0)
    console.print(display.detail_panel(result.results[0]))


config_app = typer.Typer(help="Manage configuration.")
app.add_typer(config_app, name="config")


@config_app.command("show")
def config_show() -> None:
    for k, v in _load_config().items():
        console.print(f"[cyan]{k}[/] = {v}")


@config_app.command("set")
def config_set(key: str, value: str) -> None:
    try:
        configmod.set_value(key, value)
    except configmod.ConfigError as exc:
        _fail(str(exc))
    console.print(f"Set [cyan]{key}[/] = {value}")


@config_app.command("path")
def config_path_cmd() -> None:
    console.print(str(configmod.config_path()))


if __name__ == "__main__":
    app()
