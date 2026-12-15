"""Persistent Linux host telemetry. No privileged writes outside agent state."""
import json
import os
import platform
import shutil
import sqlite3
import time
from pathlib import Path
from agent.protocol import Error

WINDOWS = {"1h": (3600, 30), "6h": (21600, 120), "24h": (86400, 300),
           "7d": (604800, 3600), "30d": (2592000, 14400)}
FIELDS = ("cpu_pct", "ram_pct", "disk_pct", "net_rx_bps", "net_tx_bps", "load1", "disk_read_bps", "disk_write_bps")

def read_cpu():
    values = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    return sum(values), values[3]+values[4]

def read_net():
    counters = {}
    for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
        name, _, raw = line.partition(":")
        name = name.strip()
        # Count physical/VM network interfaces, not bridge/veth duplicates.
        if not (Path("/sys/class/net") / name / "device").exists():
            continue
        v = raw.split()
        counters[name] = (int(v[0]), int(v[8]))
    return counters

def read_disk_io():
    device=os.stat("/").st_dev
    major,minor=os.major(device),os.minor(device)
    for line in Path("/proc/diskstats").read_text().splitlines():
        row=line.split()
        if int(row[0])==major and int(row[1])==minor:
            # Linux diskstats counts sectors in units of 512 bytes.
            return int(row[5])*512,int(row[9])*512
    return None

def read_memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
            values[key] = int(value.split()[0])*1024
    return values

def optional(fn):
    try:
        return fn()
    except (OSError, ValueError, IndexError, KeyError):
        return None

class HostMonitor:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS host_samples(ts INTEGER PRIMARY KEY,data TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS host_latest(id INTEGER PRIMARY KEY,data TEXT NOT NULL)")
        self.previous = None
    def collect(self, groups=None):
        stamp = time.time()
        cpu = optional(read_cpu)
        net = optional(read_net)
        io = optional(read_disk_io)
        mem = optional(read_memory) or {}
        disk = optional(lambda: shutil.disk_usage("/"))
        load = optional(os.getloadavg)
        uptime = optional(lambda: float(Path("/proc/uptime").read_text().split()[0]))
        total = mem.get("MemTotal")
        avail = mem.get("MemAvailable")
        ram = total-avail if total is not None and avail is not None else None
        d = dict(ts=int(stamp), cpu_pct=None, ram_pct=round(100*ram/total,2) if total and ram is not None else None,
                 ram_used=ram, ram_total=total, swap_total=mem.get("SwapTotal"),
                 swap_used=mem.get("SwapTotal",0)-mem.get("SwapFree",0) if "SwapTotal" in mem and "SwapFree" in mem else None,
                 disk_pct=round(100*disk.used/disk.total,2) if disk and disk.total else None,
                 disk_used=disk.used if disk else None, disk_total=disk.total if disk else None,
                 load1=load[0] if load else None, load5=load[1] if load else None, load15=load[2] if load else None,
                 uptime=uptime, cpu_count=os.cpu_count(), kernel=platform.release(),
                 interfaces=sorted(net) if net else [], net_rx_bps=None, net_tx_bps=None,
                 groups=groups,disk_read_bps=None,disk_write_bps=None)
        if self.previous:
            oldstamp, oldcpu, oldnet, oldio = self.previous
            elapsed = stamp-oldstamp
            if 0 < elapsed <= 90:
                if cpu and oldcpu and cpu[0]>oldcpu[0] and cpu[1]>=oldcpu[1]:
                    total_delta=cpu[0]-oldcpu[0]; idle_delta=cpu[1]-oldcpu[1]
                    if idle_delta<=total_delta:
                        d["cpu_pct"]=round(100*(1-idle_delta/total_delta),2)
                if net and oldnet and net.keys()==oldnet.keys():
                    for i,key in enumerate(("net_rx_bps","net_tx_bps")):
                        deltas=[net[k][i]-oldnet[k][i] for k in net]
                        if min(deltas)>=0: d[key]=round(sum(deltas)/elapsed,2)
                if io and oldio:
                    for i,key in enumerate(("disk_read_bps","disk_write_bps")):
                        if io[i]>=oldio[i]: d[key]=round((io[i]-oldio[i])/elapsed,2)
        self.previous=(stamp,cpu,net,io)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO host_samples VALUES(?,?)",(d["ts"],json.dumps({k:d[k] for k in FIELDS})))
            self.db.execute("INSERT OR REPLACE INTO host_latest VALUES(1,?)",(json.dumps(d),))
            self.db.execute("DELETE FROM host_samples WHERE ts<?",(int(stamp)-30*86400,))
        return d
    def get(self, window):
        if window not in WINDOWS: raise Error(422,"validation_error")
        duration,step=WINDOWS[window]
        now=int(time.time()); end=(now//step+1)*step; start=end-duration
        buckets=[dict(ts=start+i*step,**dict.fromkeys(FIELDS)) for i in range(duration//step)]
        sums=[{k:[0,0] for k in FIELDS} for _ in buckets]
        rows=self.db.execute("SELECT ts,data FROM host_samples WHERE ts>=? AND ts<? ORDER BY ts",(start,end))
        for ts,raw in rows:
            idx=(ts-start)//step
            d=json.loads(raw)
            for k in FIELDS:
                v=d.get(k)
                if isinstance(v,(int,float)):
                    sums[idx][k][0]+=v; sums[idx][k][1]+=1
        for item,acc in zip(buckets,sums):
            for k,(total,n) in acc.items():
                if n: item[k]=round(total/n,2)
        row=self.db.execute("SELECT data FROM host_latest WHERE id=1").fetchone()
        latest=json.loads(row[0]) if row else None
        return dict(window=window, step=step, latest=latest, stale=not latest or now-latest["ts"]>90,
                    points=buckets, retention_days=30)
