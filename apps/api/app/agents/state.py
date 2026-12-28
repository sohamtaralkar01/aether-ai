import json
import re
from typing import Any, Literal, TypedDict
from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    step_id: int
    title: str
    instruction: str


class ExecutionPlan(BaseModel):
    objective: str
    steps: list[PlanStep] = Field(min_length=1, max_length=4)


class AnalysisResult(BaseModel):
    strengths: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    summary: str


class CritiqueResult(BaseModel):
    approved: bool = True
    score: int = Field(default=8, ge=1, le=10)
    feedback: str = ""
    revision_instruction: str = ""


class StepOutput(TypedDict):
    step_id: int
    title: str
    output: str


class AgentState(TypedDict, total=False):
    task_id: str
    user_id: str
    goal: str
    model: str
    max_iterations: int
    iterations: int
    revisions: int
    max_revisions: int
    deadline_monotonic: float
    plan: list[dict[str, Any]]
    current_step_index: int
    step_outputs: list[StepOutput]
    tool_sources: list[dict[str, Any]]
    tool_calls_used: int
    max_tool_calls: int
    analysis: dict[str, Any]
    critique: dict[str, Any]
    revision_note: str
    final_answer: str
    status: Literal["running", "completed", "failed", "budget_exceeded"]
    next_node: str
    prompt_tokens: int
    completion_tokens: int
    seq: int


def extract_json_object(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None
