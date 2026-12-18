import logging
import os
import sys
from dotenv import load_dotenv
from pathlib import Path

# Paths
SRC_FOLDER = Path(__file__).resolve().parent
PROJECT_FOLDER = SRC_FOLDER.parent

load_dotenv(PROJECT_FOLDER / ".env")


# Postgres
POSTGRES_HOST = os.environ["POSTGRES_HOST"]
POSTGRES_PORT = int(os.environ["POSTGRES_PORT"])
POSTGRES_USERNAME = os.environ["POSTGRES_USERNAME"]
POSTGRES_PASSWORD = os.environ["POSTGRES_PASSWORD"]
POSTGRES_DB = os.environ["POSTGRES_DB"]

POSTGRES_HOST_CREDS = f"{POSTGRES_HOST}:{POSTGRES_PORT}"
POSTGRES_USER_CREDS = f"{POSTGRES_USERNAME}:{POSTGRES_PASSWORD}"


# Kafka
KAFKA_BOOTSTRAP_SERVERS = os.environ["KAFKA_BOOTSTRAP_SERVERS"]
KAFKA_MODERATOR_ACTIONS_TOPIC = os.environ.get(
    "KAFKA_MODERATOR_ACTIONS_TOPIC", "moderator_actions"
)
KAFKA_MODERATOR_ACTIONS_GROUP_ID = os.environ.get(
    "KAFKA_MODERATOR_ACTIONS_GROUP_ID", "moderator-action-executor"
)
KAFKA_MODERATOR_ACTIONS_RETRY_TOPIC = os.environ.get(
    "KAFKA_MODERATOR_ACTIONS_RETRY_TOPIC", "moderator_actions_retry"
)
KAFKA_MODERATOR_ACTIONS_DLQ_TOPIC = os.environ.get(
    "KAFKA_MODERATOR_ACTIONS_DLQ_TOPIC", "moderator_actions_dlq"
)
MODERATOR_ACTION_MAX_ATTEMPTS = int(os.environ.get("MODERATOR_ACTION_MAX_ATTEMPTS", "3"))
KAFKA_MODERATOR_EVENTS_TOPIC = os.environ.get(
    "KAFKA_MODERATOR_EVENTS_TOPIC", "moderator_events"
)
KAFKA_MODERATOR_EVENTS_GROUP_ID = os.environ.get(
    "KAFKA_MODERATOR_EVENTS_GROUP_ID", "moderator-manager"
)
KAFKA_CHANNEL_MESSAGES_TOPIC = os.environ.get(
    "KAFKA_CHANNEL_MESSAGES_TOPIC", "channel_messages"
)
KAFKA_CHANNEL_MESSAGES_GROUP_ID = os.environ.get(
    "KAFKA_CHANNEL_MESSAGES_GROUP_ID", "moderator-consumer"
)
KAFKA_TWITCH_EVENTS_TOPIC = os.environ.get("KAFKA_TWITCH_EVENTS_TOPIC", "twitch_events")
KAFKA_TWITCH_EVENTS_GROUP_ID = os.environ.get(
    "KAFKA_TWITCH_EVENTS_GROUP_ID", "twitch-events-consumer"
)
KAFKA_DISCORD_EVENTS_TOPIC = os.environ.get(
    "KAFKA_DISCORD_EVENTS_TOPIC", "discord_events"
)


# Redis
REDIS_HOST = os.environ["REDIS_HOST"]
REDIS_PORT = int(os.environ["REDIS_PORT"])
REDIS_USERNAME = os.environ["REDIS_USERNAME"]
REDIS_PASSWORD = os.environ["REDIS_PASSWORD"]
REDIS_DB = int(os.environ["REDIS_DB"])


# LLM
LLM_BASE_URL = os.environ["LLM_BASE_URL"]
LLM_API_KEY = os.environ["LLM_API_KEY"]
LLM_MODEL_NAME = os.environ["LLM_MODEL_NAME"]


# Discord
DISCORD_BOT_TOKEN = os.environ["DISCORD_BOT_TOKEN"]


# Twitch
TWITCH_CLIENT_ID = os.environ.get("TWITCH_CLIENT_ID", "")
TWITCH_CLIENT_SECRET = os.environ.get("TWITCH_CLIENT_SECRET", "")
TWITCH_REDIRECT_URI = os.environ.get("TWITCH_REDIRECT_URI", "")
TWITCH_BOT_ID = os.environ.get("TWITCH_BOT_ID") or None
TWITCH_APP_ACCESS_TOKEN = os.environ.get("TWITCH_APP_ACCESS_TOKEN", "")
TWITCH_TOKEN_URL = os.environ.get(
    "TWITCH_TOKEN_URL", "https://id.twitch.tv/oauth2/token"
)
TWITCH_AUTHORIZE_URL = os.environ.get(
    "TWITCH_AUTHORIZE_URL", "https://id.twitch.tv/oauth2/authorize"
)
TWITCH_CONDUIT_ID = os.environ.get("TWITCH_CONDUIT_ID") or None
TWITCH_CONDUIT_SHARD_COUNT = int(os.environ.get("TWITCH_CONDUIT_SHARD_COUNT", "1"))
TWITCH_SUBSCRIPTION_BATCH_SIZE = int(
    os.environ.get("TWITCH_SUBSCRIPTION_BATCH_SIZE", "100")
)
TWITCH_SUBSCRIPTION_BATCH_INTERVAL = float(
    os.environ.get("TWITCH_SUBSCRIPTION_BATCH_INTERVAL", "1.0")
)


# HTTP API
APP_ALLOWED_ORIGINS = os.environ["APP_ALLOWED_ORIGINS"].split(",")
APP_ALLOWED_HEADERS = os.environ["APP_ALLOWED_HEADERS"].split(",")
APP_ALLOWED_METHODS = os.environ["APP_ALLOWED_METHODS"].split(",")
APP_ALLOW_CREDENTIALS = os.environ["APP_ALLOW_CREDENTIALS"] == "1"

# Frontend / Password Reset
FRONTEND_BASE_URL = os.environ.get(
    "FRONTEND_BASE_URL",
    os.environ.get("FRONTEND_URL", "http://localhost:3000"),
).rstrip("/")

# Discord OAuth
DISCORD_CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.environ.get("DISCORD_CLIENT_SECRET", "")
DISCORD_REDIRECT_URI = os.environ.get("DISCORD_REDIRECT_URI") or (
    f"{FRONTEND_BASE_URL}/auth/discord/oauth?type=user"
)
DISCORD_BOT_REDIRECT_URI = os.environ.get("DISCORD_BOT_REDIRECT_URI") or (
    f"{FRONTEND_BASE_URL}/auth/discord/oauth?type=bot"
)

PASSWORD_RESET_EXPIRY_SECS = int(os.environ.get("PASSWORD_RESET_EXPIRY_SECS", "900"))
EMAIL_VERIFICATION_EXPIRY_SECS = int(
    os.environ.get("EMAIL_VERIFICATION_EXPIRY_SECS", "86400")
)
EMAIL_VERIFICATION_RESEND_LIMIT = int(
    os.environ.get("EMAIL_VERIFICATION_RESEND_LIMIT", "5")
)
EMAIL_VERIFICATION_RESEND_WINDOW_SECS = int(
    os.environ.get("EMAIL_VERIFICATION_RESEND_WINDOW_SECS", "86400")
)


# Email
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "brevo").strip().lower()
EMAIL_FROM_ADDRESS = os.environ.get("EMAIL_FROM_ADDRESS", "noreply@gova.local")
EMAIL_FROM_NAME = os.environ.get("EMAIL_FROM_NAME", "Gova")

# Brevo
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
BREVO_API_URL = os.environ.get("BREVO_API_URL", "https://api.brevo.com/v3/smtp/email")

# SMTP (defaults to the Mailpit container)
SMTP_HOST = os.environ.get("SMTP_HOST", "localhost")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "1025"))
SMTP_USERNAME = os.environ.get("SMTP_USERNAME", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_START_TLS = os.environ.get("SMTP_START_TLS", "0") == "1"
SMTP_TIMEOUT_SECS = float(os.environ.get("SMTP_TIMEOUT_SECS", "10"))


# JWT Configuration
JWT_COOKIE_ALIAS = os.environ["JWT_COOKIE_ALIAS"]
JWT_ALGO = os.environ["JWT_ALGO"]
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_EXPIRY_SECS = int(os.environ["JWT_EXPIRY_SECS"])


# Logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

handler = logging.StreamHandler(sys.stdout)
logger.addHandler(handler)

aiokafka_logger = logging.getLogger("aiokafka")
aiokafka_logger.setLevel(logging.WARNING)

kafka_logger = logging.getLogger("kafka")
kafka_logger.setLevel(logging.WARNING)

del logger
del handler


# Environment
IS_PRODUCTION = os.getenv("IS_PRODUCTION", "0") == "1"
