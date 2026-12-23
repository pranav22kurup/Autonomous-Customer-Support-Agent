import time
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from app.core.logging import get_logger, redact_sensitive_data
from app.models.agent import AgentExecutionLog
from app.models.enums import AgentActionType, ExecutionStatus
from app.repositories.agent_repo import AgentRepository
from app.tools.base import ToolContext, ToolDefinition
from app.tools.registry import TOOL_REGISTRY

logger = get_logger(__name__)


@dataclass
class ToolExecutionResult:
    tool_name: str
    status: ExecutionStatus
    output: dict[str, Any]
    error_message: str | None = None
    duration_ms: int = 0


class ToolExecutor:
    """
    Safely validates, executes, logs, and isolates errors for predefined agent tools.
    No arbitrary SQL or dynamic code execution is ever permitted.
    """

    def __init__(self, registry: dict[str, ToolDefinition] | None = None):
        self.registry = registry or TOOL_REGISTRY

    def execute(
        self,
        *,
        tool_name: str,
        raw_arguments: dict[str, Any] | Any,
        ctx: ToolContext,
        step_number: int,
    ) -> ToolExecutionResult:
        start = time.perf_counter()
        agent_repo = AgentRepository(ctx.db)
        ctx.step_number = step_number
        safe_input = redact_sensitive_data(raw_arguments) if isinstance(raw_arguments, dict) else {"raw": str(raw_arguments)}

        tool = self.registry.get(tool_name)
        if tool is None:
            duration_ms = int((time.perf_counter() - start) * 1000)
            err = f"Unknown or disallowed tool '{tool_name}'."
            output = {"ok": False, "status": "DISALLOWED_TOOL", "error": err}
            agent_repo.add_log(
                AgentExecutionLog(
                    agent_run_id=ctx.agent_run_id,
                    step_number=step_number,
                    action_type=AgentActionType.SECURITY_EVENT,
                    tool_name=tool_name,
                    input_data=safe_input,
                    output_data=output,
                    execution_status=ExecutionStatus.REJECTED,
                    error_message=err,
                    tokens_used=0,
                    execution_time_ms=duration_ms,
                )
            )
            ctx.db.commit()
            return ToolExecutionResult(tool_name, ExecutionStatus.REJECTED, output, err, duration_ms)

        if not isinstance(raw_arguments, dict):
            duration_ms = int((time.perf_counter() - start) * 1000)
            err = f"Malformed arguments for tool '{tool_name}': expected JSON object."
            output = {"ok": False, "status": "INVALID_ARGUMENTS", "error": err}
            agent_repo.add_log(
                AgentExecutionLog(
                    agent_run_id=ctx.agent_run_id,
                    step_number=step_number,
                    action_type=AgentActionType.TOOL_CALL,
                    tool_name=tool_name,
                    input_data=safe_input,
                    output_data=output,
                    execution_status=ExecutionStatus.FAILED,
                    error_message=err,
                    tokens_used=0,
                    execution_time_ms=duration_ms,
                )
            )
            ctx.db.commit()
            return ToolExecutionResult(tool_name, ExecutionStatus.FAILED, output, err, duration_ms)

        try:
            validated_args = tool.input_schema.model_validate(raw_arguments)
        except PydanticValidationError as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            err = f"Invalid arguments for tool '{tool_name}': {exc.error_count()} validation error(s)."
            output = {
                "ok": False,
                "status": "INVALID_ARGUMENTS",
                "error": err,
                "validation_errors": [
                    {"loc": list(e.get("loc", ())), "msg": e.get("msg", "")}
                    for e in exc.errors()
                ],
            }
            agent_repo.add_log(
                AgentExecutionLog(
                    agent_run_id=ctx.agent_run_id,
                    step_number=step_number,
                    action_type=AgentActionType.TOOL_CALL,
                    tool_name=tool_name,
                    input_data=safe_input,
                    output_data=output,
                    execution_status=ExecutionStatus.FAILED,
                    error_message=err,
                    tokens_used=0,
                    execution_time_ms=duration_ms,
                )
            )
            ctx.db.commit()
            return ToolExecutionResult(tool_name, ExecutionStatus.FAILED, output, err, duration_ms)

        events_before = len(ctx.security_events)
        try:
            result_model = tool.handler(validated_args, ctx)
            if not isinstance(result_model, tool.output_schema):
                result_model = tool.output_schema.model_validate(result_model)
            output = redact_sensitive_data(result_model.model_dump(mode="json"))
            duration_ms = int((time.perf_counter() - start) * 1000)

            if output.get("status") == "REQUIRES_APPROVAL":
                exec_status = ExecutionStatus.PAUSED
            elif output.get("ok"):
                exec_status = ExecutionStatus.SUCCESS
            else:
                exec_status = ExecutionStatus.REJECTED

            agent_repo.add_log(
                AgentExecutionLog(
                    agent_run_id=ctx.agent_run_id,
                    step_number=step_number,
                    action_type=AgentActionType.TOOL_CALL,
                    tool_name=tool_name,
                    input_data=safe_input,
                    output_data=output,
                    execution_status=exec_status,
                    error_message=output.get("error") or (output.get("message") if not output.get("ok") else None),
                    tokens_used=0,
                    execution_time_ms=duration_ms,
                )
            )

            # Log any security violations captured inside the tool handler
            for event in ctx.security_events[events_before:]:
                agent_repo.add_log(
                    AgentExecutionLog(
                        agent_run_id=ctx.agent_run_id,
                        step_number=step_number,
                        action_type=AgentActionType.SECURITY_EVENT,
                        tool_name=tool_name,
                        input_data=safe_input,
                        output_data=redact_sensitive_data(event),
                        execution_status=ExecutionStatus.REJECTED,
                        error_message=str(event.get("event")),
                        tokens_used=0,
                        execution_time_ms=0,
                    )
                )

            ctx.db.commit()
            return ToolExecutionResult(
                tool_name=tool_name,
                status=exec_status,
                output=output,
                error_message=None if output.get("ok") else (output.get("error") or output.get("message")),
                duration_ms=duration_ms,
            )
        except Exception as exc:
            ctx.db.rollback()
            duration_ms = int((time.perf_counter() - start) * 1000)
            err = f"Tool execution error in '{tool_name}': {type(exc).__name__}: {exc}"
            logger.error("tool_execution_error", tool=tool_name, error=str(exc), run_id=ctx.agent_run_id)
            output = {"ok": False, "status": "TOOL_ERROR", "error": err}
            agent_repo.add_log(
                AgentExecutionLog(
                    agent_run_id=ctx.agent_run_id,
                    step_number=step_number,
                    action_type=AgentActionType.ERROR,
                    tool_name=tool_name,
                    input_data=safe_input,
                    output_data=output,
                    execution_status=ExecutionStatus.FAILED,
                    error_message=err,
                    tokens_used=0,
                    execution_time_ms=duration_ms,
                )
            )
            ctx.db.commit()
            return ToolExecutionResult(tool_name, ExecutionStatus.FAILED, output, err, duration_ms)
