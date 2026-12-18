import twitchio

from config import (
    TWITCH_APP_ACCESS_TOKEN,
    TWITCH_BOT_ID,
    TWITCH_CLIENT_ID,
    TWITCH_CLIENT_SECRET,
    TWITCH_CONDUIT_ID,
)


class TwitchClientFactory:
    @classmethod
    def create(cls, conduit_id: str | None = TWITCH_CONDUIT_ID) -> twitchio.AutoClient:
        kw = {}
        if conduit_id is not None:
            kw["conduit_id"] = conduit_id

        client = twitchio.AutoClient(
            client_id=TWITCH_CLIENT_ID,
            client_secret=TWITCH_CLIENT_SECRET,
            bot_id=TWITCH_BOT_ID,
            **kw,
        )
        client._http._app_token = TWITCH_APP_ACCESS_TOKEN
        return client
