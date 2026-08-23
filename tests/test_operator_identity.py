from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas_finance.operator_identity import (
    OWNER_BOOTSTRAP_CONFIRMATION,
    ROLE_APPROVAL_CONFIRMATION,
    LocalIdentity,
    OperatorIdentityError,
    approve_role_enrollment,
    bootstrap_owner,
    operator_identity_status,
    request_role_enrollment,
    verify_operator,
)

OWNER = LocalIdentity("windows", "a" * 64, "test_fixture")
RISK = LocalIdentity("windows", "b" * 64, "test_fixture")
INTRUDER = LocalIdentity("windows", "c" * 64, "test_fixture")


def _bootstrap(tmp_path: Path) -> None:
    bootstrap_owner(
        tmp_path,
        actor_id="owner-fixture",
        confirmation=OWNER_BOOTSTRAP_CONFIRMATION,
        identity=OWNER,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _enroll_risk(tmp_path: Path) -> None:
    _bootstrap(tmp_path)
    request = request_role_enrollment(
        tmp_path,
        actor_id="risk-fixture",
        actor_role="risk_officer",
        reason="fixture independent risk identity",
        identity=RISK,
        now=datetime(2026, 1, 1, 1, tzinfo=UTC),
    )
    approve_role_enrollment(
        tmp_path,
        request_id=str(request["request_id"]),
        sponsor_actor_id="owner-fixture",
        confirmation=ROLE_APPROVAL_CONFIRMATION,
        identity=OWNER,
        now=datetime(2026, 1, 1, 2, tzinfo=UTC),
    )


def test_distinct_os_bound_roles_become_ready_for_pilot_review(tmp_path: Path) -> None:
    _enroll_risk(tmp_path)

    owner = verify_operator(
        tmp_path, actor_id="owner-fixture", actor_role="owner", identity=OWNER
    )
    risk = verify_operator(
        tmp_path,
        actor_id="risk-fixture",
        actor_role="risk_officer",
        identity=RISK,
    )
    status = operator_identity_status(tmp_path)

    assert owner["verified"] == "true"
    assert risk["verified"] == "true"
    assert owner["subject_fingerprint"] != risk["subject_fingerprint"]
    assert status["roles_ready_for_pilot_review"] is True
    assert status["raw_identity_exposed"] is False


def test_risk_role_cannot_share_the_owner_os_identity(tmp_path: Path) -> None:
    _bootstrap(tmp_path)
    request = request_role_enrollment(
        tmp_path,
        actor_id="risk-fixture",
        actor_role="risk_officer",
        reason="fixture invalid shared identity",
        identity=OWNER,
        now=datetime(2026, 1, 1, 1, tzinfo=UTC),
    )

    with pytest.raises(OperatorIdentityError, match="distinct OS identities"):
        approve_role_enrollment(
            tmp_path,
            request_id=str(request["request_id"]),
            sponsor_actor_id="owner-fixture",
            confirmation=ROLE_APPROVAL_CONFIRMATION,
            identity=OWNER,
            now=datetime(2026, 1, 1, 2, tzinfo=UTC),
        )


def test_sensitive_role_rejects_an_unbound_current_identity(tmp_path: Path) -> None:
    _enroll_risk(tmp_path)

    with pytest.raises(OperatorIdentityError, match="current OS identity"):
        verify_operator(
            tmp_path,
            actor_id="risk-fixture",
            actor_role="risk_officer",
            identity=INTRUDER,
        )


def test_tampered_identity_ledger_fails_closed(tmp_path: Path) -> None:
    _bootstrap(tmp_path)
    ledger = tmp_path / "state" / "operator_identities.jsonl"
    ledger.write_text(
        ledger.read_text("utf-8").replace('"orders_sent": 0', '"orders_sent": 1'),
        encoding="utf-8",
    )

    with pytest.raises(OperatorIdentityError, match="chain|safety"):
        operator_identity_status(tmp_path)
