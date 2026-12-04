"""board/actuation/authz.py - Authorization token issue and verify for SAHAY

STRUCTURAL RULE:
`perception` never calls `actuation`. Every world-changing command goes through
`policy` / `ConfirmFSM`, and output processes refuse any command without a valid
single-use, unexpired, non-forgeable HMAC-SHA256 token.
"""

from __future__ import annotations
import hmac
import hashlib
import time
import uuid
from dataclasses import dataclass, asdict
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class AuthToken:
    token_id: str
    plan_id: str
    action: str
    tier: int
    issued_at: float
    expires_at: float
    signature: str


def serialize_token(token: AuthToken) -> Dict[str, Any]:
    """Serialize an AuthToken to a JSON/IPC-safe dict."""
    return asdict(token)


def deserialize_token(data: Dict[str, Any]) -> AuthToken:
    """Reconstruct an AuthToken from an IPC dict."""
    return AuthToken(
        token_id=str(data["token_id"]),
        plan_id=str(data["plan_id"]),
        action=str(data["action"]),
        tier=int(data["tier"]),
        issued_at=float(data["issued_at"]),
        expires_at=float(data["expires_at"]),
        signature=str(data["signature"]),
    )


class TokenAuthority:
    """Manages token issuance, revocation, and single-use verification."""

    def __init__(self, secret_key: Optional[bytes] = None, default_ttl_s: float = 30.0):
        self._secret = secret_key or uuid.uuid4().bytes
        self._default_ttl_s = float(default_ttl_s)
        # token_id -> expires_at (pruned lazily so memory stays bounded)
        self._used_tokens: Dict[str, float] = {}
        self._live_tokens: Dict[str, float] = {}

    @property
    def secret_key(self) -> bytes:
        return self._secret

    def _sign(
        self,
        token_id: str,
        plan_id: str,
        action: str,
        tier: int,
        issued_at: float,
        expires_at: float,
    ) -> str:
        msg = f"{token_id}:{plan_id}:{action}:{tier}:{issued_at}:{expires_at}".encode("utf-8")
        return hmac.new(self._secret, msg, hashlib.sha256).hexdigest()

    def _prune(self, now: float) -> None:
        if len(self._used_tokens) > 256:
            self._used_tokens = {tid: exp for tid, exp in self._used_tokens.items() if exp >= now}
        if len(self._live_tokens) > 256:
            self._live_tokens = {tid: exp for tid, exp in self._live_tokens.items() if exp >= now}

    def issue_token(
        self,
        plan_id: str,
        action: str,
        tier: int,
        current_time: Optional[float] = None,
        ttl_s: Optional[float] = None,
    ) -> AuthToken:
        now = time.time() if current_time is None else float(current_time)
        ttl = self._default_ttl_s if ttl_s is None else float(ttl_s)
        token_id = f"tok_{uuid.uuid4().hex[:12]}"
        expires_at = now + ttl
        sig = self._sign(token_id, plan_id, action, tier, now, expires_at)
        self._prune(now)
        self._live_tokens[token_id] = expires_at
        return AuthToken(
            token_id=token_id,
            plan_id=plan_id,
            action=action,
            tier=tier,
            issued_at=now,
            expires_at=expires_at,
            signature=sig,
        )

    def serialize_token(self, token: AuthToken) -> Dict[str, Any]:
        return serialize_token(token)

    def revoke_all(self) -> int:
        """Revoke all live tokens issued by this authority (e.g. on SAFE-IDLE)."""
        revoked_count = len(self._live_tokens)
        for tid, exp in self._live_tokens.items():
            self._used_tokens[tid] = exp
        self._live_tokens.clear()
        return revoked_count

    def verify_and_consume(
        self,
        token: Optional[AuthToken],
        expected_action: str,
        current_time: Optional[float] = None,
    ) -> bool:
        """Verify validity, expiration, action match, signature, and consume single-use token."""
        if token is None:
            return False

        now = time.time() if current_time is None else float(current_time)

        if token.token_id in self._used_tokens:
            return False

        if token.action != expected_action:
            return False

        if now > token.expires_at:
            return False

        expected_sig = self._sign(
            token.token_id,
            token.plan_id,
            token.action,
            token.tier,
            token.issued_at,
            token.expires_at,
        )
        if not hmac.compare_digest(token.signature, expected_sig):
            return False

        self._prune(now)
        self._live_tokens.pop(token.token_id, None)
        self._used_tokens[token.token_id] = token.expires_at
        return True

    def verify_token_dict(
        self,
        token_dict: Optional[Dict[str, Any]],
        expected_action: str,
        current_time: Optional[float] = None,
    ) -> bool:
        """Deserialize an IPC token dict and run single-use verification."""
        if not isinstance(token_dict, dict):
            return False
        try:
            token = deserialize_token(token_dict)
        except (KeyError, TypeError, ValueError):
            return False
        return self.verify_and_consume(token, expected_action=expected_action, current_time=current_time)
