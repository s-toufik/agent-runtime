from collections.abc import Callable

from fastapi import APIRouter, Response

from agent_runtime.application.port.inbound.delete_conversation_port import (
    DeleteConversationPort,
)
from agent_runtime.application.port.inbound.get_conversation_port import GetConversationPort
from agent_runtime.application.port.inbound.list_conversations_port import (
    ListConversationsPort,
)
from bootstrap.application.fastapi.router.token_identity import CurrentOwner
from bootstrap.application.fastapi.schema.conversation_schema import (
    ConversationListSchema,
    ConversationSchema,
)

CONVERSATION_TAG: str = "Conversation"
CONVERSATIONS_PATH: str = "/v1/conversations"


def conversation_router(
    listing: Callable[[], ListConversationsPort],
    reading: Callable[[], GetConversationPort],
    deleting: Callable[[], DeleteConversationPort],
) -> APIRouter:
    router = APIRouter(prefix=CONVERSATIONS_PATH, tags=[CONVERSATION_TAG])

    @router.get("")
    async def list_conversations(owner: CurrentOwner) -> ConversationListSchema:
        return ConversationListSchema.from_domain(await listing().handle(owner))

    @router.get("/{conversation_id}")
    async def get_conversation(conversation_id: str, owner: CurrentOwner) -> ConversationSchema:
        return ConversationSchema.from_transcript(await reading().handle(conversation_id, owner))

    @router.delete("/{conversation_id}", status_code=204)
    async def delete_conversation(conversation_id: str, owner: CurrentOwner) -> Response:
        await deleting().handle(conversation_id, owner)
        return Response(status_code=204)

    return router
