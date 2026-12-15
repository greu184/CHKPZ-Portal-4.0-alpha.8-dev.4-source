import re, uuid
from datetime import datetime, timezone
from app.domain.canonical import payload_hash, ContractError

def now(): return datetime.now(timezone.utc).isoformat()
def timestamp(value):
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.utcoffset() is None or t.utcoffset().total_seconds()!=0: raise ValueError()
    return t
def valid_uuid(value):
    return isinstance(value,str) and str(uuid.UUID(value))==value
def safe_name(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}',value))
class Error(Exception):
    def __init__(self,status,code): self.status=status; self.code=code

def validate(c):
    try:
        assert set(c)==set("command_id actor_id kind command_type project_id issued_at expires_at idempotency_key target payload_hash".split())
        assert valid_uuid(c["command_id"]) and valid_uuid(c["actor_id"])
        assert c["kind"]=="task"
        assert isinstance(c["idempotency_key"],str) and 1<=len(c["idempotency_key"])<=128
        assert timestamp(c["issued_at"])<timestamp(c["expires_at"])
        assert c["payload_hash"]==payload_hash({k:v for k,v in c.items() if k!="payload_hash"})
        t=c["target"]
        if c["command_type"]=="inventory.refresh": assert t=={} and c["project_id"] is None
        elif c["command_type"]=="registry.bind":
            assert valid_uuid(c["project_id"]) and set(t)=={"candidate_id","expected_compose_name","inventory_revision"}
            assert safe_name(t["expected_compose_name"])
            assert all(isinstance(t[k],str) and re.fullmatch('[0-9a-f]{64}',t[k]) for k in ("candidate_id","inventory_revision"))
        else: raise ValueError()
    except (AssertionError,ValueError,TypeError,KeyError,AttributeError,ContractError): raise Error(422,"validation_error")
    return c
