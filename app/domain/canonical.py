"""Профиль канонизации CHKPZ-JCS-1. Единственная реализация для приёмника и фикстур.

Хеш считается от канонической формы РАЗОБРАННОГО объекта. Пробелы и порядок ключей
в транспорте не значимы. Нормализация Unicode не выполняется: NFC и NFD дают разные
хеши, отправитель обязан зафиксировать форму один раз.
"""
from __future__ import annotations

import hashlib
import json
import uuid

RECEIPT_NAMESPACE = uuid.UUID("a936fa14-3f39-4ffc-a326-3733e68bdcdc")
SAFE_INT = 2**53 - 1
MAX_EVENT_BYTES = 65536
MAX_DEPTH = 8


class ContractError(Exception):
    def __init__(self, code: str, field: str | None = None):
        super().__init__(code)
        self.code = code
        self.field = field


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ContractError("duplicate_json_key", key)
        out[key] = value
    return out


def _no_float(_literal: str):
    raise ContractError("schema_violation", "number")


def _no_constant(name: str):
    raise ContractError("schema_violation", name)


def parse_strict(raw: str | bytes):
    """Разбор с запретами профиля. Не выполняет бизнес-валидацию схемы."""
    if isinstance(raw, bytes):
        if len(raw) > MAX_EVENT_BYTES:
            raise ContractError("event_too_large")
        try:
            raw = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ContractError("invalid_unicode") from None
    return json.loads(
        raw,
        object_pairs_hook=_pairs,
        parse_float=_no_float,
        parse_constant=_no_constant,
    )


def _walk(node, depth: int = 0):
    if depth > MAX_DEPTH:
        raise ContractError("schema_violation", "depth")
    if isinstance(node, dict):
        for key, value in node.items():
            if not key.isascii():
                raise ContractError("non_ascii_key", key)
            _walk(value, depth + 1)
    elif isinstance(node, list):
        for value in node:
            _walk(value, depth + 1)
    elif isinstance(node, bool) or node is None:
        return
    elif isinstance(node, int):
        if not -SAFE_INT <= node <= SAFE_INT:
            raise ContractError("schema_violation", "integer")
    elif isinstance(node, str):
        try:
            node.encode("utf-8")
        except UnicodeEncodeError:
            raise ContractError("invalid_unicode") from None
    else:
        raise ContractError("schema_violation", type(node).__name__)


def canonical_bytes(obj) -> bytes:
    """Каноническая форма. Ключи ASCII, поэтому сортировка по code point совпадает
    с сортировкой RFC 8785 по UTF-16 code units."""
    _walk(obj)
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return text.encode("utf-8")


def payload_hash(obj) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def receipt_id(source_id: str, event_id: str) -> str:
    name = f"{source_id.lower()}:{event_id.lower()}"
    return str(uuid.uuid5(RECEIPT_NAMESPACE, name))


def check_batch_envelope(events: list) -> None:
    """Дубли event_id внутри конверта запрещены: отказ до обработки."""
    seen = set()
    for item in events:
        eid = item.get("event_id")
        if eid in seen:
            raise ContractError("batch_duplicate_event_id", "events")
        seen.add(eid)