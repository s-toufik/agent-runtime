from agent_runtime.domain.tool.tool_call import ToolCall
from agent_runtime.domain.tool.tool_result import ToolResult
from agent_runtime.domain.turn.draft import Draft
from agent_runtime.domain.turn.intent import Intent
from agent_runtime.domain.turn.model_choice import ModelChoice
from agent_runtime.domain.turn.plan import Plan, PlannedStep
from agent_runtime.domain.turn.turn import Turn
from agent_runtime.domain.turn.turn_settings import TurnSettings
from agent_runtime.domain.turn.understanding import Understanding
from agent_runtime.domain.turn.verdict import Verdict, VerdictAction


def turn(
    intent: Intent | None = Intent.DIRECT,
    max_steps: int = 5,
    max_retries: int = 2,
    plan: Plan | None = None,
) -> Turn:
    created = Turn(
        request="msg",
        model=ModelChoice("m"),
        settings=TurnSettings(max_steps=max_steps, max_retries=max_retries),
    )
    if intent is not None:
        created.understood(Understanding(intent=intent, query="the query"))
    if plan is not None:
        created.execute(plan)
    return created


def answer(text: str = "the answer") -> Draft:
    return Draft(text=text)


def calling(*names: str) -> Draft:
    return Draft(
        text="", tool_calls=tuple(ToolCall(id=f"c{i}", name=n) for i, n in enumerate(names))
    )


def result(name: str = "echo", output: str = "ok", call_id: str = "c0") -> ToolResult:
    return ToolResult(call_id=call_id, tool_name=name, output=output)


def failure(name: str = "echo", error: str = "boom", call_id: str = "c0") -> ToolResult:
    return ToolResult.failure(call_id, name, error)


def retry(critique: str = "too short") -> Verdict:
    return Verdict(VerdictAction.RETRY, critique)


def accept() -> Verdict:
    return Verdict.accept()


PLAN = Plan(
    task="count the rows", steps=(PlannedStep("count", "echo"),), expected_result="A count."
)

REPORT = Plan(
    task="report",
    steps=(PlannedStep("count", "echo"), PlannedStep("write", "file_writer")),
    expected_result="A report.",
)


def stopped_after_the_count() -> Turn:
    stopped = turn(Intent.PLAN_APPROVAL, plan=REPORT)
    stopped.drafted(calling("echo"))
    stopped.observed([result()])
    return stopped


def cut_off_after_every_step() -> Turn:
    cut_off = turn(Intent.PLAN_APPROVAL, max_steps=2, plan=PLAN)
    cut_off.drafted(calling("echo"))
    cut_off.observed([result()])
    cut_off.drafted(calling("echo"))
    return cut_off
