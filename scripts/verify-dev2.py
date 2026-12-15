#!/usr/bin/env python3
import hashlib,json,platform,re,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];out=root/'build/dev2';out.mkdir(exist_ok=True)
steps=[]
def run(name,cmd):
    log=out/(name+'.log')
    with log.open('w') as f: result=subprocess.run(cmd,cwd=root,stdout=f,stderr=subprocess.STDOUT)
    steps.append(dict(name=name,command=cmd,status='PASS' if result.returncode==0 else 'FAIL',exit_code=result.returncode,sha256=hashlib.sha256(log.read_bytes()).hexdigest()))
    print(name,result.returncode,flush=True)
run('regression',[sys.executable,'-m','unittest','discover','-s','tests','-t','.','-v'])
run('states',[sys.executable,'app/domain/states.py'])
run('fixtures',[sys.executable,'scripts/make_fixtures.py','--check'])
run('fixture-validation',[sys.executable,'scripts/validate_fixtures.py'])
run('file-limits',[sys.executable,'scripts/check-file-limits.py'])
run('js-syntax',['bash','-ec','for f in app/static/*.js; do node --check "$f"; done'])
run('shell-syntax',['bash','-ec','for f in install.sh scripts/*.sh; do bash -n "$f"; done'])
run('frozen-contracts',['git','diff','--exit-code','HEAD','--','contracts','app/domain','migrations'])
raw=(out/'regression.log').read_text();m=re.search(r'Ran (\d+) tests?',raw);s=re.search(r'skipped=(\d+)',raw);total=int(m.group(1)) if m else None;skip=int(s.group(1)) if s else 0
report=dict(release='4.0-alpha.8-dev.2',scope='stage4 only',python=platform.python_version(),local_steps=steps,local_tests={'total':total,'pass':total-skip if total and steps[0]['exit_code']==0 else None,'not_run':skip},gate_P1='NOT_RUN',external_not_run=['MariaDB TLS/provision/grants/SELECT/backup/rehearsal/transfer','AF_UNIX peer credentials','systemd service and project UID worker','Docker install/update','browser E2E','real pilot/1C','P1 invariants'],stage4_complete=False,evidence_scope='Real scratch file operations, SQLite and simulated IPC; no host effects')
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
sys.exit(any(x['exit_code'] for x in steps))
