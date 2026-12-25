from typing import Literal

from pydantic import BaseModel, Field, model_validator

TaskTier = Literal["short", "medium", "long"]
RunMode = Literal["baseline", "meko"]
AgentRole = Literal["Research", "Analysis", "Execution", "Verification"]

REQUIRED_AGENT_ROLES: tuple[AgentRole, ...] = (
    "Research",
    "Analysis",
    "Execution",
    "Verification",
)


class AgentHandoff(BaseModel):
    """Structured handoff instruction for a single agent stage."""

    stage: int = Field(ge=1, description="1-indexed handoff stage order.")
    agent: AgentRole = Field(description="Target agent role for this handoff.")
    instruction: str = Field(min_length=1, description="Explicit instruction for the agent.")
    context_updates: list[str] = Field(
        default_factory=list,
        description="Additional facts, spec updates, or distractor context introduced at this stage.",
    )


class BenchmarkTask(BaseModel):
    """Definition of a single Software Engineering Intelligence benchmark task."""

    id: str = Field(min_length=1)
    tier: TaskTier
    title: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    initial_brief: str = Field(min_length=1)
    handoffs: list[AgentHandoff] = Field(min_length=4)
    expected_facts: list[str] = Field(min_length=1)
    forbidden_claims: list[str] = Field(default_factory=list)
    max_latency_budget_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def _validate_handoffs(self) -> "BenchmarkTask":
        roles_present = {h.agent for h in self.handoffs}
        missing_roles = [r for r in REQUIRED_AGENT_ROLES if r not in roles_present]
        if missing_roles:
            raise ValueError(
                f"Task '{self.id}' is missing required agent handoffs: {missing_roles}"
            )
        stages = [h.stage for h in self.handoffs]
        if stages != sorted(stages) or len(set(stages)) != len(stages):
            raise ValueError(
                f"Task '{self.id}' handoff stages must be strictly increasing and unique."
            )
        return self


class EvaluationResult(BaseModel):
    """Deterministic evaluation result for a candidate task output."""

    task_id: str = Field(min_length=1)
    assertions_passed: int = Field(ge=0)
    assertions_total: int = Field(ge=0)
    expected_facts_passed: int = Field(ge=0)
    expected_facts_total: int = Field(ge=0)
    forbidden_claims_detected: list[str] = Field(default_factory=list)
    missing_facts: list[str] = Field(default_factory=list)
    passed: bool
    failure_reasons: list[str] = Field(default_factory=list)


class RunMetrics(BaseModel):
    """Execution and evaluation metrics for a single benchmark run."""

    task_id: str = Field(min_length=1)
    mode: RunMode
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    latency_ms: float = Field(ge=0.0)
    gemini_latency_ms: float = Field(default=0.0, ge=0.0)
    meko_latency_ms: float = Field(default=0.0, ge=0.0)
    total_wall_clock_ms: float = Field(default=0.0, ge=0.0)
    meko_calls: int = Field(ge=0)
    assertions_passed: int = Field(ge=0)
    assertions_total: int = Field(ge=0)
    passed: bool
    failure_reasons: list[str] = Field(default_factory=list)
