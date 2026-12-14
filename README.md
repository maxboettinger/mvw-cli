<h1 align="center">
  <picture>
    <source srcset="assets/mvw.svg">
    <img src="https://raw.githubusercontent.com/maxboettinger/mvw-cli/main/assets/mvw.svg" width="360" alt="mvw">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/maxboettinger/mvw-cli/actions/workflows/ci.yml"><img src="https://github.com/maxboettinger/mvw-cli/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="https://pypi.org/project/mvw-cli/"><img src="https://img.shields.io/pypi/v/mvw-cli" alt="PyPI version"></a>
  <a href="https://pypi.org/project/mvw-cli/"><img src="https://img.shields.io/pypi/pyversions/mvw-cli" alt="Supported Python versions"></a>
</p>

`mvw` searches [MediathekViewWeb](https://mediathekviewweb.de/) and downloads
shows from German-language public broadcasters. The `--season` option creates
season folders for Plex and Jellyfin.

## Install

`mvw` requires Python 3.11 or later. HLS downloads also require
[ffmpeg](https://ffmpeg.org/download.html) on `PATH`.

| Method | Command |
| --- | --- |
| [uv](https://docs.astral.sh/uv/) | `uv tool install mvw-cli` |
| pip | `pip install mvw-cli` |
| Run without installing | `uvx mvw-cli search '#Feuer,Flamme'` |

## Search

`#Feuer,Flamme` matches topics containing both words.

```sh
mvw search '#Feuer,Flamme' --limit 5
```

## Download a season

```sh
mvw download --dry-run '#Feuer,Flamme' --season --latest-season --dedup -o ./TV
```

```text
TV/Feuer & Flamme (2026)/Season 11/
├── Feuer & Flamme (2026) - s11e01 - Extreme Hitze bei Wohnungsbrand [1080p].mp4
└── Feuer & Flamme (2026) - s11e02 - Spurensuche in einem Lost Place [1080p].mp4
```

`--dry-run` lists files without downloading them. Remove it to repeat the search
and download the matches. Add `--subtitles` for German subtitles when available.

## Links

[CLI reference](https://github.com/maxboettinger/mvw-cli/blob/main/docs/reference.md) ·
[Contributing](https://github.com/maxboettinger/mvw-cli/blob/main/CONTRIBUTING.md) ·
[Changelog](https://github.com/maxboettinger/mvw-cli/blob/main/CHANGELOG.md) ·
[MIT license](https://github.com/maxboettinger/mvw-cli/blob/main/LICENSE)
