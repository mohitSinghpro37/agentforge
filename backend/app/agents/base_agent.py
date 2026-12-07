"""Agent execution loop implemented as a LangGraph state machine.

    call_model ──► parse ──► apply_actions ──► (continue? ──► call_model) ──► END
         ▲            │
         └─ repair ◄──┘ (invalid JSON, bounded)

Guards evaluated before every model call: cancellation, iteration limit,
wall-clock timeout, task and project token budgets. Provider errors are
surfaced as failures; nothing is ever fabricated.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.actions import ActionApplier, ApplyReport
from app.agents.agent_factory import EffectiveAgentConfig, build_agent_provider
from app.agents.prompts import build_followup_prompt, build_system_prompt, build_user_prompt
from app.agents.protocol import AgentResult, parse_agent_response
from app.core.events import event_bus
from app.core.security import redact
from app.llm.base_provider import ChatMessage, LLMRequest, ProviderError
from app.models.base import utcnow
from app.models.execution import AgentExecution, UsageRecord
from app.models.project import Project
from app.models.provider import ModelConfiguration
from app.models.task import Task

logger = logging.getLogger(__name__)


class ExecutionCancelled(Exception):
    pass


class BudgetExceeded(Exception):
    pass


@dataclass
class RunOutcome:
    result: AgentResult | None
    report: ApplyReport = field(default_factory=ApplyReport)
    error: str | None = None
    error_kind: str | None = None  # provider_unavailable / provider_error / parse / budget / timeout / cancelled
    retryable: bool = False


class GraphState(TypedDict, total=False):
    messages: list[ChatMessage]
    iteration: int
    repairs: int
    response_text: str
    result: AgentResult | None
    route: str


def log_execution(db: Session, execution: AgentExecution, message: str, level: str = "info", **extra: Any) -> None:
    entry = {"ts": utcnow().isoformat(), "level": level, "message": redact(message)[:4000], **extra}
    execution.logs = [*(execution.logs or []), entry][-300:]
    db.commit()
    event_bus.publish("execution.log", {"execution_id": execution.id, "task_id": execution.task_id,
                                        "agent_name": execution.agent_name, **entry}, execution.project_id)


def estimate_cost(db: Session, provider_id: str, model: str, input_tokens: int, output_tokens: int) -> float | None:
    mc = db.scalars(select(ModelConfiguration).where(
        ModelConfiguration.provider_id == provider_id, ModelConfiguration.model_name == model)).first()
    if not mc or mc.input_price_per_mtok is None or mc.output_price_per_mtok is None:
        return None
    return round(input_tokens / 1e6 * mc.input_price_per_mtok + output_tokens / 1e6 * mc.output_price_per_mtok, 6)


class AgentRunner:
    def __init__(
        self,
        db: Session,
        *,
        project: Project,
        task: Task | None,
        cfg: EffectiveAgentConfig,
        execution: AgentExecution,
        kind: str,
        context: dict[str, Any],
        apply_actions: bool = True,
    ) -> None:
        self.db = db
        self.project = project
        self.task = task
        self.cfg = cfg
        self.execution = execution
        self.kind = kind
        self.context = context
        self.apply_actions = apply_actions
        settings = project.settings or {}
        self.max_iterations = max(1, int(settings.get("max_iterations", 4)))
        self.timeout = int(settings.get("execution_timeout_seconds", 900))
        self.task_budget = int(settings.get("task_token_budget", 200_000))
        self.project_budget = int(settings.get("project_token_budget", 3_000_000))
        self.started = time.monotonic()
        self.applier = ActionApplier(db, project, task, cfg.agent, execution)
        self.provider = None

    # -- guards ----------------------------------------------------------------
    def _check_guards(self, iteration: int) -> None:
        self.db.refresh(self.execution, attribute_names=["cancel_requested"])
        if self.execution.cancel_requested:
            raise ExecutionCancelled("Execution cancelled")
        if iteration >= self.max_iterations:
            raise BudgetExceeded(f"Maximum iterations ({self.max_iterations}) reached")
        if time.monotonic() - self.started > self.timeout:
            raise TimeoutError(f"Execution exceeded {self.timeout}s")
        if self.task is not None and self.task.tokens_used >= self.task_budget:
            raise BudgetExceeded(f"Task token budget exhausted ({self.task.tokens_used}/{self.task_budget})")
        used = self.db.scalar(select(func.coalesce(func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens), 0))
                              .where(UsageRecord.project_id == self.project.id)) or 0
        if used >= self.project_budget:
            raise BudgetExceeded(f"Project token budget exhausted ({used}/{self.project_budget})")

    # -- graph nodes -------------------------------------------------------------
    def _call_model(self, state: GraphState) -> GraphState:
        iteration = state.get("iteration", 0)
        self._check_guards(iteration)
        remaining = self.timeout - (time.monotonic() - self.started)
        req = LLMRequest(
            model=self.cfg.model,
            system=build_system_prompt(self.cfg.system_prompt, self.cfg.agent.name, self.cfg.agent.permissions or {}),
            messages=state["messages"],
            temperature=self.cfg.temperature,
            max_tokens=self.cfg.max_tokens,
            timeout_seconds=max(30, int(min(remaining, 1800))),
            json_mode=True,
            metadata={"workspace": self.project.workspace_path, "execution_id": self.execution.id},
        )
        log_execution(self.db, self.execution, f"Calling {self.cfg.provider_row.name} / {self.cfg.model} (iteration {iteration + 1})")
        t0 = time.monotonic()
        response = self.provider.complete(req)  # type: ignore[union-attr]
        usage = response.usage
        cost = response.provider_cost_usd
        cost_is_estimate = cost is None
        if cost is None and usage.reported:
            cost = estimate_cost(self.db, self.cfg.provider_row.id, self.cfg.model, usage.input_tokens, usage.output_tokens)
        self.db.add(UsageRecord(
            project_id=self.project.id, agent_id=self.cfg.agent.id, execution_id=self.execution.id,
            provider_type=self.cfg.provider_row.provider_type, model_name=self.cfg.model,
            input_tokens=usage.input_tokens, output_tokens=usage.output_tokens, usage_reported=usage.reported,
            cost=cost, cost_is_estimate=cost_is_estimate,
        ))
        self.execution.input_tokens += usage.input_tokens
        self.execution.output_tokens += usage.output_tokens
        if cost is not None:
            self.execution.estimated_cost = round((self.execution.estimated_cost or 0) + cost, 6)
            self.execution.cost_is_estimate = cost_is_estimate
        self.execution.iterations = iteration + 1
        if self.task is not None:
            self.task.tokens_used += usage.total
        self.execution.output = response.text
        log_execution(
            self.db, self.execution,
            f"Model responded in {time.monotonic() - t0:.1f}s ({usage.input_tokens} in / {usage.output_tokens} out tokens"
            f"{'' if usage.reported else ', approximate – provider did not report usage'})",
        )
        return {"response_text": response.text, "iteration": iteration + 1,
                "messages": [*state["messages"], ChatMessage("assistant", response.text)]}

    def _parse(self, state: GraphState) -> GraphState:
        outcome = parse_agent_response(state.get("response_text", ""))
        if outcome.result is None:
            repairs = state.get("repairs", 0)
            log_execution(self.db, self.execution, f"Could not parse response: {outcome.error}", "warning")
            if repairs < 1 and state.get("iteration", 0) < self.max_iterations:
                msg = ChatMessage("user", f"Your reply was not valid: {outcome.error}. Reply again with ONE valid JSON object only.")
                return {"result": None, "repairs": repairs + 1, "route": "repair", "messages": [*state["messages"], msg]}
            raise ValueError(f"Agent response could not be parsed: {outcome.error}")
        for r in outcome.rejected_actions:
            self.applier.report.problems.append(f"invalid action rejected: {r}")
        return {"result": outcome.result, "route": "apply"}

    def _apply(self, state: GraphState) -> GraphState:
        result = state["result"]
        assert result is not None
        self.execution.parsed_output = result.model_dump()
        if self.apply_actions and result.actions:
            before = len(self.applier.report.tool_results)
            self.applier.apply_all(result.actions)
            new_results = self.applier.report.tool_results[before:]
            log_execution(self.db, self.execution, f"Applied {len(new_results)} action(s); "
                          f"{len(self.applier.report.problems)} problem(s) so far",
                          actions=[{k: v for k, v in r.items() if k != "content"} for r in new_results][:30])
        elif result.actions and not self.apply_actions:
            self.applier.report.problems.append("actions ignored: this execution is read-only")
        self.db.commit()
        if result.status == "continue" and state.get("iteration", 0) < self.max_iterations:
            follow = build_followup_prompt(self.applier.report.tool_results[-20:], self.applier.report.problems[-10:])
            return {"route": "continue", "messages": [*state["messages"], ChatMessage("user", follow)]}
        return {"route": "end"}

    def _graph(self):  # type: ignore[no-untyped-def]
        g = StateGraph(GraphState)
        g.add_node("call_model", self._call_model)
        g.add_node("parse", self._parse)
        g.add_node("apply_actions", self._apply)
        g.set_entry_point("call_model")
        g.add_edge("call_model", "parse")
        g.add_conditional_edges("parse", lambda s: s["route"], {"repair": "call_model", "apply": "apply_actions"})
        g.add_conditional_edges("apply_actions", lambda s: s["route"], {"continue": "call_model", "end": END})
        return g.compile()

    # -- entry point -------------------------------------------------------------
    def run(self) -> RunOutcome:
        try:
            self.provider = build_agent_provider(self.cfg)
        except ProviderError as exc:
            return RunOutcome(None, self.applier.report, str(exc), "provider_unavailable")
        initial: GraphState = {
            "messages": [ChatMessage("user", build_user_prompt(self.kind, self.context))],
            "iteration": 0, "repairs": 0,
        }
        try:
            final = self._graph().invoke(initial, {"recursion_limit": self.max_iterations * 3 + 5})
        except ExecutionCancelled as exc:
            return RunOutcome(None, self.applier.report, str(exc), "cancelled")
        except BudgetExceeded as exc:
            return RunOutcome(None, self.applier.report, str(exc), "budget")
        except TimeoutError as exc:
            return RunOutcome(None, self.applier.report, str(exc), "timeout")
        except ProviderError as exc:
            kind = "provider_unavailable" if type(exc).__name__ in ("ProviderUnavailableError", "ProviderAuthError") else "provider_error"
            return RunOutcome(None, self.applier.report, redact(str(exc)), kind, retryable=exc.retryable)
        except ValueError as exc:
            return RunOutcome(None, self.applier.report, str(exc), "parse", retryable=True)
        return RunOutcome(final.get("result"), self.applier.report)
