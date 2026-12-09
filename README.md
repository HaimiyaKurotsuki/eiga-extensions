# eiga-extensions

Source extensions for [`eiga-cli`](../eiga-cli).

This repository contains site-specific extensions that register commands with the source-neutral `eiga-cli` runtime.

## Included extensions

- `moviesda` (`moviesda` / alias `tamil`) — Moviesda catalogue search and latest releases
- `isaidub` (`isaidub` / alias `english`) — Isaidub dubbed/English catalogues
- `dubbed` (`dubbed`) — combined dubbed search (depends on `moviesda` + `isaidub`)
- `yts` (`yts`) — YTSRS search and magnet/web-stream resolution
- `anime` (`anime` / alias `ani`) — YouTube-channel anime (Muse India, Ani-One India, It's Anime) via `yt-dlp`; a playlist is a series, a video is an episode

## Use with eiga-cli

Playback (`--play`) needs the optional player runtime in `eiga-cli`; install the
core with the `player` extra (`pip install "eiga-cli[player]"` or
`uv sync --extra player` in a checkout). Search, resolve, and download work
without it.

Install a pinned release for reproducible provider discovery:

```bash
eiga-cli extensions install https://github.com/HaimiyaKurotsuki/eiga-extensions.git --ref v0.3.0
eiga-cli extensions list
```

Or point `eiga-cli` at this repo (or install/copy extension directories into your extensions dir):

```bash
# from eiga-cli source checkout (default config points to ../eiga-extensions)
python main.py --list-extensions

# or explicitly
python main.py --extensions-dir /path/to/eiga-extensions --list-extensions
python main.py moviesda -s leo -y 2023
python main.py isaidub --english -s "avatar" -y 2009
python main.py dubbed -s "spider man"
python main.py yts -s "jjk" --play
python main.py anime -s "blue lock"        # needs yt-dlp on PATH
```

## Global search providers

Version 0.3.0 keeps the v0.2.0 provider surface and adds non-interactive search providers for `eiga-cli`'s global
search (`eiga -s "<query>"` with no command). It requires `eiga-cli` 0.10.0 or
newer (API 1.1):

- `yts` — query/year provider with a custom release/stream resolve hook (`year_mode="text"`)
- `moviesda` — catalogue provider (`year_mode="catalogue"`); numeric/Tamil-first
  titles still need `-y`
- `isaidub` — catalogue provider, dubbed by default (`defaults={"mode": "dubbed"}`);
  set `extensions.isaidub.mode` to `english` to use the English catalogue
- `dubbed` — `aggregate=True`, so core skips it during global fan-out to avoid
  duplicate results; the standalone `dubbed` command is unchanged
- `anime` — YouTube-channel provider (`year_mode="text"`); a playlist is a
  series, a video is an episode. Search reads each channel's `/playlists` tab
  and ranks titles locally, because YouTube's in-channel search omits existing
  playlists and changes with wording. A bare language (`-s tamil`, `-s hindi`)
  lists that dub across channels; `english` also matches `EN Sub` titles.
  Requires `yt-dlp` (`pip install yt-dlp`, or set `extensions.anime.yt_dlp`).
  Channel list, `playlist_scan`, timeouts, and `cookies_from_browser` are
  overridable under `extensions.anime` in core config; defaults live in the
  manifest. Private/deleted slots and scheduled premieres are skipped, so only
  playable episodes are listed. When the CLI runs from the standalone
  (PyInstaller) build it strips the bundle's
  `LD_LIBRARY_PATH`/`PYTHONHOME` before spawning `yt-dlp`, so an external
  interpreter is not poisoned by the frozen OpenSSL.

Global search quality (core 0.10.0): catalogue matching is smart by default,
catalogue crawling is concurrent, and transient HTTP 429/5xx are retried.
Set `search.matching="strict"` in core config for legacy substring matching.

Providers return `SearchResult` objects and never prompt. Existing commands keep
working exactly as before. See `eiga-cli/docs/extension-api.md` for the contract.

## Layout

Each extension directory contains:

- `eiga-extension.json` — manifest (id/api/module/entrypoint/defaults)
- `eiga_ext_*/__init__.py` — Python module that registers commands

Core runtime/API docs live in `eiga-cli/docs/extensions.md`.
