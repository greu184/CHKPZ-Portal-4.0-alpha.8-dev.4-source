from datetime import datetime, timezone, timedelta
from agent.protocol import Error
FIELDS=("cpu_cores_avg","cpu_host_pct_avg","memory_working_set_bytes_avg","memory_raw_bytes_avg","net_rx_bytes_per_sec_avg","net_tx_bytes_per_sec_avg","io_read_bytes_per_sec_avg","io_write_bytes_per_sec_avg")
def gaps(agent_id,window):
    sizes={"1h":(3600,30),"24h":(86400,600),"7d":(604800,3600),"30d":(2592000,14400)}
    if window not in sizes: raise Error(422,"validation_error")
    duration,bucket=sizes[window]; end=datetime.fromtimestamp((int(datetime.now(timezone.utc).timestamp())//bucket+1)*bucket,timezone.utc); start=end-timedelta(seconds=duration)
    items=[]
    for i in range(duration//bucket):
        a=start+timedelta(seconds=i*bucket)
        items.append(dict(**{"from":a.isoformat(),"to":(a+timedelta(seconds=bucket)).isoformat()},samples=0,expected_samples=bucket//30,coverage=0,**dict.fromkeys(FIELDS)))
    return dict(agent_id=agent_id,observed_at=end.isoformat(),window=window,bucket_seconds=bucket,coverage=0,items=items,next_cursor=None)

import sqlite3, json, time, os
class Metrics:
    def __init__(self,path):
        self.db=sqlite3.connect(path,check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL"); self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS samples(project TEXT,ts INTEGER,data TEXT,PRIMARY KEY(project,ts))")
        self.db.execute("CREATE TABLE IF NOT EXISTS aggregates(project TEXT,ts INTEGER,data TEXT,PRIMARY KEY(project,ts))")
        self.previous={}
    def collect(self,bindings,groups,stats):
        now=int(time.time()); tick=now//30*30
        with self.db:
            for p,name,required in bindings:
                g=next((g for g in groups if g["compose_name"]==name and not g.get("conflict")),None)
                ids=tuple(sorted(s["container_id"] for s in g["services"] if s["service_key"] in required)) if g else ()
                if len(ids)!=len(required) or not all(i in stats for i in ids): continue
                ds=[stats[i] for i in ids]; cpu=sum(d["cpu"] for d in ds); work=sum(d["working"] for d in ds)
                counters=[sum(d[k][j] for d in ds) for k in ("net","io") for j in (0,1)]
                old=self.previous.get(p); rates=[None]*4
                if old and old[0]==ids and 0<now-old[1]<=90:
                    rates=[(a-b)/(now-old[1]) if a>=b else None for a,b in zip(counters,old[2])]
                self.previous[p]=(ids,now,counters)
                vals=[cpu,cpu*100/max(1,os.cpu_count() or 1),work,None,*rates]
                self.db.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?)",(p,tick,json.dumps(vals)))
                hour=tick//3600*3600
                existing=self.db.execute("SELECT data FROM aggregates WHERE project=? AND ts=?",(p,hour)).fetchone()
                acc=json.loads(existing[0]) if existing else {"samples":0,"fields":[[0,0,None] for _ in FIELDS]}
                acc["samples"]+=1
                for a,val in zip(acc["fields"],vals):
                    if val is not None: a[0]+=1;a[1]+=val;a[2]=val if a[2] is None else max(a[2],val)
                self.db.execute("INSERT OR REPLACE INTO aggregates VALUES(?,?,?)",(p,hour,json.dumps(acc)))
            self.db.execute("DELETE FROM samples WHERE ts<?",(now-7*86400,))
            self.db.execute("DELETE FROM aggregates WHERE ts<?",(now-30*86400,))
            self.db.execute("DELETE FROM samples WHERE rowid IN (SELECT rowid FROM samples ORDER BY ts DESC LIMIT -1 OFFSET 200000)")
            self.db.execute("DELETE FROM aggregates WHERE rowid IN (SELECT rowid FROM aggregates ORDER BY ts DESC LIMIT -1 OFFSET 100000)")
    def get(self,agent_id,p,window):
        result=gaps(agent_id,window)
        for item in result["items"]:
            a=int(datetime.fromisoformat(item["from"]).timestamp()); b=int(datetime.fromisoformat(item["to"]).timestamp())
            acc=[[0,0] for _ in FIELDS]; count=0
            if window=="30d":
                rows=self.db.execute("SELECT data FROM aggregates WHERE project=? AND ts>=? AND ts<?",(p,a,b))
                for (raw,) in rows:
                    d=json.loads(raw); count+=d["samples"]
                    for x,y in zip(acc,d["fields"]): x[0]+=y[0]; x[1]+=y[1]
            else:
                for (raw,) in self.db.execute("SELECT data FROM samples WHERE project=? AND ts>=? AND ts<?",(p,a,b)):
                    count+=1
                    for x,v in zip(acc,json.loads(raw)):
                        if v is not None: x[0]+=1; x[1]+=v
            item.update(samples=count,coverage=min(1,count/item["expected_samples"]))
            for k,(n,total) in zip(FIELDS,acc): item[k]=total/n if n else None
        result["coverage"]=sum(x["coverage"] for x in result["items"])/len(result["items"])
        return result
