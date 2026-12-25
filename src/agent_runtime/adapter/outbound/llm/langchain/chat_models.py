from httpx import AsyncClient
from langchain_core.language_models import BaseChatModel

from agent_runtime.adapter.outbound.llm.langchain.chat_factory import LLMChat
from agent_runtime.adapter.outbound.llm.schema import ModelConnector, ModelParameters
from agent_runtime.domain.turn.model_choice import ModelChoice

MAX_CLIENTS: int = 32


class ChatModels:
    def __init__(
        self,
        connector: ModelConnector,
        parameters: ModelParameters,
        http_client: AsyncClient | None = None,
    ) -> None:
        self._connector = connector
        self._parameters = parameters
        self._http_client = http_client
        self._clients: dict[ModelChoice, BaseChatModel] = {}

    def for_model(self, choice: ModelChoice) -> BaseChatModel:
        client: BaseChatModel | None = self._clients.get(choice)
        if client is None:
            if len(self._clients) >= MAX_CLIENTS:
                self._clients.pop(next(iter(self._clients)))
            client = LLMChat(
                self._connector, self._parameters, choice, self._http_client
            ).create_chat_client()
            self._clients[choice] = client
        return client
