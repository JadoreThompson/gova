import asyncio
import logging

import uvicorn
from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from moderator.enums import ModeratorPlatform
from core.db.session import get_db_session_dep
from moderator.pipeline.base import IngestionPipeline
from moderator.service.manager import ModeratorManagerService
from moderator.worker.schema import RegisterModeratorRequest


class ModeratorWorker:
    def __init__(
        self,
        host: str,
        port: int,
        platform: ModeratorPlatform,
        moderator_manager_service: ModeratorManagerService,
        pipeline: IngestionPipeline,
    ) -> None:
        self._host = host
        self._port = port
        self._platform = platform
        self._moderator_manager_service = moderator_manager_service
        self._pipeline = pipeline

        self._app = FastAPI()
        config = uvicorn.Config(self._app, host=self._host, port=self._port)
        self._server = uvicorn.Server(config)
        self._is_ready = False
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        return self._port

    @property
    def platform(self) -> ModeratorPlatform:
        return self._platform

    @property
    def pipeline(self) -> IngestionPipeline:
        return self._pipeline

    @property
    def app(self) -> FastAPI:
        return self._app

    @property
    def server(self) -> uvicorn.Server:
        return self._server

    @property
    def is_ready(self) -> bool:
        return self._is_ready

    async def run(self):
        self._assign_routes()
        self._is_ready = True

        async with asyncio.TaskGroup() as tg:
            tg.create_task(self._server.serve())

    def _assign_routes(self):
        @self._app.post("/ping")
        async def ping():
            return "pong"

        @self._app.post("/register")
        async def register(
            body: RegisterModeratorRequest,
            db_sess: AsyncSession = Depends(get_db_session_dep),
        ):
            """Create moderator instance with manager. Pipeline picks it up through manager"""
            await self._moderator_manager_service.create(body.moderator_id, db_sess)
            await db_sess.commit()
