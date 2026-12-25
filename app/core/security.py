"""In-memory authorization primitives for future workspace operations."""

from collections.abc import Awaitable
from dataclasses import dataclass
from enum import Enum
import hashlib
import math
import re
from threading import Lock
from time import monotonic
from typing import Callable
from uuid import UUID

from fastapi import HTTPException, Request


TRUSTED_DESKTOP_ORIGINS = frozenset(
    {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "jarvis://app",
    }
)
DEFAULT_CAPABILITY_TTL_SECONDS = 120.0
MAX_CAPABILITY_TTL_SECONDS = 300.0


class WorkspaceOperation(str, Enum):
    READ = "workspace:read"
    PROPOSE = "workspace:propose"
    APPLY = "workspace:apply"


class CapabilityDenied(Exception):
    """Raised when a workspace capability is missing or out of scope."""

    def __init__(self, reason: str) -> None:
        super().__init__("Workspace capability was denied.")
        self.reason = reason


class UntrustedOrigin(Exception):
    """Raised when a request does not originate from an allowed desktop UI."""


@dataclass(frozen=True, slots=True)
class _CapabilityRecord:
    workspace_id: UUID
    operations: frozenset[WorkspaceOperation]
    expires_at: float


class InMemoryWorkspaceCapabilities:
    """Process-local digest store; the desktop main process registers grants."""

    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._records: dict[str, _CapabilityRecord] = {}
        self._lock = Lock()

    def register_digest(
        self,
        digest: str,
        workspace_id: UUID,
        operations: frozenset[WorkspaceOperation],
        ttl_seconds: float = DEFAULT_CAPABILITY_TTL_SECONDS,
    ) -> None:
        """Register a main-process-issued token without receiving its raw value."""
        scoped_operations = self._validate_grant(
            workspace_id, operations, ttl_seconds
        )
        if (
            not isinstance(digest, str)
            or re.fullmatch(r"[0-9a-f]{64}", digest) is None
        ):
            raise ValueError("digest must be a SHA-256 hex digest")

        with self._lock:
            if digest in self._records:
                raise ValueError("digest is already registered")
            self._records[digest] = _CapabilityRecord(
                workspace_id=workspace_id,
                operations=scoped_operations,
                expires_at=self._clock() + ttl_seconds,
            )

    def authorize(
        self,
        token: str | None,
        *,
        workspace_id: UUID,
        operation: WorkspaceOperation,
        consume: bool = False,
    ) -> None:
        if not isinstance(workspace_id, UUID) or not isinstance(
            operation, WorkspaceOperation
        ):
            raise CapabilityDenied("malformed_request")
        if not isinstance(token, str) or not token:
            raise CapabilityDenied("missing")

        digest = self._digest(token)
        with self._lock:
            record = self._records.get(digest)
            if record is None:
                raise CapabilityDenied("invalid")
            if self._clock() >= record.expires_at:
                del self._records[digest]
                raise CapabilityDenied("expired")
            if record.workspace_id != workspace_id:
                raise CapabilityDenied("workspace_mismatch")
            if operation not in record.operations:
                raise CapabilityDenied("operation_mismatch")
            if consume:
                del self._records[digest]

    def revoke_digest(self, digest: str) -> bool:
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            return False
        with self._lock:
            return self._records.pop(digest, None) is not None

    def revoke_workspace(self, workspace_id: UUID) -> int:
        with self._lock:
            revoked = [
                digest
                for digest, record in self._records.items()
                if record.workspace_id == workspace_id
            ]
            for digest in revoked:
                del self._records[digest]
            return len(revoked)

    def revoke_all(self) -> None:
        with self._lock:
            self._records.clear()

    def __repr__(self) -> str:
        with self._lock:
            return f"{type(self).__name__}(active={len(self._records)})"

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _validate_grant(
        workspace_id: UUID,
        operations: frozenset[WorkspaceOperation],
        ttl_seconds: float,
    ) -> frozenset[WorkspaceOperation]:
        if not isinstance(workspace_id, UUID):
            raise ValueError("workspace_id must be a UUID")
        if not isinstance(operations, (set, frozenset)):
            raise ValueError("operations must contain known workspace operations")
        scoped_operations = frozenset(operations)
        if not scoped_operations or any(
            not isinstance(operation, WorkspaceOperation)
            for operation in scoped_operations
        ):
            raise ValueError("operations must contain known workspace operations")
        if (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, (int, float))
            or not math.isfinite(ttl_seconds)
            or ttl_seconds <= 0
            or ttl_seconds > MAX_CAPABILITY_TTL_SECONDS
        ):
            raise ValueError("ttl_seconds is outside the permitted range")
        return scoped_operations


def require_trusted_origin(
    origin: str | None,
    allowed_origins: frozenset[str] = TRUSTED_DESKTOP_ORIGINS,
) -> None:
    if not isinstance(origin, str) or origin not in allowed_origins:
        raise UntrustedOrigin("Request origin is not trusted.")


def workspace_capability_dependency(
    *, consume: bool = True
) -> Callable[..., Awaitable[None]]:
    async def authorize_workspace_request(
        request: Request,
        workspace_id: UUID,
        operation: WorkspaceOperation,
    ) -> None:
        try:
            require_trusted_origin(request.headers.get("origin"))
        except UntrustedOrigin as error:
            raise HTTPException(
                status_code=403, detail="Workspace authorization denied."
            ) from error

        authorization = request.headers.get("authorization", "")
        scheme, separator, token = authorization.partition(" ")
        if (
            not separator
            or scheme.casefold() != "bearer"
            or not token
            or any(character.isspace() for character in token)
        ):
            raise HTTPException(
                status_code=401, detail="Workspace authorization required."
            )

        capabilities = getattr(
            request.app.state, "workspace_capabilities", None
        )
        if not isinstance(capabilities, InMemoryWorkspaceCapabilities):
            raise HTTPException(
                status_code=503, detail="Workspace authorization is unavailable."
            )
        try:
            capabilities.authorize(
                token,
                workspace_id=workspace_id,
                operation=operation,
                consume=consume,
            )
        except CapabilityDenied as error:
            raise HTTPException(
                status_code=403, detail="Workspace authorization denied."
            ) from error

    return authorize_workspace_request
