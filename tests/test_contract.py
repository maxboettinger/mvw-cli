import json

import pytest
from rich.console import Console
from typer.testing import CliRunner

import mvw.cli as cli
from mvw import config as configmod
from mvw.api import MediathekError
from mvw.download import DownloadError
from mvw.models import MediathekResult, QueryInfo, QueryResult

runner = CliRunner()


def _row(title, **over):
    base = dict(
        channel="WDR",
        topic="Feuer und Flamme",
        title=title,
        timestamp=1568707200,
        duration=2700,
        size=1,
        url_video="https://v.mp4",
        url_video_hd="https://hd.mp4",
        id=title,
    )
    base.update(over)
    return MediathekResult.from_api(base)


class Client:
    def __init__(self, rows=(), info=None, error=None):
        self.rows = list(rows)
        self.info = info or {"totalResults": len(self.rows), "searchEngineTime": 1.0}
        self.error = error
        self.payloads = []

    def query(self, payload, **kwargs):
        self.payloads.append(payload)
        if self.error:
            raise self.error
        return QueryResult(results=self.rows, query_info=QueryInfo.from_api(self.info))

    def iter_all(self, payload, **kwargs):
        yield from self.rows

    def close(self):
        pass


@pytest.fixture(autouse=True)
def _consoles(monkeypatch):
    monkeypatch.setattr(cli, "console", Console(width=500))
    monkeypatch.setattr(cli, "err_console", Console(stderr=True, width=500))


@pytest.fixture
def use_client(monkeypatch):
    def _use(client):
        monkeypatch.setattr(cli, "_make_client", lambda cfg, **kwargs: client)
        return client

    return _use


@pytest.fixture
def cfg_dir(monkeypatch, tmp_path):
    path = tmp_path / "config.toml"
    monkeypatch.setattr(configmod, "config_path", lambda: path)
    return path


def test_search_json_fields(use_client):
    use_client(Client([_row("Folge 5")]))
    result = runner.invoke(cli.app, ["search", "x", "--json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert len(data) == 1
    assert sorted(data[0]) == sorted(
        [
            "channel",
            "topic",
            "title",
            "description",
            "timestamp",
            "duration",
            "size",
            "url_website",
            "url_subtitle",
            "url_video",
            "url_video_low",
            "url_video_hd",
            "filmliste_timestamp",
            "id",
        ]
    )
    assert data[0]["title"] == "Folge 5"


def test_search_empty(use_client):
    use_client(Client([]))
    result = runner.invoke(cli.app, ["search", "x"])
    assert result.exit_code == 0
    assert result.stdout == "No results.\n"


def test_search_footer(use_client):
    use_client(
        Client(
            [_row("Folge 5"), _row("Folge 6")],
            info={"totalResults": 99, "searchEngineTime": 1.23},
        )
    )
    result = runner.invoke(cli.app, ["search", "x", "--offset", "10"])
    assert result.exit_code == 0
    assert result.stdout.count("Folge 5") == 1
    assert result.stdout.count("Folge 6") == 1
    assert "showing 11–12 of 99 · 1.2 ms" in result.stdout


def test_search_passes_paging_and_sort(use_client):
    client = use_client(Client([_row("Folge 5")]))
    result = runner.invoke(
        cli.app,
        ["search", "x", "--limit", "7", "--offset", "3", "--sort", "duration", "--order", "asc"],
    )
    assert result.exit_code == 0
    payload = client.payloads[0]
    assert payload["size"] == 7
    assert payload["offset"] == 3
    assert payload["sortBy"] == "duration"
    assert payload["sortOrder"] == "asc"


def test_info_panel(use_client):
    use_client(Client([_row("Folge 5")]))
    result = runner.invoke(cli.app, ["info", "x"])
    assert result.exit_code == 0
    assert "Folge 5" in result.stdout
    assert "WDR" in result.stdout
    assert "Feuer und Flamme" in result.stdout


def test_info_no_results(use_client):
    use_client(Client([]))
    result = runner.invoke(cli.app, ["info", "x"])
    assert result.exit_code == 0
    assert result.stdout == "No results.\n"


def test_info_api_error(use_client):
    use_client(Client(error=MediathekError("boom")))
    result = runner.invoke(cli.app, ["info", "x"])
    assert result.exit_code == 2
    assert "boom" in result.output


def test_config_show(cfg_dir):
    result = runner.invoke(cli.app, ["config", "show"])
    assert result.exit_code == 0
    for key in configmod.DEFAULTS:
        assert key in result.stdout
    assert f"page_size = {configmod.DEFAULTS['page_size']}" in result.stdout


def test_config_path(cfg_dir):
    result = runner.invoke(cli.app, ["config", "path"])
    assert result.exit_code == 0
    assert result.stdout.strip().endswith("config.toml")


def test_config_set_roundtrip(cfg_dir):
    result = runner.invoke(cli.app, ["config", "set", "page_size", "25"])
    assert result.exit_code == 0
    assert "Set page_size = 25" in result.stdout
    assert cfg_dir.read_text() == "page_size = 25\n"
    shown = runner.invoke(cli.app, ["config", "show"])
    assert "page_size = 25" in shown.stdout


def test_download_pipeline_flags(use_client, tmp_path):
    use_client(
        Client(
            [
                _row("Folge (S01/E01)"),
                _row("Folge (S02/E01)"),
                _row("Folge (S02/E01) (Audiodeskription)"),
                _row("Trailer (S02/E02)"),
            ]
        )
    )
    result = runner.invoke(
        cli.app,
        [
            "download",
            "x",
            "--season",
            "--dry-run",
            "--dedup",
            "--latest-season",
            "--exclude",
            "trailer",
            "-o",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 0
    assert "1 file(s) planned" in result.stdout
    assert "s02e01" in result.stdout
    assert "s01e01" not in result.stdout
    assert "s02e02" not in result.stdout


def test_download_season_number(use_client, tmp_path):
    use_client(Client([_row("Folge 5")]))
    result = runner.invoke(
        cli.app,
        ["download", "x", "--season", "--season-number", "9", "--dry-run", "-o", str(tmp_path)],
    )
    assert result.exit_code == 0
    assert "Season 09" in result.stdout


def test_download_skips_entry_without_video_url(use_client, tmp_path):
    use_client(
        Client([_row("Folge 4", url_video="", url_video_hd=""), _row("Folge 5")]),
    )
    result = runner.invoke(cli.app, ["download", "x", "--dry-run", "-o", str(tmp_path)])
    assert result.exit_code == 0
    assert "no video URL available for this entry" in result.output
    assert "1 file(s) planned" in result.stdout


def test_download_failure_exits_5(monkeypatch, use_client, tmp_path):
    use_client(Client([_row("Folge 5")]))

    def _fail(url, dest, **kwargs):
        raise DownloadError("boom")

    monkeypatch.setattr(cli, "download_file", _fail)
    monkeypatch.setattr(cli, "remote_size", lambda url, **kwargs: None)
    result = runner.invoke(cli.app, ["download", "x", "-o", str(tmp_path)])
    assert result.exit_code == 5
    assert "failed: boom" in result.output
    assert "Done: 0 downloaded, 0 skipped, 0 redownloaded, 1 failed" in result.output


def test_download_no_rows(use_client, tmp_path):
    use_client(Client([]))
    result = runner.invoke(cli.app, ["download", "x", "-o", str(tmp_path)])
    assert result.exit_code == 0
    assert "No matching entries to download." in result.output


def test_size_human():
    assert _row("a", size=0).size_human == "0 B"
    assert _row("a", size=1536).size_human == "1.5 KB"
    assert _row("a", size=5 * 1024**3).size_human == "5.0 GB"
