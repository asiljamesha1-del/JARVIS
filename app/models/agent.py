"""API and persistence models for registered agents and execution runs."""

from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AgentRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentExecutionStage(str, Enum):
    REQUEST_RECEIVED = "request_received"
    INTENT_ANALYSIS = "intent_analysis"
    PLAN_GENERATION = "plan_generation"
    AGENT_SELECTION = "agent_selection"
    PERMISSION_CHECK = "permission_check"
    EXECUTION = "execution"
    RESULT_VALIDATION = "result_validation"
    COMPLETED = "completed"
    FAILED = "failed"
    AWAITING_APPROVAL = "awaiting_approval"
    CANCELLED = "cancelled"


class ApprovalStatus(str, Enum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AgentPlanStepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentPlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(min_length=1, max_length=32)
    agent_id: str = Field(min_length=1, max_length=64)
    request: str = Field(min_length=1, max_length=12_000)
    depends_on: list[str] = Field(default_factory=list, max_length=8)
    status: AgentPlanStepStatus = AgentPlanStepStatus.PENDING
    result: str | None = Field(default=None, max_length=4_000)

    @field_validator("request")
    @classmethod
    def reject_blank_request(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("request must contain non-whitespace characters")
        return normalized

    @field_validator("depends_on")
    @classmethod
    def reject_duplicate_dependencies(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("step dependencies must be unique")
        return value

    @model_validator(mode="after")
    def reject_self_dependency(self) -> "AgentPlanStep":
        if self.step_id in self.depends_on:
            raise ValueError("a plan step cannot depend on itself")
        return self


class AgentDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    capabilities: list[str] = Field(min_length=1, max_length=32)
    input_schema: dict[str, object]
    output_schema: dict[str, object]
    permission_requirements: list[str] = Field(default_factory=list, max_length=16)
    available: bool = True


class AgentRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    session_id: UUID
    request: str = Field(min_length=1, max_length=12_000)
    selected_agent_id: str | None = Field(default=None, max_length=64)
    execution_plan: list[AgentPlanStep] = Field(default_factory=list, max_length=8)
    route_data: dict[str, object] | None = None
    status: AgentRunStatus
    stage: AgentExecutionStage
    approval_status: ApprovalStatus = ApprovalStatus.NOT_REQUIRED
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime
    result: str | None = Field(default=None, max_length=12_000)
    error_info: dict[str, str] | None = None


class AgentExecuteRequest(BaseModel):
    request: str = Field(min_length=1, max_length=12_000)
    session_id: UUID | None = None

    @field_validator("request")
    @classmethod
    def reject_blank_request(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("request must contain non-whitespace characters")
        return normalized


class AgentApprovalRequest(BaseModel):
    approved: Literal[True]


