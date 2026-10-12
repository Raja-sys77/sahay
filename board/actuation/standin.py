"""board/actuation/standin.py - Stand-in actuator for SAHAY

Implements the stand-in actuator per Master Brief and Kickoff Brief §4 (Assumption A2).
A stand-in actuator driving a labelled test load.
Refuses any command without a valid authorisation token.
Logs actuator=STANDIN.
"""

from __future__ import annotations
import logging
from typing import Optional, Dict, Any
from board.actuation.authz import TokenAuthority, AuthToken
from common.schemas import ActionPlan

logger = logging.getLogger("sahay.actuation")


class StandinActuator:
    def __init__(self, token_authority: TokenAuthority):
        self._auth = token_authority
        self.execution_log: list[dict[str, Any]] = []

    def execute(self, plan: ActionPlan, token: Optional[AuthToken], current_time: Optional[float] = None) -> bool:
        """Attempt actuation. Refuses without valid token."""
        # 1. Structural rule: Check authorization token
        is_valid = self._auth.verify_and_consume(token, expected_action=plan.action, current_time=current_time)
        if not is_valid:
            logger.warning(f"ACTUATION REFUSED: Invalid or missing token for plan={plan.plan_id}")
            self.execution_log.append({
                "plan_id": plan.plan_id,
                "action": plan.action,
                "status": "REFUSED_UNAUTHORIZED",
                "actuator": "STANDIN",
            })
            return False

        # 2. Stand-in execution
        log_entry = {
            "plan_id": plan.plan_id,
            "action": plan.action,
            "tier": plan.tier,
            "actuator": "STANDIN",
            "status": "EXECUTED_STANDIN",
            "note": "Stand-in test load toggled",
        }
        self.execution_log.append(log_entry)
        logger.info(f"ACTUATION SUCCESS: actuator=STANDIN action={plan.action} plan={plan.plan_id}")
        return True
