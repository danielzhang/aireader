# AI Reader

[![CI](https://github.com/danielzhang/aireader/actions/workflows/ci.yml/badge.svg)](https://github.com/danielzhang/aireader/actions/workflows/ci.yml)

A browser extension plus a local runtime: every morning it collects AI news, filters it with **your own rules**, and waits for you in a popup — open it and read.

- **No tab-hopping** — one fetch, one list
- **Noise stays out** — scored and filtered by your rules, not by an editor
- **Instant** — results are generated ahead of time; the popup just reads them
- **Rules are yours** — categories, quotas, trust tiers live in YAML
- **Local only** — one loopback process; nothing leaves your machine

## How it works

```
08:00 daily ──▶ fetch candidates (Doubao search / Ark bot / RSS)
             ──▶ prefilter (drop obvious noise)
             ──▶ score (Codex CLI, OpenAI-compatible API, or rule fallback)
             ──▶ three-axis scoring + quotas ──▶ feed.json (7-day archive)
Open popup  ──▶ reads feed.json (instant)
```

Three axes: **freshness 55** + **growth 25** + **heat 20**, multiplied by source trust.

## Quick start

Requirements: macOS, Python 3.9+, Node.js 18+ (extension build), Chrome.

```bash
# 0. Install the runtime from GitHub (no clone needed)
pipx install "git+https://github.com/danielzhang/aireader"

# 1. Local runtime: install deps and run once
./scripts/dev.sh run
./scripts/dev.sh              # serve on http://127.0.0.1:8787

# 2. Install as a background service (daily 08:00)
./scripts/install.sh

# 3. Build the extension, then load it in Chrome
cd extension && npm ci && npm run build
# chrome://extensions → Developer mode → Load unpacked → select extension/dist
```

The first run creates a config directory (`config/` in the repo; `~/Library/Application Support/AIReader/config/` after `install.sh`). Edit `rules.yaml` there and the next run picks it up — no restart.

## CLI

| Command | What it does |
|---|---|
| `aireader serve` | Start the local runtime (default port 8787) |
| `aireader run [--force]` | Run once; `--force` ignores cooldown and the CLI circuit breaker |
| `aireader status` | Print runtime state |
| `aireader doctor` | Check config, credentials, CLI, port, daemon, today's data |
| `aireader config init\|check\|migrate` | Create / validate / migrate configs |
| `aireader x login` / `aireader x check` | Log in for the X (Twitter) timeline and verify the session |

### X (Twitter) timeline

Add an account with `strategy: x_timeline` to `accounts.yaml` (example in `docs/configuration.md`), then:

```bash
aireader x login     # opens Chrome; log in yourself, then close the window
aireader x check     # prints the number of tweets visible on the home timeline
aireader run         # timeline items join the candidate pool
```

The session lives in a dedicated Chrome profile (`~/Library/Application Support/AIReader/chrome-x`); your everyday browser cookies and passwords are never read or stored. Re-run `aireader x login` when the session expires.

## HTTP API (loopback only)

| Route | Purpose |
|---|---|
| `GET /health` | Liveness |
| `GET /status.json` | State, stage, cooldown, archived dates |
| `GET /feed.json?date=YYYY-MM-DD` | Latest (or archived) digest |
| `POST /run` | Trigger a run (`202` accepted, `409` running, `429` cooling down) |

## Repository layout

```
src/aireader/        Python package: domain / adapters / app / infra / cli
extension/           TypeScript extension (Vite build → extension/dist)
tests/               unit / contract / api / architecture / golden
scripts/             install, dev, packaging, version sync
docs/                spec, intent, refactor plan, architecture, configuration, troubleshooting
```

See [docs/architecture.md](docs/architecture.md) for the layer map and how to add a fetch or scoring adapter, and [docs/configuration.md](docs/configuration.md) for every config field.

## Development

```bash
pip install -e ".[dev]"          # pytest / ruff / mypy / jsonschema
ruff check src tests && mypy src/aireader && pytest -q

cd extension && npm ci && npm run typecheck && npm run build
```

`pytest` runs offline: adapters are tested against recorded fixtures, and a golden test asserts `feed.json` is byte-identical to the pre-refactor output.

## Scope and fair use

- Only public pages, or content you can already see after logging in yourself. No paywall bypassing, no scraping of other people's private data.
- Fetching is deliberately slow (seconds between accounts). Respect each site's terms of service; use at your own risk.
- Everything stays on your machine: no cloud, no telemetry, nothing uploaded.

## License

MIT — see [LICENSE](LICENSE).

[中文说明](README.zh-CN.md)
