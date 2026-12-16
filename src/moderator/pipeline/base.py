from abc import ABC, abstractmethod


class IngestionPipeline(ABC):

    @abstractmethod
    async def run(self): ...
