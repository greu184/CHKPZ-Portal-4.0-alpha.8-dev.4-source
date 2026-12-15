"""Reproduce Alpha 7 local checks without overwriting 0A-1/0A-2 evidence."""
import datetime,hashlib,json,platform,subprocess,sys,re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
build=root/"build/alpha7"
build.mkdir(exist_ok=True)
steps=[]
def run(name,cmd):
    path=build/(name+".log")
    with path.open("w") as f:
        result=subprocess.run(cmd,cwd=root,stdout=f,stderr=subprocess.STDOUT)
    steps.append(dict(name=name,command=cmd,exit_code=result.returncode,status="PASS" if result.returncode==0 else "FAIL",
                      log=str(path.relative_to(root)),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    print(name,result.returncode,flush=True)
run("regression",[sys.executable,"-m","unittest","discover","-v"])
run("states",[sys.executable,"app/domain/states.py"])
run("fixtures-check",[sys.executable,"scripts/make_fixtures.py","--check"])
run("fixtures-validate",[sys.executable,"scripts/validate_fixtures.py"])
run("monitoring-render",["node","tests/monitoring-render.js"])
run("js-syntax",["bash","-ec","for f in app/static/{core,catalog,monitoring,icons,storage,releases}.js; do node --check \"$f\"; done"])
run("shell-syntax",["bash","-ec","for f in install.sh scripts/*.sh; do bash -n \"$f\"; done"])
run("file-limits",[sys.executable,"scripts/check-file-limits.py"])
versions={}
for module in ("fastapi","sqlalchemy","yaml","cryptography"):
    try:
        versions[module]=__import__(module).__version__
    except (ImportError,AttributeError):
        versions[module]="not_available"
report=dict(release="4.0.0-alpha.7",base="alpha.6",status="partial_candidate",passed=False,
            generated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),python=platform.python_version(),
            tool_versions=versions,local_steps=steps,gate_0a2="not_closed",P1="not_closed",P2="not_closed",
            not_run={"docker":"unavailable","mariadb":"unavailable","af_unix":"unavailable",
                     "forgejo_runner_registry":"not integrated","vm":"not deployed","offline_images":"unavailable",
                     "1c":"unavailable","browser":"attempted, Chromium executable absent",
                     "resource_measurements":"not_run","npm_0a1":"toolchain absent"},
            not_implemented=["MFA","root vault bootstrap/rotation/revoke/pin service","MariaDB provisioning/adoption/readonly query runtime",
                             "per-project socket worker/full file manager","project backup rehearsal",
                             "Forgejo/OCI/Runner integration","CI dispatcher/admission/build/rehearsal/push/ready/GC","separate EPF blob store/retention"],
            artifacts_sha256={})
for p in sorted([*root.glob("app/storage/*.py"),*root.glob("app/releases/*.py"),*root.glob("agent/files.py"),
                 *root.glob("agent/git_snapshot.py"),*root.glob("migrations/versions/*.py"),*root.glob("contracts/*"),
                 *root.glob("app/static/*.js"),root/"compose.yaml",root/"install.sh"]):
    if p.is_file():
        report["artifacts_sha256"][str(p.relative_to(root))]=hashlib.sha256(p.read_bytes()).hexdigest()
raw=(build/"regression.log").read_text()
m=re.search(r"Ran (\d+) tests?",raw)
s=re.search(r"skipped=(\d+)",raw)
if m and steps[0]["exit_code"]==0:
    total=int(m.group(1))
    skipped=int(s.group(1)) if s else 0
    report["test_counts"]={"total":total,"pass":total-skipped,"not_run":skipped,"fail":0}
if (build/"browser.log").exists():
    report["browser_attempt"]={"command":"PYTHONPATH=. python3 tests/browser_smoke.py","status":"NOT_RUN","exit_code":1,
                               "log":"build/alpha7/browser.log","sha256":hashlib.sha256((build/"browser.log").read_bytes()).hexdigest()}
(root/"build/45-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
sys.exit(any(s["exit_code"] for s in steps))
