from pydantic import BaseModel

from agent_runtime.domain.agent.activity import Activity


class DelegationSchema(BaseModel):
    to: str
    count: int


class ActivitySchema(BaseModel):
    turns: int
    delegations: list[DelegationSchema]

    @classmethod
    def from_domain(cls, activity: Activity) -> ActivitySchema:
        return cls(
            turns=activity.turns,
            delegations=[
                DelegationSchema(to=delegation.peer, count=delegation.tasks)
                for delegation in activity.active_delegations
            ],
        )
