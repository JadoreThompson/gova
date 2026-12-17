# AGENTS.md

AI-powered Discord community moderator with a FastAPI backend in progress. Python 3.13, `uv`, pydantic-ai v2, discord.py 2.x, FastAPI, async SQLAlchemy over Postgres, Redis, Kafka.

## Commands

- `uv run pytest` — full suite. Single file/test: `uv run pytest tests/user/test_user_create.py -q`.
- Perf tests are opt-in: `$env:GOVA_PERF_TESTS=1; uv run pytest tests/perf -s` (PowerShell) or `GOVA_PERF_TESTS=1 uv run pytest tests/perf -s` (bash). `GOVA_PERF_REAL_LLM=1` calls the real provider instead of the stub, capped by `GOVA_PERF_REAL_LLM_MAX_MESSAGES` (default 60). See `README.md` for the other `GOVA_PERF_*` flags.
- No linter, typechecker, CI, or pre-commit are configured. Don't invent commands.

## Testing quirks

- Integration tests start real Postgres/Kafka/Redis via `testcontainers` — Docker must be running. Containers bind the ports from `.env`, so don't run the suite alongside `docker-compose.yaml`.
- DB tests use `@pytest.mark.asyncio(loop_scope="session")`; keep that scope or the shared engine/session breaks. Copy the pattern from `tests/moderator/test_moderator_create.py`.
- Tests target services against the real DB (fixtures in `conftest.py`), not HTTP routers.
- Keep unit tests for manager behavior in one `test_<class>_<method>.py` file per method; use shared helpers for constructing the manager and mock external boundaries such as Kafka and database sessions.
- Within each method's test file, cover the main successful behavior and meaningful early-return/error branches. Test private helpers through the public method that uses them unless they have meaningful independent behavior.
- To prevent port conflicts between test containers and dev containers call `docker compose stop`. Once complete `docker compose start` to bring the containers back online.

## Layout

- Domain packages (`auth`, `user`, `moderator`) share one shape: `model.py` (SQLAlchemy), `schema.py` (Pydantic DTOs), `service.py`, `router.py`, `exception.py`, `enums.py`. Service methods take `db_sess: AsyncSession` as the last argument and raise domain exceptions; routers don't catch them.

## Packages

Application code lives under `src/` (imported as top-level packages, e.g. `from user.service import UserService`).

- `api` — FastAPI app, CORS/exception middleware, and DI providers (`deps.py`) for services and clients.
- `auth` — registration/login, email verification and password reset, Discord/Twitch OAuth, platform tokens, and Twitch EventSub subscription handling/consumption.
- `user` — user model, CRUD/password service, profile router (`/me`).
- `moderator` — moderator domain: models/CRUD, control events, live moderator registry, and re-exports of the packages below.
  - `moderator.action` — platform action schemas (Discord/Twitch reply, timeout, kick, ban) and approval settings. Action models hold only action parameters; execution context (guild/channel/message, broadcaster) lives on the `ACTION_REQUESTED` event.
  - `moderator.adapter` — platform bridge that resolves channel messages and hands them to moderators. Never performs actions.
  - `moderator.agent` — pydantic-ai evaluation agents, prompts, and LLM config.
  - `moderator.conversation` — in-memory conversation history models and manager.
  - `moderator.pipeline` — platform ingestion pipelines from Discord/Twitch clients to Kafka messages and moderator lifecycle.
  - `moderator.executor` — per-platform action executors, `execute_action(action, *args, **kwargs)` with context passed as keyword arguments.
  - `moderator.service` — moderator CRUD/control, runtime manager, platform moderator services (which only request actions), channel message consumer, action persistence (`action.py`), action audit log (`audit.py`), and `ActionEventConsumer` (`action_consumer.py`), the only component that executes actions.
  - `moderator.worker` — per-platform FastAPI worker process running a pipeline and `/register`/`/ping` endpoints.
- `event` — transactional outbox publisher, Kafka producer/consumer factories, outbox poller, and retry/DLQ routing (`dlq.py`).
- `core` — shared infra: base exception handlers/discovery and Redis rate limiting.
  - `core.db` — SQLAlchemy engines, async/sync session context managers, base model, column helpers.
  - `core.email` — email service abstraction with SMTP and Brevo backends.
  - `core.redis` — Redis client factory/singleton.
- `security` — auth security; `security.jwt` signs/validates JWTs and manages auth cookies.
- `social_media` — external platform clients; `social_media.twitch` wraps twitchio client creation.
- `cli` — CLI commands for migrations, workers, consumers (including the `actions` executor), and outbox polling (entry point `src/main.py`).
- `lib` — small shared helpers (UTC datetime, UUID).
- `config.py` — environment-driven configuration constants.

## Style

- Pydantic `BaseModel` for all DTOs and LLM structured output; `async` for anything touching DB, Discord, Kafka, or the LLM.
- httpx is used for tests, aiohttp for aplication code
