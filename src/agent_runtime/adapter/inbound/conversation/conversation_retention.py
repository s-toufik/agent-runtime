import asyncio
from datetime import timedelta

from pycraftcore.logger.port import Logger

from agent_runtime.application.port.inbound.purge_conversations_port import (
    PurgeConversationsPort,
)

PURGE_INTERVAL: timedelta = timedelta(hours=1)


class ConversationRetention:
    def __init__(
        self,
        purge: PurgeConversationsPort,
        ttl: timedelta,
        logger: Logger,
        interval: timedelta = PURGE_INTERVAL,
    ) -> None:
        self._purge = purge
        self._ttl = ttl
        self._logger = logger
        self._interval = interval

    async def run(self) -> None:
        while True:
            try:
                removed: int = await self._purge.handle()
                if removed:
                    self._logger.info(f"Removed {removed} conversations older than {self._ttl}")
            except Exception as exception:
                self._logger.warning(f"Conversation cleanup failed: {exception}")
            await asyncio.sleep(self._interval.total_seconds())
