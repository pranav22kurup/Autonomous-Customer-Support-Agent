from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel
from sqlalchemy.orm import Session


@dataclass
class ToolContext:
    """
    Immutable authorization context supplied by the backend runtime.
    Never constructed from LLM tool arguments or untrusted customer text.
    """

    db: Session
    ticket_id: str
    agent_run_id: str
    authenticated_customer_id: str
    step_number: int = 0
    paused_for_approval_id: str | None = None
    escalated: bool = False
    replied_to_customer: bool = False
    security_events: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    handler: Callable[[BaseModel, ToolContext], BaseModel]

    def json_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.input_schema.model_json_schema(),
        }
