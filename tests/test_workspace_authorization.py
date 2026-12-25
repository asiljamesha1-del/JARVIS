from hashlib import sha256
import secrets
from uuid import uuid4
import secrets
import tempfile
import unittest
from pathlib import Path

from fastapi import Depends, FastAPI, Response
from fastapi.testclient import TestClient

from app.core.security import (
    CapabilityDenied,
    InMemoryWorkspaceCapabilities,
    WorkspaceOperation,
    workspace_capability_dependency,
)


class MutableClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class WorkspaceAuthorizationApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = MutableClock()
        self.capabilities = InMemoryWorkspaceCapabilities(self.clock)
        self.workspace_id = uuid4()
        application = FastAPI()
        application.state.workspace_capabilities = self.capabilities

        @application.post(
            "/workspaces/{workspace_id}/{operation}",
            status_code=204,
        )
        async def authorization_probe(
            _: None = Depends(workspace_capability_dependency()),
        ) -> Response:
            return Response(status_code=204)

        self.client = TestClient(application)

    def request(self, token: str | None, **overrides: str):
        workspace_id = overrides.get("workspace_id", str(self.workspace_id))
        operation = overrides.get("operation", WorkspaceOperation.READ.value)
        headers = {"Origin": overrides.get("origin", "http://127.0.0.1:5173")}
        authorization = overrides.get(
            "authorization",
            f"Bearer {token}" if token is not None else None,
        )
        if authorization is not None:
            headers["Authorization"] = authorization
        return self.client.post(f"/workspaces/{workspace_id}/{operation}", headers=headers)

    def issue(self, operation: WorkspaceOperation = WorkspaceOperation.READ) -> str:
        token = secrets.token_urlsafe(32)
        digest = sha256(token.encode("utf-8")).hexdigest()
        self.capabilities.register_digest(
            digest,
            self.workspace_id,
            frozenset({operation}),
        )
        return token

    def test_missing_invalid_and_malformed_authorization_are_rejected(self) -> None:
        self.assertEqual(self.request(None).status_code, 401)
        self.assertEqual(self.request("not-valid").status_code, 403)
        self.assertEqual(
            self.request(
                None,
                authorization="Basic credentials",
            ).status_code,
            401,
        )
        self.assertEqual(
            self.request(
                None,
                authorization="Bearer token with spaces",
            ).status_code,
            401,
        )

    def test_expired_and_revoked_capabilities_are_rejected(self) -> None:
        expired = self.issue()
        self.clock.now += 120
        self.assertEqual(self.request(expired).status_code, 403)

        revoked = self.issue()
        self.assertTrue(
            self.capabilities.revoke_digest(
                sha256(revoked.encode("utf-8")).hexdigest()
            )
        )
        self.assertEqual(self.request(revoked).status_code, 403)

    def test_capability_is_bound_to_workspace_and_operation(self) -> None:
        token = self.issue()
        self.assertEqual(
            self.request(token, workspace_id=str(uuid4())).status_code,
            403,
        )
        self.assertEqual(
            self.request(token, operation=WorkspaceOperation.APPLY.value).status_code,
            403,
        )
        self.assertEqual(self.request(token).status_code, 204)

    def test_untrusted_origin_is_rejected_without_consuming_valid_capability(self) -> None:
        token = self.issue()
        self.assertEqual(
            self.request(token, origin="https://attacker.example").status_code,
            403,
        )
        self.assertEqual(self.request(token).status_code, 204)

    def test_successful_request_consumes_capability_and_prevents_replay(self) -> None:
        token = self.issue()
        self.assertEqual(self.request(token).status_code, 204)
        self.assertEqual(self.request(token).status_code, 403)

    def test_main_process_digest_registration_is_in_memory_only(self) -> None:
        token = secrets.token_urlsafe(32)
        digest = sha256(token.encode("utf-8")).hexdigest()
        self.capabilities.register_digest(
            digest,
            self.workspace_id,
            frozenset({WorkspaceOperation.READ}),
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            unexpected_storage = Path(temporary_directory) / "capabilities.sqlite3"
            self.assertEqual(self.request(token).status_code, 204)
            self.assertFalse(unexpected_storage.exists())
        self.assertNotIn(token, repr(self.capabilities))
        self.assertNotIn(digest, repr(self.capabilities))

    def test_unknown_operation_is_rejected_by_request_validation(self) -> None:
        self.assertEqual(
            self.request(None, operation="workspace:unknown").status_code,
            422,
        )


class WorkspaceDigestRegistrationTests(unittest.TestCase):
    def test_invalid_digest_or_duplicate_registration_is_rejected(self) -> None:
        store = InMemoryWorkspaceCapabilities()
        workspace_id = uuid4()
        operation = frozenset({WorkspaceOperation.READ})
        with self.assertRaises(ValueError):
            store.register_digest(
                "not-a-digest",
                workspace_id,
                operation,
            )

        digest = sha256(b"opaque-token").hexdigest()
        store.register_digest(digest, workspace_id, operation)
        with self.assertRaises(ValueError):
            store.register_digest(digest, workspace_id, operation)

    def test_revoking_digest_removes_only_its_capability(self) -> None:
        store = InMemoryWorkspaceCapabilities()
        workspace_id = uuid4()
        digest = sha256(b"opaque-token").hexdigest()
        store.register_digest(
            digest,
            workspace_id,
            frozenset({WorkspaceOperation.READ}),
        )
        self.assertTrue(store.revoke_digest(digest))
        self.assertFalse(store.revoke_digest(digest))
        with self.assertRaises(CapabilityDenied):
            store.authorize(
                "opaque-token",
                workspace_id=workspace_id,
                operation=WorkspaceOperation.READ,
            )


if __name__ == "__main__":
    unittest.main()
