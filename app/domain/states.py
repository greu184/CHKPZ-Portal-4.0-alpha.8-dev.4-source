"""Единый пакет доменных состояний. Источник истины о физическом исполнении — агент;
MariaDB хранит заявку и отображаемую историю. Состояния задач не смешиваются с деплоем.
"""
from __future__ import annotations

from enum import Enum


class Kind(str, Enum):
    DEPLOYMENT = "deployment"
    TASK = "task"
    BUILD = "build"
    DB_ADMIN = "db_admin"


class State(str, Enum):
    REQUESTED = "requested"
    ADMITTED = "admitted"
    REHEARSING = "rehearsing"
    DUMPING = "dumping"
    REHEARSING_FRESH = "rehearsing_fresh"
    APPLYING = "applying"
    VERIFYING = "verifying"
    OPENING = "opening"
    OPEN = "open"
    BUILDING = "building"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    ABORTED = "aborted"
    EXPIRED = "expired"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RESTORING = "restoring"
    RESTORED = "restored"
    MANUAL_INTERVENTION = "manual_intervention"


S = State

TRANSITIONS: dict[Kind, dict[State, frozenset[State]]] = {
    Kind.DEPLOYMENT: {
        S.REQUESTED: frozenset({S.ADMITTED, S.ABORTED, S.EXPIRED}),
        S.ADMITTED: frozenset({S.REHEARSING, S.DUMPING, S.ABORTED, S.EXPIRED}),
        S.REHEARSING: frozenset({S.DUMPING, S.ABORTED, S.EXPIRED}),
        S.DUMPING: frozenset({S.REHEARSING_FRESH, S.APPLYING, S.ABORTED, S.EXPIRED}),
        S.REHEARSING_FRESH: frozenset({S.APPLYING, S.ABORTED, S.EXPIRED}),
        S.APPLYING: frozenset({S.VERIFYING, S.FAILED}),
        S.VERIFYING: frozenset({S.OPENING, S.FAILED}),
        S.OPENING: frozenset({S.OPEN, S.FAILED}),
        S.FAILED: frozenset({S.RESTORING}),
        S.RESTORING: frozenset({S.RESTORED, S.MANUAL_INTERVENTION}),
        S.MANUAL_INTERVENTION: frozenset({S.RESTORING, S.FAILED}),
        S.OPEN: frozenset(),
        S.ABORTED: frozenset(),
        S.EXPIRED: frozenset(),
        S.RESTORED: frozenset(),
    },
    Kind.TASK: {
        S.REQUESTED: frozenset({S.ADMITTED, S.EXPIRED, S.CANCELLED}),
        S.ADMITTED: frozenset({S.EXECUTING, S.EXPIRED, S.CANCELLED}),
        S.EXECUTING: frozenset({S.SUCCEEDED, S.FAILED, S.CANCELLED}),
        S.SUCCEEDED: frozenset(),
        S.FAILED: frozenset(),
        S.CANCELLED: frozenset(),
        S.EXPIRED: frozenset(),
    },
    Kind.BUILD: {
        S.REQUESTED: frozenset({S.ADMITTED, S.EXPIRED, S.CANCELLED}),
        S.ADMITTED: frozenset({S.BUILDING, S.EXPIRED, S.CANCELLED}),
        S.BUILDING: frozenset({S.SUCCEEDED, S.FAILED, S.CANCELLED}),
        S.SUCCEEDED: frozenset(),
        S.FAILED: frozenset(),
        S.CANCELLED: frozenset(),
        S.EXPIRED: frozenset(),
    },
    Kind.DB_ADMIN: {
        S.REQUESTED: frozenset({S.ADMITTED, S.EXPIRED, S.CANCELLED}),
        S.ADMITTED: frozenset({S.EXECUTING, S.EXPIRED, S.CANCELLED}),
        S.EXECUTING: frozenset({S.SUCCEEDED, S.FAILED, S.CANCELLED}),
        S.SUCCEEDED: frozenset(),
        S.FAILED: frozenset(),
        S.CANCELLED: frozenset(),
        S.EXPIRED: frozenset(),
    },
}

# Состояния до внешнего эффекта: отмена обязана вернуть исходную доступность.
PRE_EFFECT = {
    Kind.DEPLOYMENT: frozenset(
        {S.REQUESTED, S.ADMITTED, S.REHEARSING, S.DUMPING, S.REHEARSING_FRESH}
    ),
    Kind.TASK: frozenset({S.REQUESTED, S.ADMITTED}),
    Kind.BUILD: frozenset({S.REQUESTED, S.ADMITTED, S.BUILDING}),
    Kind.DB_ADMIN: frozenset({S.REQUESTED, S.ADMITTED}),
}

# Маппинг TaskRun проекта на состояние операции портала.
TASK_RUN_MAP = {
    "queued": frozenset({S.REQUESTED, S.ADMITTED}),
    "running": frozenset({S.EXECUTING}),
    "succeeded": frozenset({S.SUCCEEDED}),
    "failed": frozenset({S.FAILED}),
    "cancelled": frozenset({S.CANCELLED}),
}


def can_transition(kind: Kind, src: State, dst: State) -> bool:
    return dst in TRANSITIONS[kind].get(src, frozenset())


def is_terminal(kind: Kind, state: State) -> bool:
    return not TRANSITIONS[kind].get(state, frozenset())


def _self_check() -> None:
    for kind, table in TRANSITIONS.items():
        for src, dsts in table.items():
            for dst in dsts:
                assert dst in table, f"{kind}: {dst} недостижим как источник"
    assert can_transition(Kind.DEPLOYMENT, S.DUMPING, S.EXPIRED)
    assert not can_transition(Kind.DEPLOYMENT, S.APPLYING, S.ABORTED)
    assert not can_transition(Kind.DEPLOYMENT, S.OPEN, S.RESTORING)
    assert can_transition(Kind.DEPLOYMENT, S.MANUAL_INTERVENTION, S.RESTORING)
    assert is_terminal(Kind.TASK, S.SUCCEEDED)
    for run_state, targets in TASK_RUN_MAP.items():
        assert targets <= set(TRANSITIONS[Kind.TASK]), run_state


if __name__ == "__main__":
    _self_check()
    print("states self-check OK")