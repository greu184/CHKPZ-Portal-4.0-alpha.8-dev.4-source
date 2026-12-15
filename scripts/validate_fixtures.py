#!/usr/bin/env python3
"""Валидация сгенерированных фикстур против схемы Event из канонической спеки."""
import json, pathlib, sys
import yaml
from jsonschema import Draft202012Validator

spec = yaml.safe_load(pathlib.Path("contracts/chkpz-ingest-v1.yaml").read_text(encoding="utf-8"))
schema = dict(spec["components"]["schemas"]["Event"])
schema["components"] = spec["components"]
validator = Draft202012Validator(schema)
data = json.loads(pathlib.Path("build/chkpz-contract-fixtures.json").read_text(encoding="utf-8"))
errors = 0
for case in data["positive"]:
    for variant in case["input_variants"]:
        for err in validator.iter_errors(variant):
            print("FAIL", case["id"], err.message); errors += 1
for case in data["negative_semantic"]:
    if case["id"] in ("neg.payload_conflict", "neg.expired_task_request", "neg.unknown_event_code"):
        continue  # семантика вне JSON Schema
    if not list(validator.iter_errors(case["payload"])):
        print("FAIL ожидался отказ схемы:", case["id"]); errors += 1
print("fixture validation errors:", errors)
sys.exit(1 if errors else 0)