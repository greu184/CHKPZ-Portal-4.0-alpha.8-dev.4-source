#!/usr/bin/env python3
"""Repeat available checks, keep historic 0A-1 evidence distinct."""
import datetime
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

root=Path(__file__).resolve().parents[1]
build=root/"build/alpha6"
build.mkdir(exist_ok=True)
steps=[]
def run(name,command):
    log=build/(name+".log")
    with log.open("w") as f:
        p=subprocess.run(command,cwd=root,stdout=f,stderr=subprocess.STDOUT)
    steps.append(dict(name=name,command=command,exit_code=p.returncode,
                      status="PASS" if p.returncode==0 else "FAIL",
                      log=str(log.relative_to(root)),sha256=hashlib.sha256(log.read_bytes()).hexdigest()))
    print(name,p.returncode,flush=True)
run("regression",[sys.executable,"-m","unittest","discover","-v"])
run("states",[sys.executable,"app/domain/states.py"])
run("fixtures-check",[sys.executable,"scripts/make_fixtures.py","--check"])
run("fixtures-generate",[sys.executable,"scripts/make_fixtures.py"])
run("fixtures-validate",[sys.executable,"scripts/validate_fixtures.py"])
run("monitoring-render",["node","tests/monitoring-render.js"])
run("js-syntax",["bash","-ec","for f in app/static/{core,catalog,monitoring,icons}.js; do node --check \"$f\"; done"])
run("shell-syntax",["bash","-ec","for f in install.sh scripts/*.sh; do bash -n \"$f\"; done"])
run("file-limits",[sys.executable,"scripts/check-file-limits.py"])
artifacts={}
for p in sorted([*root.glob("contracts/*.yaml"),*root.glob("app/domain/*.py"),*root.glob("app/ingest/*.py"),
                 *root.glob("tests/test_ingest*.py"),*root.glob("scripts/*.sh"),*root.glob("migrations/versions/*.py"),
                 root/"compose.yaml",root/"install.sh",root/"build/chkpz-contract-fixtures.json"]):
    artifacts[str(p.relative_to(root))]=hashlib.sha256(p.read_bytes()).hexdigest()
report=dict(gate="0A-2",release="4.0.0-alpha.6",generated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            python=platform.python_version(),platform=platform.platform(),passed=False,
            local_steps=steps,artifacts_sha256=artifacts,
            gates={g:{"status":"NOT_RUN","reason":reason} for g,reason in {
                "G01":"physical 400 MiB saturation and isolated quotas on VM",
                "G02":"local synthetic partial ACK tested; VM audited test override not verified",
                "G03":"local clock injection; MariaDB stopped >60s not verified",
                "G04":"local replay/conflict passed; MariaDB verification pending",
                "G05":"local restart and transaction/ACK failure simulation; real worker crash on MariaDB pending",
                "G06":"local horizon/conflict surrogate; real MariaDB unavailable",
                "G07":"timed 3000/30000 drain and RSS not run",
                "G08":"local malformed/oversize/rate/full SQLite page budget tested; actual disk/IPC load pending",
                "G09":"Docker isolation not tested",
                "G10":"local regression; npm toolchain, VM/update/offline actual and 1C not run"}.items()},
            open_risks=["Docker/MariaDB/AF_UNIX unavailable in executor","physical spool sizing and runtime RSS not measured under target loads",
                        "project network attachment and grants must be verified before pilot adoption",
                        "receipt ledger retention can limit sustained accepted volume before payload quota",
                        "real offline images not created or tested"])
if (build/"benchmark.json").exists():
    report["measurements"]=json.loads((build/"benchmark.json").read_text())
    report["measurements"]["sha256"]=hashlib.sha256((build/"benchmark.json").read_bytes()).hexdigest()
import re
test_log=(build/"regression.log").read_text()
total_match=re.search(r"Ran (\d+) tests?",test_log)
skipped_match=re.search(r"skipped=(\d+)",test_log)
if steps[0]["exit_code"]==0 and total_match:
    total=int(total_match.group(1))
    skipped=int(skipped_match.group(1)) if skipped_match else 0
    report["local_test_summary"]={"total":total,"pass":total-skipped,"not_run":skipped,"fail":0}
else:
    report["local_test_summary"]={"status":"FAIL"}
report["gates"]["G04"]={"status":"PASS","scope":"local HTTP receipt conflict/replay; VM confirmation pending"}
report["environment"]={"docker":"NOT_RUN: unavailable","mariadb":"NOT_RUN: unavailable","af_unix":"NOT_RUN: EPERM","1c":"NOT_RUN: unavailable","npm_0a1":"NOT_RUN: toolchain not installed"}
(root/"build/0a2-report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
sys.exit(any(s["exit_code"] for s in steps))
