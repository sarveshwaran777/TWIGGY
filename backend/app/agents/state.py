from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ToolTraceItem:
    agent: str
    tool: str
    status: str
    input_summary: dict[str, Any]
    output_summary: dict[str, Any]
    latency_ms: int


@dataclass
class AgentExecutionState:
    session_id: str
    user_id: str
    message: str
    ablation_mode: str = "full"  # E1_basic | E2_safety | E3_intel | full
    intent: dict[str, Any] = field(default_factory=dict)
    tool_traces: list[ToolTraceItem] = field(default_factory=list)
    recommendations: list[dict[str, Any]] = field(default_factory=list)
    fallback_alternatives: list[dict[str, Any]] = field(default_factory=list)
    substitutions: Optional[dict[str, Any]] = None
    optimization: Optional[dict[str, Any]] = None
    trust_alerts: list[dict[str, Any]] = field(default_factory=list)
    safety_decisions: list[dict[str, Any]] = field(default_factory=list)
    clarifying_question: Optional[str] = None
    cart: Optional[dict[str, Any]] = None
    order_preview: Optional[dict[str, Any]] = None
    placed_order: Optional[dict[str, Any]] = None
    recovery: Optional[dict[str, Any]] = None
    blocked_reason: Optional[str] = None
    requires_high_value_ack: bool = False
    language: str = "en"
    assistant_reply: str = ""
    voice_summary: str = ""
    safety_disclosures: list[str] = field(default_factory=list)
    llm_meta: dict[str, Any] = field(default_factory=dict)

    def add_trace(
        self,
        agent: str,
        tool: str,
        status: str,
        input_summary: dict[str, Any],
        output_summary: dict[str, Any],
        latency_ms: int,
    ) -> None:
        self.tool_traces.append(
            ToolTraceItem(
                agent=agent,
                tool=tool,
                status=status,
                input_summary=input_summary,
                output_summary=output_summary,
                latency_ms=latency_ms,
            )
        )
