from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal
import re

class Workload(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    tenant:str=Field(pattern=r"^[a-z][a-z0-9-]{0,19}$")
    app:str=Field(pattern=r"^[a-z][a-z0-9-]{0,22}$")
    repo_url:str=Field(pattern=r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$")
    revision:str=Field(default="main",pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,80}$")
    image:str=Field(pattern=r"^[a-z0-9][a-z0-9./:_-]+@sha256:[a-f0-9]{64}$")
    release:str=Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    strategy:Literal["canary","bluegreen"]="canary"
    min_replicas:int=Field(default=4,ge=2,le=40)
    max_replicas:int=Field(default=8,ge=2,le=60)
    cpu_request_m:int=Field(default=250,ge=100,le=16000)
    cpu_limit_m:int=Field(default=1000,ge=100,le=32000)
    memory_request_mib:int=Field(default=256,ge=64,le=65536)
    memory_limit_mib:int=Field(default=512,ge=64,le=131072)
    gpu:int=Field(default=0,ge=0,le=8)
    quota_cpu_m:int=Field(default=24000,ge=1000,le=2000000)
    quota_memory_mib:int=Field(default=16384,ge=512,le=4000000)
    quota_gpu:int=Field(default=0,ge=0,le=1000)
    read_group:str=Field(pattern=r"^aisx:[a-z][a-z0-9-]{0,40}:readers$")
    secret_arn:str|None=None
    secret_region:str|None=None
    demo_fail_analysis:bool=False
    @property
    def namespace(self): return f"aisx-{self.tenant}-{self.app}"
    @property
    def peak(self): return 2*self.max_replicas+2
    @model_validator(mode="after")
    def check(self):
        if self.tenant.endswith("-") or self.app.endswith("-") or self.read_group!=f"aisx:{self.tenant}:readers": raise ValueError("invalid namespace or tenant reader group")
        if ".." in self.revision or self.revision.endswith("/") or "//" in self.revision: raise ValueError("unsafe revision")
        if self.min_replicas>self.max_replicas or self.cpu_request_m>self.cpu_limit_m or self.memory_request_mib>self.memory_limit_mib: raise ValueError("requests and replica ranges must be ordered")
        if self.strategy=="canary" and self.min_replicas<4: raise ValueError("basic canary requires at least 4 replicas")
        if self.peak*self.cpu_limit_m>self.quota_cpu_m or self.peak*self.memory_limit_mib>self.quota_memory_mib or self.peak*self.gpu>self.quota_gpu: raise ValueError("quota cannot accommodate conservative rollout surge")
        if bool(self.secret_arn)!=bool(self.secret_region): raise ValueError("secret ARN and region required together")
        if self.secret_arn:
            pattern=rf"arn:aws:secretsmanager:{re.escape(self.secret_region)}:[0-9]{{12}}:secret:aisx/{re.escape(self.namespace)}/[A-Za-z0-9_+=.@-]+-[A-Za-z0-9]{{6}}"
            if not re.fullmatch(r"[a-z]{2}-[a-z]+-[0-9]", self.secret_region) or not re.fullmatch(pattern,self.secret_arn): raise ValueError("secret must be exact ARN in workload namespace path")
        return self
