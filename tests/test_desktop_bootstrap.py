from hashlib import sha256
import unittest
from uuid import uuid4

from app.core.security import (
    CapabilityDenied,
    InMemoryWorkspaceCapabilities,
    WorkspaceOperation,
)
from app.desktop_bootstrap import _apply_control_message, _parse_frame


class FakeServer:
    should_exit = False


class DesktopBootstrapControlTests(unittest.TestCase):
    def test_versioned_frames_are_bounded_json_objects(self) -> None:
        self.assertEqual(_parse_frame(b'{"type":"bootstrap"}\n'), {"type": "bootstrap"})
        self.assertIsNone(_parse_frame(b'{"type":"bootstrap"}'))
        self.assertIsNone(_parse_frame(b"x" * 8193 + b"\n"))
        self.assertIsNone(_parse_frame(b"[]\n"))

    def test_grant_registers_only_digest_and_shutdown_revokes_all(self) -> None:
        token = "opaque-main-process-token"
        digest = sha256(token.encode("utf-8")).hexdigest()
        workspace_id = uuid4()
        capabilities = InMemoryWorkspaceCapabilities()
        server = FakeServer()
        grant = _apply_control_message(
            {
                "type": "grant",
                "id": "a" * 32,
                "digest": digest,
                "workspace_id": str(workspace_id),
                "operations": [WorkspaceOperation.READ.value],
                "ttl_seconds": 30,
            },
            capabilities,
            server,
        )
        self.assertEqual(grant, {"type": "grant_ack", "id": "a" * 32})
        capabilities.authorize(
            token,
            workspace_id=workspace_id,
            operation=WorkspaceOperation.READ,
        )

        shutdown = _apply_control_message(
            {"type": "shutdown", "id": "b" * 32},
            capabilities,
            server,
        )
        self.assertEqual(shutdown["type"], "shutdown_ack")
        self.assertTrue(server.should_exit)
        with self.assertRaises(CapabilityDenied):
            capabilities.authorize(
                token,
                workspace_id=workspace_id,
                operation=WorkspaceOperation.READ,
            )

    def test_malformed_grant_is_rejected_without_storing_a_capability(self) -> None:
        capabilities = InMemoryWorkspaceCapabilities()
        response = _apply_control_message(
            {
                "type": "grant",
                "id": "c" * 32,
                "digest": "invalid",
                "workspace_id": str(uuid4()),
                "operations": [WorkspaceOperation.READ.value],
            },
            capabilities,
            FakeServer(),
        )
        self.assertEqual(response, {"type": "rejected", "id": "c" * 32})
        self.assertEqual(repr(capabilities), "InMemoryWorkspaceCapabilities(active=0)")


if __name__ == "__main__":
    unittest.main()
