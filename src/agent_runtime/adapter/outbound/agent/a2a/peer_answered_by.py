from pycraftcore.a2a import A2aUpdate

from agent_runtime.domain.a2a.turn_report import ANSWERED_BY_KEY


def peer_answered_by(update: A2aUpdate) -> tuple[str, ...]:
    raw = update.metadata.get(ANSWERED_BY_KEY)
    if not isinstance(raw, str):
        return ()
    return tuple(model.strip() for model in raw.split(",") if model.strip())
