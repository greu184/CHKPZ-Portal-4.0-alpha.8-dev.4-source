#!/usr/bin/env python3
"""Create an isolated managed root and register it; preserves existing entries."""
import argparse
import json
import os
import stat
import uuid
from pathlib import Path


def main():
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('path_id');p.add_argument('--uid',type=int,required=True);p.add_argument('--quota-mib',type=int,required=True);p.add_argument('--ownership',choices=['mutable-data','release-owned','config-rendered'],default='mutable-data');a=p.parse_args()
    for value in (a.project,a.path_id):
        if str(uuid.UUID(value))!=value: raise SystemExit('Canonical UUID required')
    if os.geteuid()!=0 or not 20000<=a.uid<=60000 or not 1<=a.quota_mib<=8192: raise SystemExit('Invalid UID/quota or not root')
    from agent.storage_policy import trusted_json
    registry=Path('/etc/chkpz/storage-approved.json');data=trusted_json(registry)
    if a.path_id in data['roots'] or any(v['uid']==a.uid and v['project']!=a.project for v in data['roots'].values()): raise SystemExit('Root or UID already allocated')
    root=Path('/srv/chkpz-projects');project=root/a.project
    if root.is_symlink() or project.is_symlink(): raise SystemExit('Unsafe ancestor')
    project.mkdir(mode=0o755,exist_ok=True)
    for d in (root,project):
        st=d.stat()
        if st.st_uid!=0 or st.st_mode&0o022: raise SystemExit('Unsafe ancestor')
    target=project/a.path_id;target.mkdir(mode=0o700)
    os.chown(target,a.uid,a.uid)
    data['roots'][a.path_id]={'project':a.project,'uid':a.uid,'gid':a.uid,'quota_bytes':a.quota_mib*1048576,'ownership':a.ownership}
    temp=registry.with_name('.storage-approved-'+uuid.uuid4().hex)
    fd=os.open(temp,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f: json.dump(data,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(temp,registry)
    print('Approved new isolated root:',target)


if __name__=='__main__':main()
