"""Fixed workload for scripts/bench.py: a local fixture server and in-process CLI scenarios."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LATENCY = 0.02
FILE_BYTES = 4 * 1024 * 1024
BLOB = bytes(range(256)) * (FILE_BYTES // 256)


def _rows(base: str) -> list[dict]:
    return [
        {
            "channel": "ARD",
            "topic": "Bench Serie",
            "title": f"Folge {i} (S0{i // 50 + 1}/E{i % 50 + 1:02d})",
            "timestamp": 1568707200 + i * 86400,
            "duration": 2700,
            "url_video_hd": f"{base}/file/{i}.mp4",
            "id": str(i),
        }
        for i in range(200)
    ]


def _handler(rows: list[dict]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True

        def log_message(self, *args) -> None:
            pass

        def _send(self, status: int, body: bytes, headers: dict, head: bool = False) -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head:
                self.wfile.write(body)

        def do_POST(self) -> None:
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            threading.Event().wait(LATENCY)
            offset, size = payload.get("offset", 0), payload.get("size", 50)
            page = rows[offset : offset + size]
            info = {
                "totalResults": len(rows),
                "resultCount": len(page),
                "searchEngineTime": 1.0,
                "filmlisteTimestamp": "0",
            }
            body = json.dumps({"result": {"results": page, "queryInfo": info}, "err": None})
            self._send(200, body.encode(), {"Content-Type": "application/json"})

        def do_GET(self, head: bool = False) -> None:
            threading.Event().wait(LATENCY)
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                start, _, end = rng[6:].partition("-")
                start, end = int(start), int(end) if end else FILE_BYTES - 1
                headers = {"Content-Range": f"bytes {start}-{end}/{FILE_BYTES}"}
                self._send(206, BLOB[start : end + 1], headers, head)
            else:
                self._send(200, BLOB, {}, head)

        def do_HEAD(self) -> None:
            self.do_GET(head=True)

    return Handler


@contextlib.contextmanager
def _server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    base = f"http://127.0.0.1:{httpd.server_port}"
    httpd.RequestHandlerClass = _handler(_rows(base))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield base
    finally:
        httpd.shutdown()
        httpd.server_close()


@contextlib.contextmanager
def _patched(base: str):
    import mvw.cli as cli
    import mvw.config as config
    from mvw.api import MediathekClient

    saved = cli._load_config, cli._make_client
    cli._load_config = lambda: dict(config.DEFAULTS)
    cli._make_client = lambda cfg: MediathekClient(base_url=f"{base}/api/query", backoff_base=0)
    try:
        yield
    finally:
        cli._load_config, cli._make_client = saved


def _invoke(name: str, args: list[str]) -> None:
    import mvw.cli as cli

    with (
        open(os.devnull, "w") as null,
        contextlib.redirect_stdout(null),
        contextlib.redirect_stderr(null),
    ):
        try:
            code = cli.app(args, standalone_mode=False)
        except SystemExit as exc:
            code = exc.code
        except Exception as exc:
            raise RuntimeError(f"scenario {name} raised {exc!r}") from exc
    if code not in (0, None):
        raise RuntimeError(f"scenario {name} exited with {code}")


def _scenario(name: str, args: list[str], out: Path | None = None):
    import time

    def fn() -> float:
        t = time.perf_counter()
        _invoke(name, [*args, *(["-o", str(out)] if out else [])])
        return (time.perf_counter() - t) * 1000

    return fn


def _fresh_dir_scenario(name: str, args: list[str], check) -> object:
    import time

    def fn() -> float:
        with tempfile.TemporaryDirectory() as tmp:
            t = time.perf_counter()
            _invoke(name, [*args, "-o", tmp])
            elapsed = (time.perf_counter() - t) * 1000
            check(Path(tmp))
            return elapsed

    return fn


def _check_files(path: Path) -> None:
    files = list(path.glob("*.mp4"))
    if len(files) != 8 or any(f.stat().st_size != FILE_BYTES for f in files):
        raise RuntimeError(f"scenario download_files: expected 8 files of 4 MiB, got {files}")


def _peak_rss() -> float:
    if sys.platform == "win32":
        raise RuntimeError("peak_rss_mb is not available on Windows")
    code = (
        "import resource, sys, tempfile\n"
        f"sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
        "import bench_workload as w\n"
        "with w._server() as base, w._patched(base), tempfile.TemporaryDirectory() as d:\n"
        "    w._invoke('peak', ['download', 'bench', '--limit', '8', '-o', d])\n"
        "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    divisor = 1024 * 1024 if sys.platform == "darwin" else 1024
    return float(out.stdout.strip().splitlines()[-1]) / divisor


def run() -> dict[str, dict]:
    from bench import measure

    results: dict[str, dict] = {}
    with _server() as base, _patched(base), tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        plan = ["download", "bench", "--season", "--dry-run", "--dedup", "--limit", "200"]
        limit3 = ["download", "bench", "--dry-run", "--limit", "3"]
        files = ["download", "bench", "--limit", "8"]
        results["download_plan_ms"] = measure(
            "download_plan_ms", "ms", _scenario("download_plan", plan, tmp_path), 15
        )
        results["download_limit3_ms"] = measure(
            "download_limit3_ms", "ms", _scenario("download_limit3", limit3, tmp_path), 15
        )
        results["download_files_ms"] = measure(
            "download_files_ms",
            "ms",
            _fresh_dir_scenario("download_files", files, _check_files),
            5,
        )
        existing = tmp_path / "existing"
        _invoke("recheck_setup", [*files, "-o", str(existing)])
        before = {f: f.stat().st_mtime_ns for f in existing.glob("*.mp4")}
        _check_files(existing)
        results["recheck_existing_ms"] = measure(
            "recheck_existing_ms", "ms", _scenario("recheck_existing", files, existing), 10
        )
        after = {f: f.stat().st_mtime_ns for f in existing.glob("*.mp4")}
        if before != after:
            raise RuntimeError("scenario recheck_existing: files were downloaded again")
    if sys.platform != "win32":
        results["peak_rss_mb"] = measure("peak_rss_mb", "MiB", _peak_rss, 3)
    return results
