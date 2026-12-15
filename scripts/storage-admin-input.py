#!/usr/bin/env python3
"""Operator-approved, one-shot in-memory admin credentials for a registered binding."""
import argparse
import getpass
import json
import os
import re
import time
from pathlib import Path


def main():
    p=argparse.ArgumentParser(); p.add_argument('project'); p.add_argument('binding'); p.add_argument('--username',default='root'); a=p.parse_args()
    if os.geteuid()!=0 or not all(re.fullmatch('[a-zA-Z0-9_-]{1,64}',v) for v in (a.project,a.binding)):
        raise SystemExit('Root and valid ids required')
    root=Path('/run/chkpz/storage-input')
    if root.is_symlink() or root.stat().st_uid!=0: raise SystemExit('Unsafe runtime directory')
    mounts=[x.split(' - ') for x in Path('/proc/self/mountinfo').read_text().splitlines()]
    applicable=[(len(x[0].split()[4]),x[1].split()[0]) for x in mounts if str(root).startswith(x[0].split()[4].rstrip('/')+'/') or str(root)==x[0].split()[4]]
    if not applicable or max(applicable)[1]!='tmpfs': raise SystemExit('tmpfs required')
    password=getpass.getpass('MariaDB administrator password (not retained): ')
    if not password: raise SystemExit('Empty password')
    fd=os.open(root/a.binding,os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(dict(project=a.project,username=a.username,password=password,expires=int(time.time())+120),f)
    print('One operation authorized for 120 seconds; unused file must be removed manually.')


if __name__=='__main__': main()
