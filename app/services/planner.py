"""Bounded local-Ollama plan generation for registered agents."""

import json

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.core.config import Settings
from app.models.agent import AgentDescriptor, AgentPlanStep


class PlanGenerationError(Exception):
    """Raised when a safe, valid agent plan cannot be generated."""


class _PlanStepDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1, max_length=64)
    request: str = Field(min_length=1, max_length=4_000)
    depends_on: list[int] = Field(default_factory=list, max_length=8)

    @field_validator("request")
    @classmethod
    def reject_blank_request(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("step request must not be blank")
        return normalized

    @field_validator("depends_on")
    @classmethod
    def reject_duplicate_dependencies(cls, value: list[int]) -> list[int]:
        if any(index < 0 for index in value):
            raise ValueError("step dependencies must be non-negative")
        if len(set(value)) != len(value):
            raise ValueError("step dependencies must be unique")
        return value


class _PlanDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[_PlanStepDraft] = Field(min_length=2, max_length=8)


def is_multi_step_request(request: str) -> bool:
    """Conservatively identify common explicit sequencing phrases."""
    lowered = request.casefold()
    markers = (
        "first",
        "then",
        "after that",
        "afterwards",
        "and then",
        "finally",
        "முதலில்",
        "பிறகு",
        "அதன் பிறகு",
        "पहले",
        "फिर",
        "उसके बाद",
        "پہلے",
        "پھر",
        "اس کے بعد",
    )
    return sum(marker in lowered for marker in markers) > 0


async def generate_agent_plan(
    request: str,
    *,
    agents: list[AgentDescriptor],
    settings: Settings,
) -> list[AgentPlanStep]:
    allowed_agents = [
        {
            "agent_id": agent.agent_id,
            "name": agent.name,
            "description": agent.description,
            "capabilities": agent.capabilities,
        }
        for agent in agents
        if agent.available and agent.agent_id != "planning"
    ]
    if not allowed_agents:
        raise PlanGenerationError("No execution agents are available")

    prompt = (
        "Create a small execution plan for the user's request. Return JSON only "
        "with this shape: "
        '{"steps":[{"agent_id":"registered id","request":"one bounded step",'
        '"depends_on":[0]}]}. Use 2 to 8 steps, zero-based dependency indexes, '
        "and only dependencies on earlier steps. Use only the listed agents. "
        "Do not include code, SQL, shell commands, credentials, or tools beyond "
        "the listed capabilities. Keep every step narrowly grounded in the "
        "user request. If the request cannot be decomposed safely, return an "
        "invalid/empty plan rather than inventing actions.\n\n"
        f"Registered agents: {json.dumps(allowed_agents, ensure_ascii=False)}"
    )
    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": request},
        ],
        "format": "json",
        "stream": False,
        "options": {"temperature": 0},
    }

    try:
        async with httpx.AsyncClient(
            timeout=settings.ollama_timeout_seconds
        ) as client:
            response = await client.post(settings.ollama_url, json=payload)
            response.raise_for_status()
    except (httpx.RequestError, httpx.HTTPStatusError) as exc:
        raise PlanGenerationError("The local planning model is unavailable") from exc

    try:
        response_data = response.json()
        content = response_data["message"]["content"]
        if not isinstance(content, str):
            raise TypeError("Ollama planning response must contain text")
        draft = _PlanDraft.model_validate(json.loads(content))
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        raise PlanGenerationError("The planning model returned an invalid plan") from exc

    known_agents = {agent["agent_id"] for agent in allowed_agents}
    steps: list[AgentPlanStep] = []
    for index, item in enumerate(draft.steps):
        if item.agent_id not in known_agents:
            raise PlanGenerationError("The plan selected an unregistered agent")
        if any(dependency >= index for dependency in item.depends_on):
            raise PlanGenerationError(
                "Plan dependencies must point to an earlier step"
            )
        steps.append(
            AgentPlanStep(
                step_id=f"step-{index + 1}",
                agent_id=item.agent_id,
                request=item.request,
                depends_on=[
                    f"step-{dependency + 1}" for dependency in item.depends_on
                ],
            )
        )
    return steps
