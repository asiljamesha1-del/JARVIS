"""Tests for isolated in-memory workspace authorization primitives."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import logging
from pathlib import Path
import secrets
import tempfile
import unittest
from uuid import UUID, uuid4

from app.core.security import (
    CapabilityDenied,
    InMemoryWorkspaceCapabilities,
    UntrustedOrigin,
    WorkspaceOperation,
    require_trusted_origin,
)


class MutableClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class CapturingHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(self.format(record))


class WorkspaceCapabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = MutableClock()
        self.capabilities = InMemoryWorkspaceCapabilities(self.clock)
        self.workspace_id = uuid4()

    def register(
        self,
        workspace_id: UUID,
        operations: frozenset[WorkspaceOperation] | set[WorkspaceOperation],
        ttl_seconds: float = 120,
    ) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        digest = sha256(token.encode("utf-8")).hexdigest()
        self.capabilities.register_digest(
            digest,
            workspace_id,
            operations,
            ttl_seconds,
        )
        return token, digest

    def test_capability_is_bound_to_workspace_and_operation(self) -> None:
        token, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.READ, WorkspaceOperation.PROPOSE}),
        )

        self.capabilities.authorize(
            token,
            workspace_id=self.workspace_id,
            operation=WorkspaceOperation.READ,
        )
        with self.assertRaises(CapabilityDenied) as wrong_workspace:
            self.capabilities.authorize(
                token,
                workspace_id=uuid4(),
                operation=WorkspaceOperation.READ,
            )
        self.assertEqual(wrong_workspace.exception.reason, "workspace_mismatch")
        with self.assertRaises(CapabilityDenied) as denied:
            self.capabilities.authorize(
                token,
                workspace_id=self.workspace_id,
                operation=WorkspaceOperation.APPLY,
            )
        self.assertEqual(denied.exception.reason, "operation_mismatch")

    def test_missing_invalid_and_malformed_capabilities_are_rejected(self) -> None:
        for token in (None, "", "not-a-capability"):
            with self.subTest(token=token), self.assertRaises(CapabilityDenied):
                self.capabilities.authorize(
                    token,
                    workspace_id=self.workspace_id,
                    operation=WorkspaceOperation.READ,
                )

        valid_token, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.READ}),
        )
        with self.assertRaises(CapabilityDenied) as denied:
            self.capabilities.authorize(
                valid_token,
                workspace_id="not-a-uuid",
                operation=WorkspaceOperation.READ,
            )
        self.assertEqual(denied.exception.reason, "malformed_request")

    def test_capability_expires_and_revocation_blocks_reuse(self) -> None:
        token, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.READ}),
            ttl_seconds=5,
        )
        self.clock.now += 5
        with self.assertRaises(CapabilityDenied) as expired:
            self.capabilities.authorize(
                token,
                workspace_id=self.workspace_id,
                operation=WorkspaceOperation.READ,
            )
        self.assertEqual(expired.exception.reason, "expired")

        revoked_token, revoked_digest = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.READ}),
        )
        self.assertTrue(self.capabilities.revoke_digest(revoked_digest))
        self.assertFalse(self.capabilities.revoke_digest(revoked_digest))
        with self.assertRaises(CapabilityDenied):
            self.capabilities.authorize(
                revoked_token,
                workspace_id=self.workspace_id,
                operation=WorkspaceOperation.READ,
            )

    def test_consumed_capability_cannot_be_replayed(self) -> None:
        token, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.APPLY}),
        )
        self.capabilities.authorize(
            token,
            workspace_id=self.workspace_id,
            operation=WorkspaceOperation.APPLY,
            consume=True,
        )
        with self.assertRaises(CapabilityDenied) as replay:
            self.capabilities.authorize(
                token,
                workspace_id=self.workspace_id,
                operation=WorkspaceOperation.APPLY,
                consume=True,
            )
        self.assertEqual(replay.exception.reason, "invalid")

    def test_consumption_is_atomic_under_concurrent_replay(self) -> None:
        token, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.APPLY}),
        )

        def consume() -> bool:
            try:
                self.capabilities.authorize(
                    token,
                    workspace_id=self.workspace_id,
                    operation=WorkspaceOperation.APPLY,
                    consume=True,
                )
                return True
            except CapabilityDenied:
                return False

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: consume(), range(32)))

        self.assertEqual(sum(results), 1)

    def test_mutating_input_operation_set_cannot_expand_scope(self) -> None:
        operations = {WorkspaceOperation.READ}
        token, _ = self.register(self.workspace_id, operations)
        operations.add(WorkspaceOperation.APPLY)

        with self.assertRaises(CapabilityDenied) as denied:
            self.capabilities.authorize(
                token,
                workspace_id=self.workspace_id,
                operation=WorkspaceOperation.APPLY,
            )
        self.assertEqual(denied.exception.reason, "operation_mismatch")

    def test_workspace_revocation_clears_all_matching_capabilities(self) -> None:
        first, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.READ}),
        )
        second, _ = self.register(
            self.workspace_id,
            frozenset({WorkspaceOperation.PROPOSE}),
        )
        other_workspace_id = uuid4()
        other_workspace, _ = self.register(
            other_workspace_id,
            frozenset({WorkspaceOperation.READ}),
        )

        self.assertEqual(self.capabilities.revoke_workspace(self.workspace_id), 2)
        for token, operation in (
            (first, WorkspaceOperation.READ),
            (second, WorkspaceOperation.PROPOSE),
        ):
            with self.assertRaises(CapabilityDenied):
                self.capabilities.authorize(
                    token,
                    workspace_id=self.workspace_id,
                    operation=operation,
                )
        self.capabilities.authorize(
            other_workspace,
            workspace_id=other_workspace_id,
            operation=WorkspaceOperation.READ,
        )

    def test_invalid_grant_registration_requests_are_rejected(self) -> None:
        for operations in (
            frozenset(),
            frozenset({"workspace:read"}),
        ):
            with self.subTest(operations=operations), self.assertRaises(ValueError):
                self.capabilities.register_digest(
                    "a" * 64,
                    self.workspace_id,
                    operations,
                )

        for ttl in (0, -1, 301, float("inf"), True):
            with self.subTest(ttl=ttl), self.assertRaises(ValueError):
                self.capabilities.register_digest(
                    "a" * 64,
                    self.workspace_id,
                    frozenset({WorkspaceOperation.READ}),
                    ttl_seconds=ttl,
                )

    def test_trusted_origin_check_rejects_missing_and_untrusted_origins(self) -> None:
        require_trusted_origin("jarvis://app")
        for origin in (None, "null", "https://attacker.example"):
            with self.subTest(origin=origin), self.assertRaises(UntrustedOrigin):
                require_trusted_origin(origin)

    def test_raw_capability_is_not_logged_or_persisted_by_the_store(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "capabilities.sqlite3"
            handler = CapturingHandler()
            logger = logging.getLogger("app.core.security")
            logger.addHandler(handler)
            try:
                token, digest = self.register(
                    self.workspace_id,
                    frozenset({WorkspaceOperation.READ}),
                )
                self.capabilities.authorize(
                    token,
                    workspace_id=self.workspace_id,
                    operation=WorkspaceOperation.READ,
                )
            finally:
                logger.removeHandler(handler)

            self.assertNotIn(token, repr(self.capabilities))
            self.assertNotIn(digest, repr(self.capabilities))
            self.assertFalse(any(token in message for message in handler.messages))
            self.assertFalse(database_path.exists())


if __name__ == "__main__":
    unittest.main()
