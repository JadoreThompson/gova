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

This starts PostgreSQL, Kafka, Redis, a Redpanda Console at
`http://localhost:8080`, and Mailpit with its SMTP server on port `1025` and
web UI at `http://localhost:8025`.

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

# Moderator action executor (the only process that performs actions)
uv run src/main.py actions --interval 1 --batch-size 100

# Outbox poller (publishes queued events to Kafka)
uv run src/main.py outbox --interval 5 --batch-size 100

# Twitch EventSub subscription consumer
uv run src/main.py twitch consumer --interval 5 --batch-size 100
```

## Pagination

List endpoints return a paginated envelope instead of a bare list:

```json
{
  "page": 1,
  "size": 50,
  "has_next": false,
  "data": []
}
```

`page` is the requested 1-based page, `size` is the number of items in `data`,
and `has_next` is `true` when another page exists. `GET /api/v1/moderators/`,
`GET /api/v1/moderators/{id}/action`, and `GET /api/v1/discord/guilds` accept
`page` and `limit` (1-100, default 50). `GET /api/v1/moderators/{id}/actions/stats/daily`
returns its seven-day series as a single page (`page=1`, `has_next=false`).

## Moderator actions

Moderators never act on a platform directly. When the agent picks an action,
the moderator runtime publishes an `action_requested` event to
`KAFKA_MODERATOR_ACTIONS_TOPIC` with `"requester": "system"`. The event holds
the action parameters in `action` and the execution context in dedicated
fields: `guild_id`, `channel_id` and `message_id` for Discord;
`broadcaster_id` and `message_id` for Twitch. The `actions` consumer
(`ActionEventConsumer`) is the single component that executes them, using the
platform executors in `moderator.executor`.

Action status moves through `pending`, `awaiting_approval`, `approved`,
`rejected`, `complete` and `failed`. Actions whose settings require approval
wait in `awaiting_approval` until a user decides:

| Endpoint                                          | Description                                                                                                                              |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/v1/moderators/{id}/action`              | The moderator's actions, newest first, in the paginated envelope. Optional `status`, `page` and `limit`.                                  |
| `GET /api/v1/moderators/{id}/action/{action_id}`  | One action with its audit trail.                                                                                                         |
| `GET /api/v1/moderators/{id}/actions/stats`       | Action counts for the moderator, grouped by status (`by_status`) and action type (`by_type`).                                            |
| `GET /api/v1/moderators/{id}/actions/stats/daily` | Single-page paginated envelope with bar-chart data for the past seven UTC days; each point carries `date`, `total` and per-status counts. |
| `POST /api/v1/moderators/{id}/actions/approve`    | Body `{"action_id": "..."}`. Audits the approval, marks the action `approved` and requests its execution with the JWT user as requester. |
| `POST /api/v1/moderators/{id}/actions/reject`     | Body `{"action_id": "..."}`. Audits the rejection and marks the action `rejected`; it is never executed.                                 |

Approving or rejecting an action that is not awaiting approval returns `409`.

Every execution attempt is preceded by an audit log check, so redelivered or
retried events never repeat an operation. Failed attempts go to
`KAFKA_MODERATOR_ACTIONS_RETRY_TOPIC`. After `MODERATOR_ACTION_MAX_ATTEMPTS`
attempts (default 3) the action is marked `failed` and sent to
`KAFKA_MODERATOR_ACTIONS_DLQ_TOPIC`. Retry and DLQ events go through the
outbox, so the outbox poller must be running.

## Discord OAuth

The frontend receives Discord's redirect and then calls one of two authenticated
callback endpoints with the authorization code in the JSON body (cookie JWT
required):

| Flow             | Endpoint                              | Required scopes      | Redirect URI                                                                          |
| ---------------- | ------------------------------------- | -------------------- | ------------------------------------------------------------------------------------- |
| User connection  | `POST /api/v1/auth/discord/oauth`     | `identify`, `guilds` | `DISCORD_REDIRECT_URI` (e.g. `http://localhost:5173/auth/discord/oauth?type=user`)    |
| Bot installation | `POST /api/v1/auth/discord/oauth/bot` | `bot`                | `DISCORD_BOT_REDIRECT_URI` (e.g. `http://localhost:5173/auth/discord/oauth?type=bot`) |

Both endpoints accept a JSON body and return `204` on success. The user endpoint
expects `{"code": "..."}`; the bot endpoint expects
`{"code": "...", "guild_id": "..."}`. The user flow exchanges the code,
validates that the token response granted `identify` and `guilds`, fetches the
Discord profile from `/users/@me`, and persists the access token, refresh token,
scopes, expiry, Discord user ID, and username. The bot flow
exchanges the code with the bot redirect URI, validates the `bot` scope
(`guild_id` in the request body or the returned `guild` object also confirms the
install when Discord omits `bot` from the token scope), and records the bot
authorization/guild.

If the OAuth response is missing required scopes, the API returns `400` with an
error detail such as `Missing required Discord OAuth scopes: guilds`.

## Platform endpoints

All endpoints require the JWT cookie (`depends_jwt`). Profile data is fetched
live from the platform, and expired access tokens are refreshed using the stored
refresh token. If a refresh fails, the API returns `401` with code
`PLATFORM_RECONNECT_REQUIRED` so the client can restart OAuth. Missing
connections return `404` with code `PLATFORM_NOT_CONNECTED`.

| Endpoint                            | Description                                                                                                                                                                                       |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /api/v1/discord/me`            | Live Discord profile for the connected account (`id`, `username`, `avatar`).                                                                                                                      |
| `DELETE /api/v1/discord/me`         | Removes the user's stored Discord platform token(s) and emits a `connection_removed` event to `KAFKA_DISCORD_EVENTS_TOPIC` through the outbox in the same transaction. Returns `204`; `404` if not connected. |
| `GET /api/v1/discord/guilds`        | Guilds the connected Discord account owns, in the paginated envelope. Supports optional `search` for a case-insensitive name match across all owned guilds, plus `page` and `limit`. |
| `GET /api/v1/twitch/me`             | Live Twitch profile (`id`, `display_name`, `created_at`) for the connected account from Helix `/users`.                                                                                           |
| `DELETE /api/v1/twitch/me`          | Removes the user's stored Twitch platform token(s) and emits a Twitch subscription cancel-requested event to `KAFKA_TWITCH_EVENTS_TOPIC` through the outbox in the same transaction. Returns `204`; `404` if not connected. |
| `GET /api/v1/me`                    | User profile with a live-fetched `connections` list. Each entry contains `platform`, `platform_user_id`, `avatar`, and `username`. Platforms whose profile fetch fails are omitted from the list. |

Configure `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_REDIRECT_URI`,
and `DISCORD_BOT_REDIRECT_URI` in `.env`. The redirect URIs registered in the
Discord developer portal must exactly match the frontend callback URLs,
including the `?type=user` / `?type=bot` query parameters. The frontend
authorization URLs request the required scopes, for example:

```text
https://discord.com/oauth2/authorize?client_id=<client_id>&response_type=code&redirect_uri=<urlencoded user redirect URI>&scope=identify%20guilds
https://discord.com/oauth2/authorize?client_id=<client_id>&response_type=code&redirect_uri=<urlencoded bot redirect URI>&scope=bot&permissions=8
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
