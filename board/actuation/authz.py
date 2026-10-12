"""board/actuation/authz.py - Authorization token issue and verify for SAHAY

STRUCTURAL RULE:
`perception` never calls `actuation`. Every action goes through `policy`,
and `actuation` refuses any command without a valid authorisation token issued by `policy`
or confirm FSM. Single-use, unexpired, non-forgeable.
"""

from __future__ import annotations
import hmac
import hashlib
import time
import uuid
from dataclasses import dataclass
from typing import Dict, Set, Optional


@dataclass(frozen=True)
class AuthToken:
    token_id: str
    plan_id: str
    action: str
    tier: int
    issued_at: float
    expires_at: float
    signature: str


class TokenAuthority:
    """Manages token issuance and single-use verification."""

    def __init__(self, secret_key: Optional[bytes] = None, default_ttl_s: float = 30.0):
        self._secret = secret_key or uuid.uuid4().bytes
        self._default_ttl_s = default_ttl_s
        self._used_tokens: Set[str] = set()

    def _sign(self, token_id: str, plan_id: str, action: str, tier: int, issued_at: float, expires_at: float) -> str:
        msg = f"{token_id}:{plan_id}:{action}:{tier}:{issued_at}:{expires_at}".encode("utf-8")
        return hmac.new(self._secret, msg, hashlib.sha256).hexdigest()

    def issue_token(
        self,
        plan_id: str,
        action: str,
        tier: int,
        current_time: Optional[float] = None,
        ttl_s: Optional[float] = None,
    ) -> AuthToken:
        now = time.time() if current_time is None else current_time
        ttl = self._default_ttl_s if ttl_s is None else ttl_s
        token_id = f"tok_{uuid.uuid4().hex[:12]}"
        expires_at = now + ttl
        sig = self._sign(token_id, plan_id, action, tier, now, expires_at)
        return AuthToken(
            token_id=token_id,
            plan_id=plan_id,
            action=action,
            tier=tier,
            issued_at=now,
            expires_at=expires_at,
            signature=sig,
        )

    def verify_and_consume(
        self,
        token: Optional[AuthToken],
        expected_action: str,
        current_time: Optional[float] = None,
    ) -> bool:
        """Verify validity, expiration, action match, signature, and consume single-use token."""
        if token is None:
            return False

        now = time.time() if current_time is None else current_time

        # Check single-use
        if token.token_id in self._used_tokens:
            return False

        # Check action match
        if token.action != expected_action:
            return False

        # Check expiration
        if now > token.expires_at:
            return False

        # Check cryptographic signature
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

        # Mark consumed
        self._used_tokens.add(token.token_id)
        return True
