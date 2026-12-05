import asyncio
from dataclasses import dataclass, field

from a2a.client import Client
from a2a.types.a2a_pb2 import (
    CancelTaskRequest,
    Message,
    SendMessageRequest,
    StreamResponse,
    Task,
    TaskState,
)
from google.protobuf import json_format
from pycraftcore.logger.port import Logger

from agent_runtime.application.port.outbound.peer_agents import ProgressListener
from agent_runtime.domain.agent.peer_reply import PeerOutcome
from agent_runtime.domain.event.progress import PROGRESS_KEY, Progress

OUTCOMES: dict[int, PeerOutcome] = {
    TaskState.TASK_STATE_COMPLETED: PeerOutcome.ANSWERED,
    TaskState.TASK_STATE_INPUT_REQUIRED: PeerOutcome.NEEDS_INPUT,
    TaskState.TASK_STATE_REJECTED: PeerOutcome.REFUSED,
    TaskState.TASK_STATE_FAILED: PeerOutcome.FAILED,
    TaskState.TASK_STATE_CANCELED: PeerOutcome.FAILED,
}

RELEASE_TIMEOUT_SECONDS: float = 5.0


class PeerTask:
    def __init__(self, client: Client, agent: str, logger: Logger) -> None:
        self._client = client
        self._agent = agent
        self._logger = logger
        self._run = PeerRun()
        self._identified: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    @property
    def settled(self) -> bool:
        return self._run.settled

    async def follow(self, message: Message, progress: ProgressListener | None) -> PeerRun:
        async for response in self._client.send_message(SendMessageRequest(message=message)):
            update: Progress | None = self._run.read(response)
            if self._run.task_id and not self._identified.done():
                self._identified.set_result(self._run.task_id)
            if update is not None and progress is not None:
                await progress(update)
        return self._run

    async def release(self, following: asyncio.Task[PeerRun]) -> None:
        task_id: str = await self._task_id(following)
        following.cancel()
        if task_id and not self.settled:
            await self._cancel(task_id)

    async def _task_id(self, following: asyncio.Task[PeerRun]) -> str:
        done, _ = await asyncio.wait(
            {self._identified, following},
            timeout=RELEASE_TIMEOUT_SECONDS,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if not done:
            self._logger.warning(
                f"Agent '{self._agent}' named no task within {RELEASE_TIMEOUT_SECONDS:g}s,"
                " so none was cancelled"
            )
        return self._run.task_id

    async def _cancel(self, task_id: str) -> None:
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT_SECONDS):
                await self._client.cancel_task(CancelTaskRequest(id=task_id))
        except Exception as exception:
            self._logger.warning(f"Agent '{self._agent}' kept task {task_id}: {exception}")
        else:
            self._logger.info(f"Agent '{self._agent}' cancelled task {task_id}")


@dataclass
class PeerRun:
    task_id: str = ""
    state: int | None = None
    answer: list[str] = field(default_factory=list)
    status: list[str] = field(default_factory=list)

    @property
    def settled(self) -> bool:
        return self.state in OUTCOMES

    def read(self, response: StreamResponse) -> Progress | None:
        if response.HasField("task"):
            self._take_task(response.task)
        elif response.HasField("artifact_update"):
            update = response.artifact_update
            self.task_id = self.task_id or update.task_id
            if not update.append:
                self.answer.clear()
            self.answer.extend(part.text for part in update.artifact.parts)
        elif response.HasField("status_update"):
            update = response.status_update
            self.task_id = self.task_id or update.task_id
            self.state = update.status.state
            if update.status.HasField("message"):
                self.status = [part.text for part in update.status.message.parts]
            return _progress(update.metadata)
        return None

    def text(self, outcome: PeerOutcome) -> str:
        if outcome is PeerOutcome.ANSWERED and self.answer:
            return "\n".join(self.answer)
        return "\n".join(self.status)

    def _take_task(self, task: Task) -> None:
        self.task_id = task.id
        self.state = task.status.state
        if task.artifacts:
            self.answer = [part.text for artifact in task.artifacts for part in artifact.parts]
        if task.status.HasField("message"):
            self.status = [part.text for part in task.status.message.parts]


def _progress(metadata) -> Progress | None:
    fields = json_format.MessageToDict(metadata) if metadata else {}
    raw = fields.get(PROGRESS_KEY)
    if isinstance(raw, str):
        return Progress.from_json(raw)
    return Progress.from_dict(raw) if isinstance(raw, dict) else None
