#!/usr/bin/env python3
"""Reproducible local evidence; never promotes unavailable host tests to PASS."""
import datetime
import hashlib
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = root/'build/checkpoint-1'
out.mkdir(parents=True, exist_ok=True)
steps = []

def check(name, command, optional=False):
    path = out/(name+'.log')
    with path.open('w') as stream:
        result = subprocess.run(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT)
    status = 'PASS' if result.returncode == 0 else 'NOT_RUN' if optional else 'FAIL'
    steps.append(dict(name=name, command=command, exit_code=result.returncode, status=status,
        log=str(path.relative_to(root)), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    print(name, status, result.returncode, flush=True)

check('regression', [sys.executable,'-m','unittest','discover','-s','tests','-t','.','-v'])
check('states', [sys.executable,'app/domain/states.py'])
check('fixtures-check', [sys.executable,'scripts/make_fixtures.py','--check'])
check('fixtures-validate', [sys.executable,'scripts/validate_fixtures.py'])
check('monitoring-render', ['node','tests/monitoring-render.js'])
check('js-syntax', ['bash','-ec','for f in app/static/*.js; do node --check "$f"; done'])
check('shell-syntax', ['bash','-ec','for f in install.sh scripts/*.sh; do bash -n "$f"; done'])
check('file-limits', [sys.executable,'scripts/check-file-limits.py'])
check('frozen-contracts', ['git','diff','--exit-code','HEAD','--','contracts','app/domain/states.py','app/domain/canonical.py',
    'migrations/versions/0001_core.py','migrations/versions/0002_catalog.py','migrations/versions/0003_ingest.py',
    'migrations/versions/0004_storage.py','migrations/versions/0005_releases.py'])
check('browser-attempt', [sys.executable,'-m','tests.browser_smoke'], optional=True)
versions={}
for name in ('fastapi','sqlalchemy','cryptography','pymysql','yaml'):
    module=__import__(name)
    versions[name]=getattr(module,'__version__','unknown')
raw=(out/'regression.log').read_text()
m=re.search(r'Ran (\d+) tests?',raw)
s=re.search(r'skipped=(\d+)',raw)
count=int(m.group(1)) if m else None
skipped=int(s.group(1)) if s else 0
report=dict(release='4.0.0-alpha.8-dev.1', generated_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    release_status='incomplete_checkpoint_not_rc1', gate_admission=False,
    python=platform.python_version(), tool_versions=versions,
    local_checks_passed=all(x['status']!='FAIL' for x in steps), steps=steps,
    tests=dict(total=count, passed=count-skipped if count and steps[0]['status']=='PASS' else None, not_run=skipped),
    gates={'0A-2':'NOT_RUN','P1':'NOT_RUN','P2':'NOT_RUN'},
    external_not_run=['Docker','MariaDB','Forgejo/Runner/registry','systemd/vault UDS','VM install/update/restore',
        '1C','pilot rollback/adoption','real offline bundle','browser E2E','timed drain/soak','measured RPO/RTO'],
    completed_stages=[],
    incomplete_stages=[4,5,6,7,8,9],
    missing_runtime=['service identities/scoped secret delivery','DB provision/adopt integration','file UID worker',
        'verified project backup/rehearsal','SQLite to MariaDB transfer','Forgejo/OCI/Runner integration',
        'BuildKit/CI/admission/ready/GC','deployment driver/IPC/API/UI','notifications/rules/watchdog',
        'task transport/scheduler service/calendar UI','wiki attachments/full operational UX','self-update/DR',
        'pilot adapters'],
    evidence_scope='SQLite/TestClient and synthetic drivers; not real infrastructure')
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
sys.exit(any(x['status']=='FAIL' for x in steps))
