"""Validate the frozen contract without duplicating canonicalization."""
import datetime as dt
import json
import re
import uuid
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from app.domain.canonical import parse_strict, canonical_bytes, ContractError

SPEC = yaml.safe_load((Path(__file__).resolve().parents[2] / "contracts/chkpz-ingest-v1.yaml").read_text())
VALIDATOR = Draft202012Validator(SPEC["components"]["schemas"]["Event"], format_checker=FormatChecker())


def event_id(value):
    if not isinstance(value, str) or len(value) != 36:
        raise ValueError("uuid")
    return str(uuid.UUID(value))


def decode(raw):
    try:
        obj = parse_strict(raw.decode("utf-8"))
        canonical_bytes(obj)
        return obj
    except UnicodeError:
        raise ContractError("invalid_unicode") from None
    except (ValueError, RecursionError):
        raise ContractError("invalid_envelope") from None


def timestamp(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})",value):
        raise ContractError("schema_violation")
    try:
        return dt.datetime.fromisoformat(value.upper().replace("Z","+00:00")).timestamp()
    except ValueError:
        raise ContractError("schema_violation") from None


def validate(event, schemas, now):
    if not VALIDATOR.is_valid(event):
        raise ContractError("schema_violation")
    timestamp(event["occurred_at"])
    if "expires_at" in event:
        timestamp(event["expires_at"])
    if "operation_id" in event:
        try:
            event_id(event["operation_id"])
        except ValueError:
            raise ContractError("schema_violation") from None
    if event["code"] not in schemas:
        raise ContractError("unknown_event_code")
    if not Draft202012Validator(schemas[event["code"]]).is_valid(event.get("details", {})):
        raise ContractError("schema_violation")
    if event["kind"] == "task_request":
        if timestamp(event["expires_at"]) <= now:
            raise ContractError("expired_request")
        # Task execution is not enabled at this stage.
        raise ContractError("task_not_allowed")


def envelope(obj):
    if not isinstance(obj, dict) or set(obj) != {"events"} or not isinstance(obj["events"], list) or not obj["events"]:
        raise ContractError("invalid_envelope")
    if len(obj["events"]) > 100:
        raise ContractError("batch_too_many_items")
    seen = set()
    for item in obj["events"]:
        try:
            eid = event_id(item["event_id"])
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ContractError("invalid_envelope") from None
        if eid in seen:
            raise ContractError("batch_duplicate_event_id")
        seen.add(eid)
    return obj["events"]

def wire_sizes(raw):
    """Measure each array element in the validated one-key JSON envelope."""
    text=raw.decode("utf-8")
    decoder=json.JSONDecoder()
    pos=1+len(text)-len(text.lstrip())
    while text[pos].isspace():
        pos+=1
    _,pos=decoder.raw_decode(text,pos)  # only key: events (possibly escaped)
    while text[pos].isspace() or text[pos]==":":
        pos+=1
    pos+=1  # opening bracket
    sizes=[]
    while True:
        while text[pos].isspace() or text[pos]==",":
            pos+=1
        if text[pos]=="]":
            return sizes
        start=pos
        _,pos=decoder.raw_decode(text,pos)
        sizes.append(len(text[start:pos].encode("utf-8")))
