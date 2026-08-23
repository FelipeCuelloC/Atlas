from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

IDENTITY_POLICY = "os_bound_operator_roles_v1"
SENSITIVE_ROLES = {"owner", "risk_officer"}
OWNER_BOOTSTRAP_CONFIRMATION = "BOOTSTRAP ATLAS OWNER"
ROLE_APPROVAL_CONFIRMATION = "APPROVE ATLAS ROLE"


class OperatorIdentityError(RuntimeError):
    """Raised when an operator role cannot be bound to a trusted local identity."""


@dataclass(frozen=True)
class LocalIdentity:
    platform: str
    subject_fingerprint: str
    assurance: str

    def to_public_dict(self) -> dict[str, str]:
        return {
            "platform": self.platform,
            "subject_fingerprint": self.subject_fingerprint,
            "assurance": self.assurance,
        }


def resolve_local_identity() -> LocalIdentity:
    system = platform.system().lower()
    if system == "windows":
        try:
            completed = subprocess.run(
                ["whoami.exe", "/user", "/fo", "csv", "/nh"],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            row = next(csv.reader([completed.stdout.strip()]))
            sid = row[-1].strip()
            if not sid.startswith("S-"):
                raise ValueError("whoami returned no Windows SID")
        except (OSError, subprocess.SubprocessError, StopIteration, ValueError) as exc:
            raise OperatorIdentityError("cannot resolve the current Windows SID") from exc
        return _identity("windows", sid, "windows_sid")
    if hasattr(os, "getuid"):
        return _identity(system or "posix", str(os.getuid()), "posix_uid")
    raise OperatorIdentityError("the operating-system identity provider is unsupported")


def bootstrap_owner(
    runtime_root: Path,
    *,
    actor_id: str,
    confirmation: str,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    operator = identity or resolve_local_identity()
    _validate_identity(operator)
    if confirmation != OWNER_BOOTSTRAP_CONFIRMATION:
        raise OperatorIdentityError("owner bootstrap was not explicitly confirmed")
    if not _valid_actor_id(actor_id):
        raise OperatorIdentityError("owner bootstrap requires a safe local actor label")
    ledger_path = runtime_root / "state" / "operator_identities.jsonl"
    events = _read_identity_ledger(ledger_path)
    if events:
        raise OperatorIdentityError("operator identity has already been bootstrapped")
    event = _new_event(
        events,
        event_type="owner_bootstrapped",
        occurred_at=observed_at,
        payload={
            "actor_id": actor_id,
            "actor_role": "owner",
            **operator.to_public_dict(),
        },
    )
    _append_event(ledger_path, events, event)
    return _public_event(event)


def request_role_enrollment(
    runtime_root: Path,
    *,
    actor_id: str,
    actor_role: str,
    reason: str,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    operator = identity or resolve_local_identity()
    _validate_identity(operator)
    if actor_role not in SENSITIVE_ROLES:
        raise OperatorIdentityError("only sensitive human roles use OS-bound enrollment")
    if not _valid_actor_id(actor_id) or len(reason.strip()) < 8:
        raise OperatorIdentityError("role request needs a safe actor label and meaningful reason")
    ledger_path = runtime_root / "state" / "operator_identities.jsonl"
    events = _read_identity_ledger(ledger_path)
    state = _identity_state(events)
    if "owner" not in state["active"]:
        raise OperatorIdentityError("the owner identity must be bootstrapped first")
    if actor_role in state["active"]:
        raise OperatorIdentityError(f"the role is already enrolled: {actor_role}")
    pending = state["pending"]
    assert isinstance(pending, dict)
    if any(
        row["actor_role"] == actor_role or row["actor_id"] == actor_id
        for row in pending.values()
    ):
        raise OperatorIdentityError("an enrollment request already exists for actor or role")
    request_identity = {
        "actor_id": actor_id,
        "actor_role": actor_role,
        **operator.to_public_dict(),
        "reason": reason.strip(),
    }
    request_id = f"identity-request-{_hash_json(request_identity)[:16]}"
    event = _new_event(
        events,
        event_type="role_enrollment_requested",
        occurred_at=observed_at,
        payload={"request_id": request_id, **request_identity},
    )
    _append_event(ledger_path, events, event)
    public = _public_event(event)
    public["request_id"] = request_id
    return public


def approve_role_enrollment(
    runtime_root: Path,
    *,
    request_id: str,
    sponsor_actor_id: str,
    confirmation: str,
    identity: LocalIdentity | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    runtime_root = runtime_root.resolve()
    observed_at = _utc_now(now)
    sponsor_identity = identity or resolve_local_identity()
    _validate_identity(sponsor_identity)
    if confirmation != ROLE_APPROVAL_CONFIRMATION:
        raise OperatorIdentityError("role enrollment approval was not explicitly confirmed")
    ledger_path = runtime_root / "state" / "operator_identities.jsonl"
    events = _read_identity_ledger(ledger_path)
    state = _identity_state(events)
    owner = _active_role(state, "owner")
    if (
        owner["actor_id"] != sponsor_actor_id
        or owner["subject_fingerprint"] != sponsor_identity.subject_fingerprint
    ):
        raise OperatorIdentityError("only the OS-bound owner can approve role enrollment")
    pending = state["pending"]
    assert isinstance(pending, dict)
    request = pending.get(request_id)
    if not isinstance(request, dict):
        raise OperatorIdentityError("the enrollment request is missing or no longer pending")
    role = str(request["actor_role"])
    if role in state["active"]:
        raise OperatorIdentityError(f"the role is already enrolled: {role}")
    if request["subject_fingerprint"] == owner["subject_fingerprint"]:
        raise OperatorIdentityError("owner and risk officer require distinct OS identities")
    event = _new_event(
        events,
        event_type="role_enrollment_approved",
        occurred_at=observed_at,
        payload={
            "request_id": request_id,
            "actor_id": request["actor_id"],
            "actor_role": role,
            "platform": request["platform"],
            "subject_fingerprint": request["subject_fingerprint"],
            "assurance": request["assurance"],
            "sponsor_actor_id": sponsor_actor_id,
            "sponsor_subject_fingerprint": sponsor_identity.subject_fingerprint,
        },
    )
    _append_event(ledger_path, events, event)
    return _public_event(event)


def verify_operator(
    runtime_root: Path,
    *,
    actor_id: str,
    actor_role: str,
    identity: LocalIdentity | None = None,
) -> dict[str, str]:
    operator = identity or resolve_local_identity()
    _validate_identity(operator)
    events = _read_identity_ledger(
        runtime_root.resolve() / "state" / "operator_identities.jsonl"
    )
    state = _identity_state(events)
    enrolled = _active_role(state, actor_role)
    if enrolled["actor_id"] != actor_id:
        raise OperatorIdentityError("actor label does not match the enrolled role")
    if enrolled["subject_fingerprint"] != operator.subject_fingerprint:
        raise OperatorIdentityError("current OS identity does not match the enrolled operator")
    if enrolled["assurance"] != operator.assurance:
        raise OperatorIdentityError("OS identity assurance changed since enrollment")
    return {
        "actor_id": actor_id,
        "actor_role": actor_role,
        "subject_fingerprint": operator.subject_fingerprint,
        "assurance": operator.assurance,
        "verified": "true",
    }


def operator_identity_status(runtime_root: Path) -> dict[str, object]:
    events = _read_identity_ledger(
        runtime_root.resolve() / "state" / "operator_identities.jsonl"
    )
    state = _identity_state(events)
    active = state["active"]
    pending = state["pending"]
    assert isinstance(active, dict) and isinstance(pending, dict)
    roles = {
        role: {
            "actor_id": row["actor_id"],
            "assurance": row["assurance"],
            "enrolled_at": row["enrolled_at"],
        }
        for role, row in sorted(active.items())
    }
    fingerprints = {
        str(row["subject_fingerprint"])
        for role, row in active.items()
        if role in SENSITIVE_ROLES
    }
    roles_ready = SENSITIVE_ROLES.issubset(active) and len(fingerprints) == len(
        SENSITIVE_ROLES
    )
    return {
        "schema_version": 1,
        "status": "ready" if roles_ready else "incomplete",
        "policy": IDENTITY_POLICY,
        "roles": roles,
        "roles_ready_for_pilot_review": roles_ready,
        "pending_requests": len(pending),
        "ledger_events": len(events),
        "chain_verified": True,
        "raw_identity_exposed": False,
        "broker_connected": False,
        "orders_sent": 0,
        "live_trading": False,
    }


def _identity(platform_name: str, subject: str, assurance: str) -> LocalIdentity:
    fingerprint = hashlib.sha256(
        f"atlas-local-identity-v1|{platform_name}|{subject}".encode()
    ).hexdigest()
    return LocalIdentity(platform_name, fingerprint, assurance)


def _validate_identity(identity: LocalIdentity) -> None:
    if (
        not identity.platform
        or len(identity.subject_fingerprint) != 64
        or identity.assurance not in {"windows_sid", "posix_uid", "test_fixture"}
    ):
        raise OperatorIdentityError("local OS identity is invalid or insufficient")


def _identity_state(events: list[dict[str, object]]) -> dict[str, object]:
    active: dict[str, dict[str, object]] = {}
    pending: dict[str, dict[str, object]] = {}
    for event in events:
        payload = event["payload"]
        assert isinstance(payload, dict)
        event_type = event["event_type"]
        if event_type == "owner_bootstrapped":
            if active:
                raise OperatorIdentityError("owner bootstrap is not the first identity event")
            active["owner"] = {**payload, "enrolled_at": event["occurred_at"]}
        elif event_type == "role_enrollment_requested":
            request_id = str(payload["request_id"])
            if request_id in pending:
                raise OperatorIdentityError("identity request is duplicated")
            pending[request_id] = payload
        elif event_type == "role_enrollment_approved":
            request_id = str(payload["request_id"])
            request = pending.pop(request_id, None)
            if request is None:
                raise OperatorIdentityError("identity approval has no pending request")
            role = str(payload["actor_role"])
            if role in active:
                raise OperatorIdentityError("identity role was approved twice")
            for field in (
                "actor_id",
                "actor_role",
                "platform",
                "subject_fingerprint",
                "assurance",
            ):
                if payload[field] != request[field]:
                    raise OperatorIdentityError("approved identity differs from its request")
            active[role] = {**payload, "enrolled_at": event["occurred_at"]}
        else:
            raise OperatorIdentityError(f"unknown identity event type: {event_type}")
    return {"active": active, "pending": pending}


def _active_role(state: dict[str, object], role: str) -> dict[str, object]:
    active = state["active"]
    assert isinstance(active, dict)
    enrolled = active.get(role)
    if not isinstance(enrolled, dict):
        raise OperatorIdentityError(f"OS-bound role is not enrolled: {role}")
    return enrolled


def _new_event(
    existing: list[dict[str, object]],
    *,
    event_type: str,
    occurred_at: datetime,
    payload: dict[str, object],
) -> dict[str, object]:
    identity = {
        "event_type": event_type,
        "occurred_at": occurred_at.isoformat(),
        "payload": payload,
    }
    event: dict[str, object] = {
        "schema_version": 1,
        "sequence": len(existing) + 1,
        "event_id": f"identity-{_hash_json(identity)[:16]}",
        **identity,
        "previous_event_hash": str(existing[-1]["event_hash"]) if existing else None,
        "policy": IDENTITY_POLICY,
        "raw_identity_stored": False,
        "broker_connected": False,
        "orders_sent": 0,
        "live_trading": False,
    }
    event["event_hash"] = _event_hash(event)
    return event


def _read_identity_ledger(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    events: list[dict[str, object]] = []
    previous_hash: str | None = None
    for line_number, line in enumerate(path.read_text("utf-8").splitlines(), start=1):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise OperatorIdentityError("identity ledger contains invalid JSON") from exc
        if not isinstance(event, dict):
            raise OperatorIdentityError("identity event is invalid")
        if (
            event.get("sequence") != line_number
            or event.get("previous_event_hash") != previous_hash
            or event.get("event_hash") != _event_hash(event)
            or event.get("policy") != IDENTITY_POLICY
        ):
            raise OperatorIdentityError("identity ledger chain is invalid")
        if (
            event.get("raw_identity_stored") is not False
            or event.get("orders_sent") != 0
            or event.get("live_trading") is not False
        ):
            raise OperatorIdentityError("identity ledger violates safety invariants")
        previous_hash = str(event["event_hash"])
        events.append(event)
    _identity_state(events)
    return events


def _append_event(
    path: Path, previous: list[dict[str, object]], event: dict[str, object]
) -> None:
    current = _read_identity_ledger(path)
    expected_tip = str(previous[-1]["event_hash"]) if previous else None
    current_tip = str(current[-1]["event_hash"]) if current else None
    if expected_tip != current_tip:
        raise OperatorIdentityError("identity ledger changed concurrently")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".jsonl.tmp")
    temporary.write_text(
        "".join(
            json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
            for row in [*current, event]
        ),
        encoding="utf-8",
    )
    temporary.replace(path)
    if _read_identity_ledger(path)[-1]["event_hash"] != event["event_hash"]:
        raise OperatorIdentityError("identity event verification failed after append")


def _public_event(event: dict[str, object]) -> dict[str, object]:
    payload = event["payload"]
    assert isinstance(payload, dict)
    return {
        "event_id": event["event_id"],
        "event_type": event["event_type"],
        "occurred_at": event["occurred_at"],
        "actor_id": payload.get("actor_id"),
        "actor_role": payload.get("actor_role"),
        "assurance": payload.get("assurance"),
        "raw_identity_exposed": False,
        "broker_connected": False,
        "orders_sent": 0,
        "live_trading": False,
    }


def _valid_actor_id(value: str) -> bool:
    return 3 <= len(value) <= 64 and all(
        character.isalnum() or character in {"-", "_"} for character in value
    )


def _utc_now(value: datetime | None) -> datetime:
    observed = value or datetime.now(UTC)
    if observed.tzinfo is None:
        raise OperatorIdentityError("now must be timezone-aware")
    return observed.astimezone(UTC)


def _event_hash(event: dict[str, object]) -> str:
    return _hash_json({key: value for key, value in event.items() if key != "event_hash"})


def _hash_json(payload: object) -> str:
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()
