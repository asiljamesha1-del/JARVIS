"""Mocked Ollama planner validation tests."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx

from app.core.config import Settings
from app.models.agent import AgentDescriptor
from app.services.planner import (
    PlanGenerationError,
    generate_agent_plan,
    is_multi_step_request,
)


class AgentPlannerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            database_path=Path("planner.sqlite3"),
            ollama_url="http://ollama.test/api/chat",
            ollama_model="qwen3:1.7b",
            ollama_timeout_seconds=5,
            history_limit=20,
            history_char_limit=16_000,
            timezone_name="Asia/Kolkata",
        )
        self.agents = [
            AgentDescriptor(
                agent_id="conversation",
                name="Conversation Agent",
                description="Conversation",
                capabilities=["intent:none"],
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
            AgentDescriptor(
                agent_id="task",
                name="Task Agent",
                description="Task operations",
                capabilities=["intent:create_task"],
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            ),
        ]

    async def test_valid_plan_is_bounded_and_dependencies_are_normalized(self) -> None:
        response_body = {
            "message": {
                "content": json.dumps(
                    {
                        "steps": [
                            {
                                "agent_id": "task",
                                "request": "Create a task called Study.",
                                "depends_on": [],
                            },
                            {
                                "agent_id": "conversation",
                                "request": "Explain a simple study schedule.",
                                "depends_on": [0],
                            },
                        ]
                    }
                )
            }
        }
        captured: dict[str, object] = {}

        def responder(request: httpx.Request) -> httpx.Response:
            captured.update(json.loads(request.content))
            return httpx.Response(200, json=response_body)

        transport = httpx.MockTransport(responder)
        real_async_client = httpx.AsyncClient

        def mock_client(**kwargs: object) -> httpx.AsyncClient:
            return real_async_client(transport=transport, **kwargs)

        with patch(
            "app.services.planner.httpx.AsyncClient",
            side_effect=mock_client,
        ):
            steps = await generate_agent_plan(
                "First create a task, then explain a schedule.",
                agents=self.agents,
                settings=self.settings,
            )

        self.assertEqual([step.step_id for step in steps], ["step-1", "step-2"])
        self.assertEqual(steps[1].depends_on, ["step-1"])
        self.assertEqual(captured["model"], "qwen3:1.7b")
        self.assertNotIn(
            '"agent_id": "shell"',
            captured["messages"][0]["content"],
        )

    async def test_unregistered_agent_is_rejected(self) -> None:
        response_body = {
            "message": {
                "content": json.dumps(
                    {
                        "steps": [
                            {"agent_id": "task", "request": "Create it."},
                            {"agent_id": "shell", "request": "Run command."},
                        ]
                    }
                )
            }
        }
        transport = httpx.MockTransport(
            lambda _request: httpx.Response(200, json=response_body)
        )
        real_async_client = httpx.AsyncClient

        with patch(
            "app.services.planner.httpx.AsyncClient",
            side_effect=lambda **kwargs: real_async_client(
                transport=transport, **kwargs
            ),
        ):
            with self.assertRaises(PlanGenerationError):
                await generate_agent_plan(
                    "First do one thing, then another.",
                    agents=self.agents,
                    settings=self.settings,
                )

    async def test_future_dependency_is_rejected(self) -> None:
        response_body = {
            "message": {
                "content": json.dumps(
                    {
                        "steps": [
                            {
                                "agent_id": "task",
                                "request": "Create it.",
                                "depends_on": [1],
                            },
                            {
                                "agent_id": "task",
                                "request": "Update it.",
                                "depends_on": [0],
                            },
                        ]
                    }
                )
            }
        }
        transport = httpx.MockTransport(
            lambda _request: httpx.Response(200, json=response_body)
        )
        real_async_client = httpx.AsyncClient

        with patch(
            "app.services.planner.httpx.AsyncClient",
            side_effect=lambda **kwargs: real_async_client(
                transport=transport, **kwargs
            ),
        ):
            with self.assertRaises(PlanGenerationError):
                await generate_agent_plan(
                    "First create, then update.",
                    agents=self.agents,
                    settings=self.settings,
                )

    async def test_unavailable_ollama_is_reported(self) -> None:
        def fail_request(_request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("local model offline")

        transport = httpx.MockTransport(fail_request)
        real_async_client = httpx.AsyncClient

        with patch(
            "app.services.planner.httpx.AsyncClient",
            side_effect=lambda **kwargs: real_async_client(
                transport=transport, **kwargs
            ),
        ):
            with self.assertRaises(PlanGenerationError):
                await generate_agent_plan(
                    "First create, then update.",
                    agents=self.agents,
                    settings=self.settings,
                )

    def test_multilingual_sequence_markers_are_recognized(self) -> None:
        self.assertTrue(is_multi_step_request("First create a task, then list it."))
        self.assertTrue(is_multi_step_request("முதலில் பணி, பிறகு பட்டியல்"))
        self.assertTrue(is_multi_step_request("पहले कार्य, फिर सूची"))
        self.assertTrue(is_multi_step_request("پہلے کام، پھر فہرست"))
        self.assertFalse(is_multi_step_request("Tell me about JARVIS."))


if __name__ == "__main__":
    unittest.main()
