from lib.util import use_application_platform_package

use_application_platform_package()

import click

from cli.action_consumer import moderator_actions
from cli.consumer import channel_messages
from cli.db import db
from cli.moderator import moderator
from cli.outbox import outbox
from cli.twitch import twitch


@click.group()
def cli() -> None:
    pass


cli.add_command(channel_messages)
cli.add_command(db)
cli.add_command(moderator)
cli.add_command(moderator_actions)
cli.add_command(outbox)
cli.add_command(twitch)


if __name__ == "__main__":
    cli()
