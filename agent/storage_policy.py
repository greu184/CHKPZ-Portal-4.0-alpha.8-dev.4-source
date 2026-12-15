"""Explicit host-owned registry; web cannot choose host paths, UID or DB endpoints."""
import hashlib
import json
import os
import re
import stat
from pathlib import Path

PROTECTED = {'chkpz_portal','chkpz_ingest','forgejo','mysql','information_schema','performance_schema','sys'}


def trusted_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    with os.fdopen(fd, 'rb') as f:
        s = os.fstat(f.fileno())
        if s.st_uid != 0 or s.st_mode & 0o077 or not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
            raise PermissionError('unsafe_registry')
        return json.loads(f.read(1024*1024))


def approved_db(registry, project, binding, expected):
    item = registry['databases'][binding]
    if item['project'] != project or item['schema'] != expected or expected.lower() in PROTECTED:
        raise PermissionError('database_scope')
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,63}', expected):
        raise ValueError('schema_name')
    for other_id,other in registry['databases'].items():
        if other_id!=binding and other['schema'].lower()==expected.lower() and other['profile']['host']==item['profile']['host'] and other['profile']['port']==item['profile']['port']:
            raise PermissionError('schema_registry_collision')
    if item['account']==item['reader']:
        raise PermissionError('separate_account_required')
    profile = dict(item['profile'])
    if profile['tls_mode'] == 'verify_identity':
        ca = Path('/etc/chkpz/storage-ca') / (profile['ca_ref'] + '.pem')
        if not re.fullmatch('[a-f0-9]{64}', profile['ca_ref']) or hashlib.sha256(ca.read_bytes()).hexdigest() != profile['ca_ref']:
            raise PermissionError('ca_mismatch')
        profile['ca_file'] = str(ca)
    elif profile['tls_mode'] != 'internal' or not profile.get('internal_network_verified'):
        raise PermissionError('tls_required')
    return item, profile


def approved_root(registry, project, path_id):
    entry = registry['roots'][path_id]
    if entry['project'] != project or entry['ownership'] not in ('mutable-data','release-owned','config-rendered'):
        raise PermissionError('file_scope')
    uid = entry['uid']
    if type(uid) is not int or uid < 20000 or uid > 60000 or entry['gid'] != uid:
        raise PermissionError('project_uid_required')
    for other in registry['roots'].values():
        if other['project'] != project and other['uid'] == uid:
            raise PermissionError('uid_not_unique')
    # Managed roots only, no arbitrary /opt or platform directories.
    p = Path('/srv/chkpz-projects') / project / path_id
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in p.parts[1:]:
            if not re.fullmatch('[a-zA-Z0-9_-]+', part):
                raise ValueError('path_component')
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
            if part!=path_id:
                parent=os.fstat(fd)
                if parent.st_uid!=0 or parent.st_mode & 0o022:
                    raise PermissionError('unsafe_root_ancestor')
        st = os.fstat(fd)
        if st.st_uid != uid or st.st_gid != uid or st.st_mode & 0o077:
            raise PermissionError('root_ownership')
        return fd, entry
    except BaseException:
        os.close(fd)
        raise
