"""Seed the configured Postgres database with moderator scheduling data.

Run with ``uv run pytest scripts/seed_moderators.py -s``. This file lives
outside ``tests/`` on purpose so ``tests/conftest.py`` does not start its own
Postgres container; it writes to the database configured in ``.env``. The file
name does not match pytest's default patterns, so it is only collected when
passed explicitly.

It creates a user, one Discord community and one YouTube community, and
moderators for each.
"""

import asyncio
import uuid
from dataclasses import dataclass

import pytest
from argon2 import PasswordHasher

from moderator.enums import ModeratorPlatform
from sqlalchemy import delete
from core.db.client import POSTGRES_ENGINE_SYNC
from core.db.model import Base
from core.db.session import get_db_session
from event.publisher import AIOKafkaEventPublisher
from moderator.model import Moderator
from moderator.schema import ModeratorCreate
from moderator.service.moderator import ModeratorService
from tests.perf.flags import is_seeding
from user.model import User
from user.schema import UserCreate
from user.service import UserService


@dataclass
class SeedModerator:
    id: uuid.UUID
    name: str


@dataclass
class SchedulingSeed:
    user_id: uuid.UUID
    communities: dict[str, str]
    moderators: dict[str, list[SeedModerator]]


def ensure_schema() -> None:
    Base.metadata.create_all(bind=POSTGRES_ENGINE_SYNC)


async def cleanup_seed_data(db_sess) -> None:
    await db_sess.execute(delete(Moderator).where(Moderator.name.like("Seed %")))
    await db_sess.execute(delete(User).where(User.username.like("seed-owner-%")))


async def seed_scheduling_data() -> SchedulingSeed:
    suffix = uuid.uuid4().hex

    async with get_db_session() as db_sess:
        await cleanup_seed_data(db_sess)

        user_service = UserService(PasswordHasher())
        moderator_service = ModeratorService(AIOKafkaEventPublisher())

        user = await user_service.create(
            UserCreate(
                username=f"seed-owner-{suffix}",
                email=f"seed-owner-{suffix}@example.com",
                password="password-1",
            ),
            db_sess,
        )

        discord_community_id = f"seed-discord-{suffix}"
        youtube_community_id = f"seed-youtube-{suffix}"

        discord_moderators = [
            await moderator_service.create(
                ModeratorCreate(
                    platform=ModeratorPlatform.DISCORD,
                    platform_community_id=discord_community_id,
                    community_policy="Be respectful and keep discussions on topic.",
                    name="Seed Discord Moderator",
                    action_config={},
                ),
                user.id,
                db_sess,
            )
        ]
        youtube_moderators = [
            await moderator_service.create(
                ModeratorCreate(
                    platform=ModeratorPlatform.YOUTUBE,
                    platform_community_id=youtube_community_id,
                    community_policy="No spam or harassment in the comments.",
                    name="Seed YouTube Moderator",
                    action_config={},
                ),
                user.id,
                db_sess,
            )
        ]

        return SchedulingSeed(
            user_id=user.id,
            communities={
                "discord": discord_community_id,
                "youtube": youtube_community_id,
            },
            moderators={
                "discord": [
                    SeedModerator(id=m.id, name=m.name) for m in discord_moderators
                ],
                "youtube": [
                    SeedModerator(id=m.id, name=m.name) for m in youtube_moderators
                ],
            },
        )


@pytest.mark.skipif((not is_seeding()), reason="Seed mode disabled")
def test_seed_moderators() -> None:
    ensure_schema()
    seed = asyncio.run(seed_scheduling_data())

    print("\n=== Scheduling seed ===")
    print(f"user: {seed.user_id}")
    for platform, community_id in seed.communities.items():
        print(f"community[{platform}]: {community_id}")
    for platform, moderators in seed.moderators.items():
        for moderator in moderators:
            print(f"moderator[{platform}]: {moderator.id} ({moderator.name})")
