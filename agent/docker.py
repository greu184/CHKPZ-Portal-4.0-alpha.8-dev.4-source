import json, os, re, subprocess, tempfile, hashlib
from agent.protocol import safe_name

class Docker:
    def run(self,args,limit=262144):
        # Fixed arguments assembled only from validated adapter-owned identifiers.
        with tempfile.TemporaryFile() as f:
            p=subprocess.Popen(["/usr/bin/docker",*args],shell=False,stdout=f,stderr=subprocess.DEVNULL,env={"PATH":"/usr/bin:/bin","HOME":"/nonexistent","DOCKER_HOST":"unix:///var/run/docker.sock"})
            try:
                import time
                end=time.monotonic()+10
                while p.poll() is None:
                    if time.monotonic()>end or f.tell()>limit: raise RuntimeError("docker_limit")
                    time.sleep(.05)
                if p.returncode or f.tell()>limit: raise RuntimeError("docker_unavailable")
                f.seek(0); return f.read(limit).decode("utf-8","replace")
            finally:
                if p.poll() is None: p.kill(); p.wait()
    def inventory(self):
        groups={}
        for line in self.run(["ps","-a","--no-trunc","--format","{{json .}}"]).splitlines():
            row=json.loads(line)
            labels=dict(x.split("=",1) for x in row.get("Labels","").split(",") if "=" in x)
            name=labels.get("com.docker.compose.project"); service=labels.get("com.docker.compose.service"); cid=row.get("ID","")
            if not safe_name(name) or not safe_name(service) or name.startswith("chkpz-core4") or not re.fullmatch("[0-9a-f]{64}",cid): continue
            group=groups.setdefault(name,{"compose_name":name,"candidate_id":hashlib.sha256(name.encode()).hexdigest(),"services":[]})
            image=row.get("Image","")
            if not re.fullmatch(r'[a-zA-Z0-9._/@:-]{1,200}',image): image="unknown"
            group["services"].append({"service_key":service,"container_id":cid,"state":row.get("State","unknown") if row.get("State") in ("running","exited","created","dead","paused","restarting") else "unknown","image_ref":image})
        for g in groups.values():
            g["services"].sort(key=lambda s:(s["service_key"],s["container_id"]))
            g["conflict"]=len({s["service_key"] for s in g["services"]})!=len(g["services"])
        return sorted(groups.values(),key=lambda g:g["compose_name"])
    def logs(self,cid,limit):
        if not re.fullmatch("[0-9a-f]{64}",cid): raise RuntimeError("bad_id")
        lines=self.run(["logs","--tail",str(limit),"--timestamps",cid]).splitlines()
        return [{"at":line.partition(" ")[0],"stream":"unknown","message":redact(line.partition(" ")[2])[:4096]} for line in lines[-limit:]]
def redact(s):
    return re.sub(r'(?i)(password|passwd|token|secret|authorization|api[_-]?key)\s*[:=]\s*[^\s,;]+',r'\1=[REDACTED]',s)

def quantity(value):
    m=re.fullmatch(r'([0-9.]+)\s*([kKMGT]?i?B)',value.strip())
    if not m: raise ValueError()
    unit=m[2]; power={"B":0,"k":1,"K":1,"M":2,"G":3,"T":4}.get(unit[0])
    return float(m[1])*(1024 if "i" in unit else 1000)**power

def stats(self):
    result={}
    for line in self.run(["stats","--no-stream","--no-trunc","--format","{{json .}}"]).splitlines():
        d=json.loads(line); cid=d.get("ID","")
        if not re.fullmatch("[0-9a-f]{64}",cid): continue
        try:
            result[cid]={"cpu":float(d["CPUPerc"].rstrip("%"))/100,"working":quantity(d["MemUsage"].split("/")[0]),"net":[quantity(x) for x in d["NetIO"].split("/")],"io":[quantity(x) for x in d["BlockIO"].split("/")]}
        except (ValueError,KeyError,TypeError): continue
    return result
Docker.stats=stats
