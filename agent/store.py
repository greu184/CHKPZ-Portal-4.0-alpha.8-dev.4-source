import sqlite3, json, threading, uuid, hashlib, time, os, shutil
from datetime import datetime, timezone
from agent.protocol import Error, now, timestamp, validate
from app.domain.states import Kind, State, can_transition

class Store:
    def __init__(self,path,adapter):
        self.adapter=adapter; self.lock=threading.RLock()
        self.db=sqlite3.connect(path,check_same_thread=False); self.db.row_factory=sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS commands(id TEXT PRIMARY KEY, scope TEXT UNIQUE, body TEXT, state TEXT, seq INTEGER, accepted TEXT, updated TEXT,result TEXT,error TEXT);
        CREATE TABLE IF NOT EXISTS steps(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT,state TEXT,at TEXT,code TEXT);
        CREATE TABLE IF NOT EXISTS bindings(project TEXT PRIMARY KEY,compose TEXT UNIQUE,services TEXT);
        CREATE TABLE IF NOT EXISTS observations(seq INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT,data TEXT);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('agent_id',?)",(str(uuid.uuid4()),))
        self.agent_id=self.db.execute("SELECT value FROM meta WHERE key='agent_id'").fetchone()[0]
        from agent.metrics import Metrics
        self.metrics=Metrics(os.path.join(os.path.dirname(path),"metrics.sqlite"))
        from agent.host_metrics import HostMonitor
        self.host_monitor=HostMonitor(os.path.join(os.path.dirname(path),"host-metrics.sqlite"))
        self.groups=[]; self.revision=""; self.observed=None; self.stale=True
    def refresh(self):
        try: groups=self.adapter.inventory()
        except Exception: self.stale=True; return False
        self.groups=groups; self.revision=hashlib.sha256(json.dumps(groups,sort_keys=True).encode()).hexdigest(); self.observed=now(); self.stale=False
        return True
    def stale_now(self): return self.stale or not self.observed or (datetime.now(timezone.utc)-timestamp(self.observed)).total_seconds()>90
    def inventory(self,offset,limit):
        bound={r["compose"]:r["project"] for r in self.db.execute("SELECT * FROM bindings")}
        rows=[dict(g,observed_at=self.observed,binding_project_id=bound.get(g["compose_name"])) for g in self.groups]
        return dict(agent_id=self.agent_id,inventory_revision=self.revision,observed_at=self.observed,stale=self.stale_now(),items=rows[offset:offset+limit],next_cursor=str(offset+limit) if len(rows)>offset+limit else None)
    def candidate(self,c):
        t=c["target"]
        if self.stale_now(): raise Error(503,"dependency_unavailable")
        g=next((g for g in self.groups if g["candidate_id"]==t["candidate_id"] and g["compose_name"]==t["expected_compose_name"]),None)
        if not g or g.get("conflict") or t["inventory_revision"]!=self.revision: raise Error(409,"conflict")
        for r in self.db.execute("SELECT * FROM bindings WHERE project=? OR compose=?",(c["project_id"],g["compose_name"])):
            if (r["project"],r["compose"])!=(c["project_id"],g["compose_name"]): raise Error(409,"conflict")
        return g
    def step(self,cid,state,code=None,result=None):
        row=self.db.execute("SELECT * FROM commands WHERE id=?",(cid,)).fetchone()
        if row and not can_transition(Kind.TASK,State(row["state"]),State(state)): raise RuntimeError("invalid_transition")
        at=now(); seq=self.db.execute("INSERT INTO steps(id,state,at,code) VALUES(?,?,?,?)",(cid,state,at,code)).lastrowid
        if row: self.db.execute("UPDATE commands SET state=?,seq=?,updated=?,result=?,error=? WHERE id=?",(state,seq,at,json.dumps(result),json.dumps({"code":code} if code else None),cid))
        return seq
    def accept(self,c):
        c=validate(c); cid=c["command_id"]; scope=json.dumps([c["actor_id"],c["project_id"],c["idempotency_key"]])
        existing=self.db.execute("SELECT * FROM commands WHERE id=? OR scope=?",(cid,scope)).fetchone()
        if existing:
            if json.loads(existing["body"])!=c: raise Error(409,"conflict")
            seq=self.db.execute("SELECT min(seq) FROM steps WHERE id=?",(cid,)).fetchone()[0]
            return 200,dict(command_id=cid,state="requested",seq=seq,accepted_at=existing["accepted"],duplicate=True)
        if c["command_type"]=="registry.bind": self.candidate(c)
        if self.db.execute("SELECT count(*) FROM commands WHERE state IN ('requested','admitted','executing')").fetchone()[0]>=200: raise Error(429,"capacity")
        with self.db:
            seq=self.step(cid,"requested"); at=now()
            self.db.execute("INSERT INTO commands VALUES(?,?,?,?,?,?,?,?,?)",(cid,scope,json.dumps(c),"requested",seq,at,at,"null","null"))
        return 202,dict(command_id=cid,state="requested",seq=seq,accepted_at=at,duplicate=False)
    def get(self,cid):
        r=self.db.execute("SELECT * FROM commands WHERE id=?",(cid,)).fetchone()
        if not r: raise Error(404,"unknown")
        c=json.loads(r["body"]); return dict(command_id=cid,kind=c["kind"],command_type=c["command_type"],project_id=c["project_id"],state=r["state"],seq=r["seq"],accepted_at=r["accepted"],updated_at=r["updated"],result=json.loads(r["result"]),error=json.loads(r["error"]))
    def steps(self,cid,after,limit):
        self.get(cid)
        items=[dict(seq=r["seq"],state=r["state"],step=r["state"],at=r["at"],result_code=r["code"]) for r in self.db.execute("SELECT * FROM steps WHERE id=? AND seq>? ORDER BY seq LIMIT ?",(cid,after,limit))]
        return dict(items=items,next_after_seq=items[-1]["seq"] if items else after)
    def work(self):
        for r in self.db.execute("SELECT * FROM commands WHERE state IN ('requested','admitted','executing') ORDER BY seq LIMIT 20").fetchall():
            c=json.loads(r["body"]); cid=r["id"]
            if r["state"]=="executing":
                with self.db: self.step(cid,"failed","interrupted")
                continue
            with self.db:
                if timestamp(c["expires_at"])<=datetime.now(timezone.utc): self.step(cid,"expired","expired"); continue
                if r["state"]=="requested": self.step(cid,"admitted")
            with self.db:
                if timestamp(c["expires_at"])<=datetime.now(timezone.utc): self.step(cid,"expired","expired"); continue
                self.step(cid,"executing")
            try:
                if not self.refresh(): raise Error(503,"dependency_unavailable")
                with self.db:
                    if c["command_type"]=="registry.bind":
                        g=self.candidate(c)
                        self.db.execute("INSERT OR IGNORE INTO bindings VALUES(?,?,?)",(c["project_id"],g["compose_name"],json.dumps([s["service_key"] for s in g["services"]])))
                        result={"compose_name":g["compose_name"],"project_id":c["project_id"]}
                    else: result={"inventory_revision":self.revision}
                    self.step(cid,"succeeded",result=result)
            except Error as e:
                with self.db: self.step(cid,"failed",e.code)
    def collect(self):
        self.refresh()
        groups=None if self.stale_now() else [{"name":g["compose_name"],"running":sum(x["state"]=="running" for x in g["services"]),"total":len(g["services"])} for g in self.groups][:200]
        try: self.host_monitor.collect(groups)
        except Exception: pass
        if not self.stale_now():
            try:
                bs=[(b["project"],b["compose"],json.loads(b["services"])) for b in self.db.execute("SELECT * FROM bindings")]
                if bs: self.metrics.collect(bs,self.groups,self.adapter.stats())
            except Exception: pass
        with self.db:
            for b in self.db.execute("SELECT * FROM bindings").fetchall():
                g=next((g for g in self.groups if g["compose_name"]==b["compose"]),None)
                services=[]; status="unknown"; expected=json.loads(b["services"])
                if not self.stale_now():
                    for key in expected:
                        s=next((s for s in g["services"] if s["service_key"]==key),None) if g and not g.get("conflict") else None
                        services.append(dict(service_key=key,container_id=s["container_id"] if s else None,status=s["state"] if s else "unknown",required=True,health="unknown",observed_at=self.observed))
                    n=sum(s["status"]=="running" for s in services)
                    status="running" if n==len(expected) and n else "partial" if n else "stopped" if all(s["status"]=="exited" for s in services) else "unavailable"
                data=dict(project_id=b["project"],observed_at=now(),status=status,services=services,source="docker",reason="docker_unavailable" if self.stale_now() else None)
                self.db.execute("INSERT INTO observations(project,data) VALUES(?,?)",(b["project"],json.dumps(data)))
            self.db.execute("DELETE FROM observations WHERE seq < (SELECT max(seq)-20000 FROM observations)")
    def latest(self,p):
        r=self.db.execute("SELECT * FROM observations WHERE project=? ORDER BY seq DESC LIMIT 1",(p,)).fetchone()
        if not r: return dict(project_id=p,observed_at=None,status="unknown",services=[],source="docker",reason="no_observation")
        d=dict(json.loads(r["data"]),seq=r["seq"])
        if self.stale_now() or (datetime.now(timezone.utc)-timestamp(d["observed_at"])).total_seconds()>90: d.update(last_known_status=d["status"],status="unknown",reason="stale")
        return d
    def observations(self,after,limit):
        rows=self.db.execute("SELECT * FROM observations WHERE seq>? ORDER BY seq LIMIT ?",(after,limit+1)).fetchall()
        items=[dict(json.loads(r["data"]),seq=r["seq"]) for r in rows[:limit]]
        return dict(agent_id=self.agent_id,items=items,next_after_seq=items[-1]["seq"] if items else after,has_more=len(rows)>limit)
