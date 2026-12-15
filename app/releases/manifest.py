"""Typed source snapshot manifest; no executable Compose supplied by archives."""
import re
from typing import Literal
from pydantic import Field,model_validator
import yaml
from app.storage.settings import Strict,Manifest,KEY

class Port(Strict):
    container:int=Field(ge=1,le=65535)
    host:int|None=Field(default=None,ge=1024,le=65535)
    protocol:Literal["tcp","udp"]="tcp"


class SourceManifest(Strict):
    version:Literal[1]=1
    settings:Manifest=Field(default_factory=Manifest)
    template:Literal["python-asgi","python-flask","static","custom"]
    base_digest:str=Field(pattern=r"^sha256:[0-9a-f]{64}$")
    profile_rev:int=Field(default=1,ge=1)
    ports:list[Port]=Field(default_factory=list,max_length=20)
    healthcheck:str|None=Field(default=None,pattern=r"^/[A-Za-z0-9_./-]{0,120}$")
    volumes:list[str]=Field(default_factory=list,max_length=20)
    @model_validator(mode="after")
    def unique(self):
        ports=[(p.host,p.protocol) for p in self.ports if p.host is not None]
        if len(set(ports))!=len(ports) or len(set(self.volumes))!=len(self.volumes):
            raise ValueError("duplicate reservation")
        if any(not re.fullmatch(KEY,x) for x in self.volumes):
            raise ValueError("invalid volume reference")
        return self


class Loader(yaml.SafeLoader):
    def compose_node(self,parent,index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML alias forbidden")
        return super().compose_node(parent,index)
    def construct_mapping(self,node,deep=False):
        pairs=self.construct_pairs(node,deep=deep)
        result={}
        for k,v in pairs:
            if not isinstance(k,str) or k in result:
                raise ValueError("duplicate or invalid key")
            result[k]=v
        return result


def load_manifest(raw):
    try:
        return SourceManifest.model_validate(yaml.load(raw,Loader=Loader))
    except (ValueError,TypeError,yaml.YAMLError,RecursionError):
        raise ValueError("invalid_project_manifest") from None


def preview(m):
    base={"python-asgi":"python:3.12-slim","python-flask":"python:3.12-slim","static":"nginx:alpine"}.get(m.template)
    if base is None:
        dockerfile=None
    else:
        dockerfile="FROM "+base+"@"+m.base_digest+"\nWORKDIR /app\nCOPY . /app\n"
    return {"dockerfile_preview":dockerfile,"compose_metadata":{"ports":[p.model_dump() for p in m.ports],
             "volumes":m.volumes,"healthcheck":m.healthcheck},"custom_review_required":m.template=="custom",
             "deployment_allowed":False}
