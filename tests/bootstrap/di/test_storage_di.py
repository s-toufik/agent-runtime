from datetime import timedelta

import pytest

from bootstrap.di.agent_di import AgentDI
from bootstrap.di.storage_di import StorageDI
from bootstrap.di.storage_unavailable_exception import StorageUnavailableException


@pytest.fixture
def storage(di: AgentDI, logger) -> StorageDI:
    return StorageDI(di._configuration, logger, di._register_repository, "assistant")


async def test_an_unreachable_database_stops_the_a2a_task_storage(storage) -> None:
    with pytest.raises(StorageUnavailableException, match="a2a_tasks_postgresql"):
        await storage.a2a_tasks()


async def test_an_unreachable_database_stops_the_conversations(storage) -> None:
    with pytest.raises(StorageUnavailableException, match="conversation_postgresql"):
        await storage.checkpointer()
    await storage.close()


def test_each_agent_keeps_its_a2a_tasks_in_its_own_table(storage) -> None:
    operation = storage._operation("a2a_tasks_postgresql")

    assert (operation.collection("tasks"), operation.ttl) == ("tasks_assistant", 604800)


async def test_an_unreachable_database_stops_the_transcripts(storage) -> None:
    with pytest.raises(StorageUnavailableException, match="conversation_postgresql"):
        await storage.transcripts()


def test_conversations_expire_after_their_ttl(storage) -> None:
    assert storage.conversation_ttl() == timedelta(seconds=604800)
