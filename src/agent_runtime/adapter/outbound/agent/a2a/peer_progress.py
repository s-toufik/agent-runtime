from pycraftcore.a2a import A2aUpdate

from agent_runtime.domain.event.progress import PROGRESS_KEY, Progress


def peer_progress(update: A2aUpdate) -> Progress | None:
    raw = update.metadata.get(PROGRESS_KEY)
    if isinstance(raw, str):
        return Progress.from_json(raw)
    return Progress.from_dict(raw) if isinstance(raw, dict) else None
