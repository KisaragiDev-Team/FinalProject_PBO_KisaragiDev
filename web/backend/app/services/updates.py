"""Update results produced by the existing Arch/Docker checkers.

State is read from ``state/state.json`` (written by the maintenance scripts)
and normalised through domain objects.  Failed checks become :class:`Incident`
objects in the API response, which gives the dashboard a typed summary instead
of ad-hoc dict manipulation everywhere.
"""

from __future__ import annotations

from ..domain.models import HealthStatus, Incident, UpdateCheckResult
from . import manager


def _status(ok, checked_at, error) -> str:
    if not checked_at:
        return "never"
    if ok:
        return "ok"
    return "error" if error else "failed"


def _result(kind: str, raw: dict, update_count: int) -> UpdateCheckResult:
    checked_at = raw.get("checked_at")
    ok = bool(raw.get("ok"))
    if not checked_at:
        status = HealthStatus.UNAVAILABLE
    elif ok:
        status = HealthStatus.OK
    elif raw.get("error"):
        status = HealthStatus.UNAVAILABLE
    else:
        status = HealthStatus.DEGRADED
    return UpdateCheckResult(
        kind=kind,
        status=status,
        update_count=max(int(update_count or 0), 0),
        details={"error": raw.get("error"), "checked_at": checked_at},
    )


def _arch() -> tuple[dict, UpdateCheckResult]:
    raw = manager.state_section("arch")
    official = raw.get("official") or []
    aur = raw.get("aur") or []
    result = _result("arch", raw, raw.get("official_count", len(official)) + raw.get("aur_count", len(aur)))
    return (
        {
            "checked_at": raw.get("checked_at"),
            "last_success_at": raw.get("last_success_at"),
            "ok": bool(raw.get("ok")),
            "status": _status(raw.get("ok"), raw.get("checked_at"), raw.get("error")),
            "official_count": raw.get("official_count", len(official)),
            "aur_count": raw.get("aur_count", len(aur)),
            "official": official,
            "aur": aur,
            "errors": raw.get("errors") or [],
            "error": raw.get("error"),
            "result": {
                "status": result.status.value,
                "update_count": result.update_count,
                "has_updates": result.has_updates,
            },
        },
        result,
    )


def _docker() -> tuple[dict, UpdateCheckResult]:
    raw = manager.state_section("docker")
    updates = raw.get("updates") or []
    up_to_date = raw.get("up_to_date") or []
    skipped = raw.get("skipped") or []
    result = _result("docker", raw, raw.get("update_count", len(updates)))
    return (
        {
            "checked_at": raw.get("checked_at"),
            "last_success_at": raw.get("last_success_at"),
            "ok": bool(raw.get("ok")),
            "status": _status(raw.get("ok"), raw.get("checked_at"), raw.get("error")),
            "update_count": raw.get("update_count", len(updates)),
            "updates": updates,
            "up_to_date": up_to_date,
            "up_to_date_count": len(up_to_date),
            "skipped": skipped,
            "skipped_count": len(skipped),
            "errors": raw.get("errors") or [],
            "error": raw.get("error"),
            "result": {
                "status": result.status.value,
                "update_count": result.update_count,
                "has_updates": result.has_updates,
            },
        },
        result,
    )


def snapshot() -> dict:
    state = manager.load_state()
    arch, arch_result = _arch()
    docker, docker_result = _docker()
    incidents: list[dict] = []
    for kind, raw, result in (
        ("arch", manager.state_section("arch"), arch_result),
        ("docker", manager.state_section("docker"), docker_result),
    ):
        if raw.get("checked_at"):
            incident = Incident.from_check_result(kind, result)
            if incident is not None:
                incidents.append(incident.to_dict())
    return {
        "arch": arch,
        "docker": docker,
        "incidents": incidents,
        "state_error": state.get("_error"),
    }
