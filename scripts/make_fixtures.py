#!/usr/bin/env python3
"""Генератор контрактных фикстур. Эталон — app/domain/canonical.py.

    python scripts/make_fixtures.py --check     # самопроверка
    python scripts/make_fixtures.py             # пишет build/chkpz-contract-fixtures.json

Хеши и receipt_id вычисляются, а не задаются вручную. canonical_hex хранится рядом
с текстом, чтобы 1С-адаптер сверялся побайтово.
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app.domain.canonical import (  # noqa: E402
    ContractError, canonical_bytes, check_batch_envelope, parse_strict,
    payload_hash, receipt_id,
)

SOURCE_ID = "219da467-a0b7-436f-8e0c-ba714229c4cf"

BASE = {
    "event_id": "c00b71dc-2a36-4e1e-87ee-b98cc2b86450",
    "occurred_at": "2026-12-11T02:00:00Z",
    "kind": "event",
    "code": "sync.failed",
    "severity": "ERROR",
    "message": "Ошибка 1С",
    "details": {"count": 2, "note": 'Строка "А"\nБ', "ratio": "1.25", "retry": False},
}
VAR_TOP = dict(reversed(list(BASE.items())))
VAR_NESTED = dict(BASE, details=dict(reversed(list(BASE["details"].items()))))
VAR_ESCAPED = json.dumps(BASE, ensure_ascii=True, indent=2)
VAR_SPACED = json.dumps(BASE, ensure_ascii=False, indent=4, sort_keys=False)

HEARTBEAT = {
    "event_id": "0d5a4a52-7d3e-4a1e-9c11-2b6f0a9d7c31",
    "occurred_at": "2026-12-11T02:00:05Z",
    "kind": "heartbeat", "code": "application.heartbeat", "severity": "INFO",
    "version": "1.2.0", "config_revision": 7,
}
TASK_REQUEST = {
    "event_id": "6f2c1b90-4a77-4d55-8e21-9b3c5d7e8f10",
    "occurred_at": "2026-12-11T02:00:10Z",
    "kind": "task_request", "code": "task.requested", "severity": "INFO",
    "task_key": "sync.run", "expires_at": "2026-12-11T03:00:10Z",
    "correlation_id": "run-123",
}
TASK_RESULT = {
    "event_id": "b7e3d4c5-1a2b-4c3d-9e8f-0a1b2c3d4e5f",
    "occurred_at": "2026-12-11T02:05:10Z",
    "kind": "task_result", "code": "task.completed", "severity": "INFO",
    "operation_id": "01936f2e-8c3a-7b41-9f52-6d7e8a9b0c1d",
    "result_status": "succeeded", "result_code": "ok",
    "duration_ms": 310000, "counters": {"processed": 120, "failed": 0},
    "correlation_id": "run-123",
}
NFD = dict(BASE, message="Ошибка\u0306 1С")  # другая последовательность, тот же вид

NEGATIVE = [
    ("neg.duplicate_key",
     '{"event_id":"c00b71dc-2a36-4e1e-87ee-b98cc2b86450",'
     '"event_id":"c00b71dc-2a36-4e1e-87ee-b98cc2b86450"}', 400, "duplicate_json_key"),
    ("neg.float_in_details", '{"details":{"ratio":1.25}}', 422, "schema_violation"),
    ("neg.int_out_of_range", '{"details":{"count":9007199254740992}}', 422, "schema_violation"),
    ("neg.non_ascii_key", '{"details":{"счёт":1}}', 422, "non_ascii_key"),
    ("neg.lone_surrogate", '{"message":"\\ud800"}', 400, "invalid_unicode"),
]
SEMANTIC_NEGATIVE = [
    ("neg.string_too_long", dict(BASE, details={"note": "x" * 257}), 422, "schema_violation"),
    ("neg.payload_conflict", dict(BASE, message="Другое сообщение"), 409, "payload_conflict"),
    ("neg.expired_task_request",
     dict(TASK_REQUEST, expires_at="2020-01-01T00:00:00Z"), 422, "expired_request"),
    ("neg.unknown_event_code", dict(BASE, code="not.registered"), 422, "unknown_event_code"),
]


def positive(obj, ident, variants=None, status=202, state="pending"):
    raw = canonical_bytes(obj)
    return {
        "id": ident, "source_id": SOURCE_ID,
        "input_variants": variants if variants is not None else [obj],
        "canonical_utf8": raw.decode("utf-8"),
        "canonical_hex": raw.hex(),
        "canonical_bytes": len(raw),
        "sha256": payload_hash(obj),
        "receipt_id": receipt_id(SOURCE_ID, obj["event_id"]),
        "expected": {"http_status": status, "receipt_state": state},
    }


def self_check() -> None:
    variants = [BASE, VAR_TOP, VAR_NESTED, parse_strict(VAR_ESCAPED), parse_strict(VAR_SPACED)]
    assert len({payload_hash(v) for v in variants}) == 1, "варианты изменили хеш"
    assert payload_hash(BASE) != payload_hash(NFD), "NFC/NFD обязаны различаться"
    assert canonical_bytes(parse_strict(canonical_bytes(BASE))) == canonical_bytes(BASE)
    assert receipt_id(SOURCE_ID, BASE["event_id"]) == receipt_id(
        SOURCE_ID.upper(), BASE["event_id"].upper())
    for ident, raw, _status, code in NEGATIVE:
        try:
            payload_hash(parse_strict(raw))
        except ContractError as exc:
            assert exc.code == code, (ident, exc.code, code)
        else:
            raise AssertionError("ожидался отказ: " + ident)
    try:
        check_batch_envelope([BASE, VAR_TOP])
    except ContractError as exc:
        assert exc.code == "batch_duplicate_event_id"
    else:
        raise AssertionError("дубль в конверте не отклонён")


def build():
    return {
        "fixture_version": "2.0.0",
        "profile": {
            "name": "CHKPZ-JCS-1", "base": "RFC 8785 (subset)",
            "rules": [
                "ASCII object keys only", "no Unicode normalization",
                "integers within +/-(2^53-1)", "decimals as strings",
                "reject duplicate keys, lone surrogates, non-integer numbers",
                "-0 normalized to 0",
                "hash over canonical form of parsed object",
                "transport whitespace and key order are not significant",
            ],
            "hash": "sha256(canonical_utf8_bytes)",
            "receipt": {"algorithm": "UUIDv5",
                        "namespace": "a936fa14-3f39-4ffc-a326-3733e68bdcdc",
                        "name": "lower(source_id) + ':' + lower(event_id)"},
        },
        "positive": [
            positive(BASE, "event.basic",
                     [BASE, VAR_TOP, VAR_NESTED, parse_strict(VAR_ESCAPED), parse_strict(VAR_SPACED)]),
            positive(BASE, "event.replay", status=200, state="processed"),
            positive(HEARTBEAT, "heartbeat.basic"),
            positive(TASK_REQUEST, "task_request.basic"),
            positive(TASK_RESULT, "task_result.basic"),
        ],
        "negative_parser": [
            {"id": i, "raw_json": r, "expected": {"http_status": s, "error_code": c}}
            for i, r, s, c in NEGATIVE
        ],
        "negative_semantic": [
            {"id": i, "payload": p, "expected": {"http_status": s, "error_code": c}}
            for i, p, s, c in SEMANTIC_NEGATIVE
        ],
        "normalization_pair": {"nfc_sha256": payload_hash(BASE), "nfd_sha256": payload_hash(NFD)},
        "batch": {
            "id": "batch.partial",
            "note": "квота исчерпана на 7-м элементе: 1-6 -> 202, 7-20 -> 429; повтор только 14",
            "envelope_max_items": 100, "envelope_max_bytes": 1048576,
            "effective_max_items_at_64kib": 16, "overall_http_status": 200,
            "duplicate_event_id_in_envelope": 400,
        },
        "sizing": {
            "source_quota_bytes": 104857600, "sender_buffer_bytes": 33554432,
            "at_1kib": {"receiver_events": 102400, "hours_at_5ps": 5.69,
                        "max_ps_for_24h": 1.19, "sender_events": 32768,
                        "sender_hours_at_5ps": 1.82, "sender_max_ps_for_24h": 0.379},
            "drain_formula": "backlog / (rate_limit - arrival_rate)",
        },
    }


if __name__ == "__main__":
    self_check()
    if "--check" in sys.argv:
        print("fixtures self-check OK")
    else:
        out = pathlib.Path("build")
        out.mkdir(exist_ok=True)
        path = out / "chkpz-contract-fixtures.json"
        path.write_text(json.dumps(build(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
        print("written", path)