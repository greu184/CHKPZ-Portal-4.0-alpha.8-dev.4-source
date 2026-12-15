"""Strict manifest v1 and settings validation; only secret UUID references are admitted."""
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from uuid import UUID
from typing import Literal, Any
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.domain.canonical import canonical_bytes, payload_hash

KEY=r"^[a-z][a-z0-9_]{0,63}$"
SECRET_NAME=re.compile(r"(password|passwd|token|credential|secret|api_key|private_key)",re.I)


class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)


class Setting(Strict):
    key:str=Field(pattern=KEY)
    type:Literal["string","int","bool","enum","url","path","secret"]
    label:str=Field(min_length=1,max_length=120)
    help:str=Field(default="",max_length=500)
    required:bool=True
    restart_required:bool=True
    default:Any=None
    minimum:int|None=None
    maximum:int|None=None
    max_length:int=Field(default=1024,ge=1,le=4096)
    choices:list[str]=Field(default_factory=list,max_length=100)
    @model_validator(mode="after")
    def constraints(self):
        if SECRET_NAME.search(self.key) and self.type!="secret":
            raise ValueError("secret field must use secret reference")
        if self.type=="enum" and (not self.choices or len(set(self.choices))!=len(self.choices)):
            raise ValueError("invalid choices")
        if self.minimum is not None and self.maximum is not None and self.minimum>self.maximum:
            raise ValueError("invalid range")
        if self.type=="secret" and self.default is not None:
            raise ValueError("secret default prohibited")
        if self.default is not None:
            value(self,self.default)
        return self


class Manifest(Strict):
    version:Literal[1]=1
    settings:list[Setting]=Field(default_factory=list,max_length=100)
    @model_validator(mode="after")
    def unique(self):
        if len({x.key for x in self.settings})!=len(self.settings):
            raise ValueError("duplicate setting")
        if len(canonical_bytes(self.model_dump()))>65536:
            raise ValueError("schema too large")
        return self


def value(field,v):
    if v is None and not field.required:
        return None
    kind=field.type
    if kind=="bool" and type(v) is bool:
        return v
    if kind=="int" and type(v) is int and -(2**53-1)<=v<=2**53-1:
        if (field.minimum is None or v>=field.minimum) and (field.maximum is None or v<=field.maximum):
            return v
    if kind=="secret" and isinstance(v,dict) and set(v)=={"secret_version_id"}:
        if isinstance(v["secret_version_id"],str) and str(UUID(v["secret_version_id"]))==v["secret_version_id"]:
            return v
    if kind in ("string","enum","url","path") and type(v) is str and len(v)<=field.max_length and not any(ord(c)<32 for c in v):
        if kind=="string":
            return v
        if kind=="enum" and v in field.choices:
            return v
        if kind=="url":
            u=urlsplit(v)
            if u.scheme in ("http","https") and u.hostname and not u.username and not u.password and not u.query and not u.fragment:
                return v
        if kind=="path":
            p=PurePosixPath(v)
            if v and not p.is_absolute() and ".." not in p.parts and "\\" not in v and str(p)==v and v!=".":
                return v
    raise ValueError("invalid setting")


def validate_values(manifest,values):
    keys={f.key for f in manifest.settings}
    if set(values)-keys:
        raise ValueError("unknown setting")
    result={}
    for f in manifest.settings:
        v=values.get(f.key,f.default)
        result[f.key]=value(f,v)
    if len(canonical_bytes(result))>65536:
        raise ValueError("config too large")
    return result


def checksum(obj):
    return payload_hash(obj)


def masked(values,manifest):
    secret_keys={f.key for f in manifest.settings if f.type=="secret"}
    return {k:("••••••" if k in secret_keys and v else v) for k,v in values.items()}
