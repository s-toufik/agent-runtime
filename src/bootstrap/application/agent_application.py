import traceback
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from pycraftcore.web.asgi import ASGIApp
from pycraftcore.web.schema import ApiSettings

from bootstrap.application.application_metadata import APPLICATION_VERSION
from bootstrap.application.fastapi.fastapi_api import create_fastapi_api
from bootstrap.configuration.settings import ProcessSettings
from bootstrap.container.agent_container import AgentContainer


@asynccontextmanager
async def _lifespan(container: AgentContainer) -> AsyncGenerator[None]:
    try:
        await container.boot()
    except Exception as exception:
        container.logging.critical(
            "Agent container failed to boot:\n" + "".join(traceback.format_exception(exception))
        )
        raise

    try:
        yield
    finally:
        await container.stop()


def create_agent_application(settings: ProcessSettings | None = None) -> ASGIApp:
    process_settings = settings or ProcessSettings.from_environment()
    container = AgentContainer(process_settings)
    server = container.server

    api = ApiSettings(
        title=server.name,
        version=APPLICATION_VERSION,
        base_path=server.base_path,
        root_path=server.root_path,
        docs=server.docs,
        cors_origins=server.cors_origins,
    )
    return create_fastapi_api(
        api,
        lifespan=lambda: _lifespan(container),
        agent=lambda: container.stream_agent_controller,
        models=lambda: container.list_models,
        agents=lambda: container.list_agents,
        activity=lambda: container.get_activity,
        conversations=lambda: container.list_conversations,
        conversation=lambda: container.get_conversation,
        forget_conversation=lambda: container.delete_conversation,
        a2a_handler=container.a2a_request_handler,
        agent_card=container.a2a_agent_card,
        a2a_options=lambda: container.a2a_options,
        routes=container.agent.routes,
        verifier=container.token_verifier,
        required_role=container.required_role,
        actuator=container.actuator,
        logger=container.logging,
    )
