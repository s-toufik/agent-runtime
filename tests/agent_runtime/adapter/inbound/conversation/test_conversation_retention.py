import asyncio
from datetime import timedelta

from agent_runtime.adapter.inbound.conversation.conversation_retention import (
    ConversationRetention,
)

WEEK = timedelta(days=7)


class CountingPurge:
    def __init__(self, *results: int | Exception) -> None:
        self._results = list(results)
        self.done = asyncio.Event()

    async def handle(self) -> int:
        result = self._results.pop(0)
        if not self._results:
            self.done.set()
        if isinstance(result, Exception):
            raise result
        return result


async def _run(retention: ConversationRetention, purge: CountingPurge) -> None:
    task = asyncio.create_task(retention.run())
    await asyncio.wait_for(purge.done.wait(), timeout=1)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_each_round_purges_and_reports_what_it_removed(logger) -> None:
    purge = CountingPurge(2, 0)

    await _run(ConversationRetention(purge, WEEK, logger, timedelta(0)), purge)

    assert logger.messages("info") == ["Removed 2 conversations older than 7 days, 0:00:00"]


async def test_a_failed_round_is_reported_and_the_next_one_still_runs(logger) -> None:
    purge = CountingPurge(RuntimeError("database down"), 1)

    await _run(ConversationRetention(purge, WEEK, logger, timedelta(0)), purge)

    assert logger.messages("warning") == ["Conversation cleanup failed: database down"]
    assert logger.messages("info") == ["Removed 1 conversations older than 7 days, 0:00:00"]
