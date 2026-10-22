"""Tests for Worker A Runtime Manager (Phase 7 Core).
Verifies:
- 4-role process heartbeats
- 6 s watchdog timeout drops to SAFE-IDLE
- Token revocation on watchdog trip
- Boot sequence gates (Master Brief 6.10)
- Tier 2 ambient automation wiring
"""

import pytest
import time
from board.runtime.process_manager import RuntimeManager, SystemState

def test_boot_sequence_gate():
    mgr = RuntimeManager()
    assert mgr.state == SystemState.BOOTING
    
    # Self-test or config failure must immediately trigger SAFE_IDLE and return False
    mgr_failed = RuntimeManager()
    ok_fail = mgr_failed.boot_sequence(config_valid=True, self_test_passed=False, stable_duration_s=35.0)
    assert ok_fail is False
    assert mgr_failed.state == SystemState.SAFE_IDLE

    # Sub-30s boot stability keeps state in BOOTING (Tier 1 disabled)
    ok = mgr.boot_sequence(config_valid=True, self_test_passed=True, stable_duration_s=15.0)
    assert ok is False
    assert mgr.state == SystemState.BOOTING
    
    # Full 30s stability activates runtime
    ok = mgr.boot_sequence(config_valid=True, self_test_passed=True, stable_duration_s=30.0)
    assert ok is True
    assert mgr.state == SystemState.ACTIVE

def test_watchdog_timeout_and_token_revocation():
    mgr = RuntimeManager(heartbeat_timeout_s=6.0, heartbeat_interval_s=2.0)
    mgr.boot_sequence(config_valid=True, self_test_passed=True, stable_duration_s=30.0)
    assert mgr.state == SystemState.ACTIVE
    assert mgr.tokens_revoked is False
    
    # Simulate healthy heartbeats at t=10.0
    t0 = 100.0
    for r in mgr.roles:
        mgr.pulse_heartbeat(r, timestamp=t0)
    
    assert mgr.check_watchdog(current_time=t0 + 2.0) is True
    assert mgr.state == SystemState.ACTIVE
    
    # Kill perception role (no heartbeats after t0)
    # Check at t0 + 6.5s -> exceeds 6.0s timeout
    healthy_roles = ["capture", "brain", "actuation"]
    for r in healthy_roles:
        mgr.pulse_heartbeat(r, timestamp=t0 + 6.5)
        
    res = mgr.check_watchdog(current_time=t0 + 6.5)
    assert res is False
    assert mgr.state == SystemState.SAFE_IDLE
    assert mgr.tokens_revoked is True

def test_tier2_occupancy_wiring():
    mgr = RuntimeManager()
    mgr.boot_sequence(config_valid=True, self_test_passed=True, stable_duration_s=30.0)
    
    assert mgr.handle_tier2_occupancy(occupied=True) == "ACTUATE_LIGHTING"
    assert mgr.handle_tier2_occupancy(occupied=False) == "ACTUATE_POWERSAVE"
    
    # In SAFE-IDLE, all actuations are refused
    mgr.enter_safe_idle("Test fault")
    assert mgr.handle_tier2_occupancy(occupied=True) == "REFUSED_SAFE_IDLE"
