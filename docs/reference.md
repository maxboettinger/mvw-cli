# mvw CLI reference

[Search](#search) · [Downloads](#downloads) · [Filenames](#filenames) ·
[Configuration](#configuration) · [Automation](#automation) · [Exit codes](#exit-codes)

## Search

`mvw search`, `mvw info` and `mvw download` accept the same query syntax.
Quote the query so your shell passes characters like `!`, `#` and `>` to mvw.

```sh
mvw search '!ARD #Tatort >80'
mvw info '!ARD #Tatort >80'
```

The first command lists Tatort broadcasts on ARD over 80 minutes long.
The second shows the first match, including its description, video URLs
and subtitle URL.

| Query | Match |
| --- | --- |
| `Berlin` | Topic or title |
| `!ARD !ZDF` | Either channel |
| `#Feuer,Flamme` | Both words in the topic |
| `+Schokolade` | Title |
| `*Berlin` | Description |
| `>20 <60` | Duration in minutes |

Different fields must all match. Repeating a field allows alternatives.
A topic can span several words, as in `#Die Sendung mit der Maus`.

Both search and download accept `--channel`, `--topic`, `--title`,
`--min-duration` and `--max-duration`. Duration flags override the corresponding
query limits. Search also accepts `--description`.

Search returns 15 results by default, newest first. Use `--limit` and `--offset`
to page through matches. Sort by `timestamp`, `duration` or `channel` with
`--sort` and choose `--order asc` or `--order desc`. Add `--future` to include
upcoming broadcasts.

## Downloads

Preview a single match or narrow a season to the versions you want.

```sh
mvw download '#Tatort >80' --limit 1 --dry-run
mvw download '#Feuer,Flamme' --season --latest-season --dedup \
  --exclude Audiodeskription --exclude Gebärdensprache --dry-run
```

Remove `--dry-run` to fetch the videos. The command runs a fresh search each time.

### Which episodes qualify?

1. `--limit` caps the number of search results **before filtering**. The default
   is 200. Increase it if older episodes are missing.
2. Each `--exclude` drops matches for a case-insensitive regular expression in
   the title, topic or description.
3. `--dedup` groups entries by topic and title, ignoring punctuation and common
   accessibility labels. It prefers more available video quality levels, then
   longer duration.
4. `--latest-season` keeps the highest season number in the remaining titles.
   If no title has a season number, **all remaining entries qualify**.

### Video and subtitles

| Option | Effect |
| --- | --- |
| `-o DIR`, `--output DIR` | Save files in this directory. The default is the current directory. |
| `--season` | Create series and season folders. Without it, mvw uses only the filename. |
| `--season-number 7` | Assign season 7 to every selected episode. This does not filter results. |
| `--resolution medium` | Prefer medium, then low, then high. `best` and `high` try the highest first. `low` tries the lowest first. |
| `--subtitles` | Save available German subtitles beside the video, for example `Episode.de.ttml`. This also fetches missing subtitles for existing videos. |
| `--jobs 2` | Check and download two entries at once. The default is 4 and the range is 1 to 16. |
| `--force` | Download again even if the existing video passes the size check. |

### Interrupted and repeated downloads

Rerun the same command after an interruption. For direct HTTP downloads,
mvw resumes the `.part` file if the server supports byte ranges. HLS playlists
require [ffmpeg](https://ffmpeg.org/download.html) and restart at the beginning.

For an existing video, mvw checks the remote size for the selected quality.
It skips a matching file and replaces one with a different size. For HLS or
an unknown remote size, it accepts any nonempty file. Use `--force` if that
file is incomplete.

If two output paths differ only in case or match exactly, mvw warns and skips
the second. Give each episode a distinct name in your template.

## Filenames

The default template uses the broadcast year and the episode title.

```text
{series} ({year})/Season {s:02d}/{series} ({year}) - s{s:02d}e{e:02d} - {ep_title} [{res}].{ext}
```

For a daily show, use the broadcast date and title instead.

```sh
mvw download '#Tagesschau' --limit 5 --dry-run \
  --template '{date} - {ep_title}.{ext}'
```

| Token | Value |
| --- | --- |
| `{series}`, `{channel}` | Topic and broadcaster |
| `{year}`, `{date}` | UTC broadcast year and date (`YYYY-MM-DD`), or `unknown` |
| `{s}`, `{e}` | Season and episode numbers. Use `:02d` for at least two digits. |
| `{ep_title}` | Episode title with numbering removed when recognizable |
| `{res}` | High, medium and low map to `1080p`, `720p` and `480p`. Actual pixel heights can differ. |
| `{ext}` | Video extension, currently `mp4` |

mvw reads season and episode numbers from titles such as `S07/E05` and
`Staffel 7 Folge 5`. It also recognizes episode numbers like `Folge 5`
and a trailing `(5)`. When the season is missing, mvw uses the broadcast
year or `Season 00` if the date is also missing. It assigns missing episode
numbers in broadcast order and skips numbers already in use.

## Configuration

```sh
mvw config path
mvw config show
mvw config set resolution medium
```

`path` prints the location of `config.toml`. `show` prints the effective
settings. Command flags override saved settings, which override the defaults.

| Key | Default |
| --- | --- |
| `download_dir` | Current directory |
| `template` | [Default filename template](#filenames) |
| `resolution` | `best` |
| `user_agent` | `mvw/` followed by the version |
| `page_size` | 500 results per API request for downloads, minimum 1 |
| `request_timeout` | 30 seconds for API requests, must be positive |

## Automation

```sh
mvw search '#Tatort >80' --json > episodes.json
```

`--json` writes an array to stdout. No matches produce `[]`.
Search results, `info`, configuration, `--version` and download previews also
use stdout. Progress, warnings, errors and the download summary go to stderr.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success, including an empty result |
| 2 | Invalid input or configuration, or a failed API request |
| 4 | An HLS download needed ffmpeg and mvw could not find it. This takes precedence over 5. |
| 5 | At least one video download failed |

A failed subtitle download produces a warning and leaves the exit code unchanged.
