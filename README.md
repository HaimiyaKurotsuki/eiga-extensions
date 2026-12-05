# eiga-extensions

Source extensions for [`eiga-cli`](../eiga-cli).

This repository contains site-specific extensions that register commands with the source-neutral `eiga-cli` runtime.

## Included extensions

- `moviesda` (`moviesda` / alias `tamil`) — Moviesda catalogue search and latest releases
- `isaidub` (`isaidub` / alias `english`) — Isaidub dubbed/English catalogues
- `dubbed` (`dubbed`) — combined dubbed search (depends on `moviesda` + `isaidub`)
- `yts` (`yts`) — YTSRS search and magnet/web-stream resolution

## Use with eiga-cli

Point `eiga-cli` at this repo (or install/copy extension directories into your extensions dir):

```bash
# from eiga-cli source checkout (default config points to ../eiga-extensions)
python main.py --list-extensions

# or explicitly
python main.py --extensions-dir /path/to/eiga-extensions --list-extensions
python main.py moviesda -s leo -y 2023
python main.py isaidub --english -s "avatar" -y 2009
python main.py dubbed -s "spider man"
python main.py yts -s "jjk" --play
```

## Layout

Each extension directory contains:

- `eiga-extension.json` — manifest (id/api/module/entrypoint/defaults)
- `eiga_ext_*/__init__.py` — Python module that registers commands

Core runtime/API docs live in `eiga-cli/docs/extensions.md`.
