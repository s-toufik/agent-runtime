from datetime import timedelta

import pytest

from agent_runtime.application.agent.activity_tracker import ActivityTracker
from agent_runtime.application.use_case.delete_conversation import DeleteConversation
from agent_runtime.application.use_case.get_activity import GetActivity
from agent_runtime.application.use_case.get_conversation import GetConversation
from agent_runtime.application.use_case.list_conversations import ListConversations
from agent_runtime.application.use_case.open_conversation import OpenConversation
from agent_runtime.application.use_case.purge_conversations import PurgeConversations
from agent_runtime.domain.conversation.transcript import Exchange, Transcript
from agent_runtime.domain.exception.conversation_not_found_exception import (
    ConversationNotFoundException,
)
from tests.support.conversations import (
    NOW,
    FixedClock,
    InMemoryConversationMemory,
    InMemoryTranscripts,
)

MINE = Transcript.started("c1", "a1b2", "plan dinner", NOW - timedelta(days=1))
OLDER = Transcript.started("c2", "a1b2", "travel", NOW - timedelta(days=9))
THEIRS = Transcript.started("c3", "z9", "secret", NOW)
EXCHANGE = Exchange.asked("plan dinner", NOW)


def _transcripts() -> InMemoryTranscripts:
    transcripts = InMemoryTranscripts(MINE, OLDER, THEIRS)
    transcripts.recorded["c1"] = [EXCHANGE]
    return transcripts


async def test_a_new_or_own_conversation_opens() -> None:
    opening = OpenConversation(_transcripts())

    await opening.handle("c1", "a1b2")
    await opening.handle("new", "a1b2")


async def test_someone_else_s_conversation_does_not_open() -> None:
    with pytest.raises(ConversationNotFoundException):
        await OpenConversation(_transcripts()).handle("c3", "a1b2")


async def test_a_person_lists_only_their_conversations_most_recent_first() -> None:
    listed = await ListConversations(_transcripts()).handle("a1b2")

    assert [transcript.id for transcript in listed] == ["c1", "c2"]


async def test_a_conversation_comes_with_its_exchanges() -> None:
    transcript = await GetConversation(_transcripts()).handle("c1", "a1b2")

    assert transcript.exchanges == (EXCHANGE,)


@pytest.mark.parametrize("conversation_id", ["c3", "missing"])
async def test_an_unknown_or_foreign_conversation_is_not_found(conversation_id: str) -> None:
    with pytest.raises(ConversationNotFoundException):
        await GetConversation(_transcripts()).handle(conversation_id, "a1b2")


async def test_deleting_forgets_the_memory_and_the_transcript() -> None:
    transcripts, memory = _transcripts(), InMemoryConversationMemory()

    await DeleteConversation(transcripts, memory).handle("c1", "a1b2")

    assert "c1" not in transcripts.transcripts and memory.forgotten == ["c1"]


@pytest.mark.parametrize("conversation_id", ["c3", "missing"])
async def test_nobody_deletes_what_is_not_theirs(conversation_id: str) -> None:
    transcripts, memory = _transcripts(), InMemoryConversationMemory()

    with pytest.raises(ConversationNotFoundException):
        await DeleteConversation(transcripts, memory).handle(conversation_id, "a1b2")

    assert len(transcripts.transcripts) == 3 and memory.forgotten == []


async def test_idle_conversations_are_purged_from_memory_and_transcripts() -> None:
    transcripts, memory = _transcripts(), InMemoryConversationMemory("c2", "t-a2a")
    purge = PurgeConversations(memory, transcripts, timedelta(days=7), FixedClock())

    removed = await purge.handle()

    assert removed == 2
    assert memory.cutoffs == [NOW - timedelta(days=7)]
    assert memory.forgotten == ["c2", "t-a2a"]
    assert sorted(transcripts.transcripts) == ["c1", "c3"]


def test_the_activity_is_what_the_tracker_sees() -> None:
    tracker = ActivityTracker()
    tracker.started("kitchen")

    assert GetActivity(tracker).handle() == tracker.snapshot()
