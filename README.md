<!-- <p align="center">
  <img src="docs/gova-logo-2.png" alt="Gova logo" height="540">
</p> -->

<!-- <h1 align="left">Gova</h1> -->

# Gova

**Gova is your AI-powered community moderator, keeping your community clean in real time.**

It watches chat on Discord and Twitch, evaluates messages against your community
policy with an LLM agent, and can reply, time out, or kick bad actors. Moderators
are managed through a REST API, run on a distributed worker pool, and emit events
over Kafka so clients can follow moderation activity live.

## Features

- **AI moderation** - policy-driven agents review each message and choose actions
  such as replying, timing out, or kicking users.
- **Discord and Twitch** - moderation pipelines for Discord servers and Twitch
  chat, with Twitch EventSub subscription handling.
- **Moderator lifecycle** - create, list, update, start, stop, ping, and delete
  moderators, including live policy updates, via the API.
- **Human in the loop** - per-action settings can require approval before an
  action is performed.
- **Event-driven** - Kafka topics, an outbox poller, and WebSocket updates keep
  the API, workers, and consumers in sync.

## Tech stack

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- FastAPI and SQLAlchemy (async) with PostgreSQL
- [pydantic-ai](https://ai.pydantic.dev) for LLM moderation agents
- discord.py and Twitch EventSub integrations
- Kafka for events and Redis for state
- Alembic for database migrations
- pytest with `testcontainers` for integration tests

## How to run

Install dependencies with `uv sync`. Docker must be running for the backing
services.

### 1. Configure environment

```bash
cp .env.example .env
```

### 2. Start infrastructure

```bash
docker compose up -d
```

This starts PostgreSQL, Kafka, Redis, and a Redpanda Console at
`http://localhost:8080`.

### 3. Create/update the database

```bash
uv run src/main.py db upgrade
```

This creates `alembic.ini` from the example if needed and applies all Alembic
migrations.

### 4. Start the API

```bash
uv run uvicorn api.app:app --app-dir src --reload --port 8000
```

### 5. Start workers and consumers (optional)

Run these in separate terminals as needed:

```bash
# Discord server worker
uv run src/main.py moderator worker --host 0.0.0.0 --port 8001 --platform discord

# Twitch worker
uv run src/main.py moderator worker --host 0.0.0.0 --port 8002 --platform twitch

# Chat message consumer
uv run src/main.py channel-messages --interval 5 --batch-size 500

# Outbox poller (publishes queued events to Kafka)
uv run src/main.py outbox --interval 5 --batch-size 100

# Twitch EventSub subscription consumer
uv run src/main.py twitch consumer --interval 5 --batch-size 100
```

## Run tests

```bash
uv run pytest
```

Integration tests start real PostgreSQL, Kafka, and Redis containers through
`testcontainers`, so Docker must be running. The containers bind the ports from
`.env`, so stop any running dev containers first:

```bash
docker compose stop
uv run pytest
docker compose start
```

Performance tests are opt-in. See [Performance](#performance) for the full set
of flags:

```bash
GOVA_PERF_TESTS=1 uv run pytest tests/perf -s
```

## Performance

| Scope                                | Messages | Total chars | Mean chars | Median | Min | Max | Mean words |
| ------------------------------------ | -------: | ----------: | ---------: | -----: | --: | --: | ---------: |
| Full corpus                          |      360 |       5,714 |      15.87 |     15 |   2 |  62 |       3.06 |
| Day 1                                |      120 |       2,058 |      17.15 |      - |   2 |  62 |          - |
| Day 2                                |      120 |       1,907 |      15.89 |      - |   3 |  38 |          - |
| Day 3                                |      120 |       1,749 |      14.57 |      - |   3 |  32 |          - |
| Latency sample (even, 60)            |       60 |         919 |      15.32 |     15 |   2 |  37 |       3.07 |
| Throughput sample (first 20/day, 60) |       60 |       1,193 |      19.88 |     20 |   4 |  40 |       3.87 |

The real-LLM run below used the 60-message samples, not the full corpus.

### Flags

| Flag                              | Default                      | Effect                                                                                                                                                                                                       |
| --------------------------------- | ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `GOVA_PERF_TESTS`                 | unset                        | Master switch. Without it every `perf`-marked test is skipped.                                                                                                                                               |
| `GOVA_PERF_REAL_LLM`              | unset                        | Calls the configured provider instead of the stub. Also stops the dummy LLM credentials from being injected, so `.env` is used.                                                                              |
| `GOVA_PERF_REAL_LLM_MAX_MESSAGES` | `60`                         | Caps the real-LLM latency sample and the throughput offered load (`cap / 3` messages per day) to bound API cost and runtime. Ignored when the LLM is stubbed.                                                |
| `GOVA_PERF_THROUGHPUT_RATES`      | `1,5,10`                     | Comma-separated offered rates in messages per minute; one parametrized test per rate. Each rate offers `rate * 120` messages per day (capped in real-LLM mode).                                              |
| `GOVA_PERF_CONCURRENCY`           | `8`                          | Semaphore bounding in-flight `on_message` calls in the throughput test. Raises/lowers achievable rate via Little's Law (`throughput ~= concurrency / latency`). Does not affect the sequential latency test. |
| `GOVA_PERF_MODEL_LATENCY_MS`      | `5`                          | Simulated per-call model latency in stub mode. Ignored when `GOVA_PERF_REAL_LLM` is set.                                                                                                                     |
| `GOVA_PERF_LATENCY_BUDGET_MS`     | `250` (stub) / `1000` (real) | Pass/fail ceiling for p99 latency in the latency test.                                                                                                                                                       |

### Results

Measured on Python 3.13.7 / pytest 9.2.0 with the Cerelis-1, 60 messages,
concurrency 8. Latency sample: mean 15.32 chars/message; throughput sample:
mean 19.88 chars/message.

| Mode     | Messages |      Mean |       p50 |       p90 |       p95 |       p99 |
| -------- | -------: | --------: | --------: | --------: | --------: | --------: |
| real-llm |       60 | 244.52 ms | 231.52 ms | 254.30 ms | 414.16 ms | 544.50 ms |

| Offered rate | Offered | Completed | Elapsed |       Achieved | Concurrency |
| -----------: | ------: | --------: | ------: | -------------: | ----------: |
|    1 msg/min |      60 |        60 | 3.250 s | 1107.8 msg/min |           8 |
|    5 msg/min |      60 |        60 | 2.280 s | 1579.2 msg/min |           8 |
|   10 msg/min |      60 |        60 | 2.288 s | 1573.2 msg/min |           8 |

### Tuning

- Raise `GOVA_PERF_THROUGHPUT_RATES` to test heavier offered loads; in real-LLM
  mode this stays capped by `GOVA_PERF_REAL_LLM_MAX_MESSAGES`.
- Raise `GOVA_PERF_CONCURRENCY` to model more parallel model calls; watch for
  provider rate limits.
- Lower `GOVA_PERF_MODEL_LATENCY_MS` to isolate pipeline overhead, or raise it to
  model a slower provider without paying for calls.
- Tighten `GOVA_PERF_LATENCY_BUDGET_MS` to catch latency regressions. The
  default is 250 ms for stubbed runs and 1000 ms for real-LLM runs; the measured
  real p99 of 544.50 ms leaves headroom under the latter.
