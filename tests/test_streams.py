import io
import json

import pytest
from rich.console import Console
from typer.testing import CliRunner

import mvw.cli as cli
from mvw.models import MediathekResult, QueryInfo, QueryResult

runner = CliRunner()


def _row(title):
    return MediathekResult.from_api(
        {
            "channel": "WDR",
            "topic": "Feuer und Flamme",
            "title": title,
            "timestamp": 1568707200,
            "duration": 2700,
            "url_video": "https://v.mp4",
            "id": title,
        }
    )


class Client:
    def __init__(self, rows):
        self.rows = rows

    def query(self, payload, **kwargs):
        return QueryResult(results=self.rows, query_info=QueryInfo.from_api({"totalResults": 1}))

    def iter_all(self, payload, **kwargs):
        yield from self.rows

    def close(self):
        pass


@pytest.fixture
def streams(monkeypatch):
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(cli, "console", Console(file=out, width=500))
    monkeypatch.setattr(cli, "err_console", Console(file=err, width=500))
    return out, err


def _use(monkeypatch, rows):
    monkeypatch.setattr(cli, "_make_client", lambda cfg, **kwargs: Client(rows))


def test_download_run_keeps_stdout_empty(monkeypatch, streams, tmp_path):
    out, err = streams
    _use(monkeypatch, [_row("Folge 5")])
    monkeypatch.setattr(cli, "remote_size", lambda url, **kwargs: None)
    monkeypatch.setattr(cli, "download_file", lambda url, dest, **kwargs: None)
    result = runner.invoke(cli.app, ["download", "x", "-o", str(tmp_path)])
    assert result.exit_code == 0
    assert out.getvalue() == ""
    assert "downloaded" in err.getvalue()
    assert "Done: 1 downloaded, 0 skipped, 0 redownloaded, 0 failed" in err.getvalue()


def test_dry_run_plan_is_on_stdout(monkeypatch, streams, tmp_path):
    out, _err = streams
    _use(monkeypatch, [_row("Folge 5")])
    result = runner.invoke(cli.app, ["download", "x", "--dry-run", "-o", str(tmp_path)])
    assert result.exit_code == 0
    assert "Folge 5" in out.getvalue()
    assert "1 file(s) planned" in out.getvalue()


def test_no_matching_entries_is_on_stderr(monkeypatch, streams, tmp_path):
    out, err = streams
    _use(monkeypatch, [])
    result = runner.invoke(cli.app, ["download", "x", "-o", str(tmp_path)])
    assert result.exit_code == 0
    assert out.getvalue() == ""
    assert "No matching entries to download." in err.getvalue()


def test_search_stdout_is_only_the_json(monkeypatch, streams):
    out, _err = streams
    _use(monkeypatch, [_row("Folge 5")])
    result = runner.invoke(cli.app, ["search", "x", "--json"])
    assert result.exit_code == 0
    assert json.loads(out.getvalue())[0]["title"] == "Folge 5"
