#!/usr/bin/env python3
"""Load a key from the corporate safe into tmpfs. Never prints key material."""
import argparse
import getpass
import os
import stat
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--version', type=int, required=True)
    p.add_argument('--escrow-confirmed', action='store_true')
    args = p.parse_args()
    if os.geteuid() != 0 or args.version < 1 or not args.escrow_confirmed:
        raise SystemExit('Root and confirmed external escrow required')
    # The key is generated and retained by the external safe, not by this command.
    raw = getpass.getpass('Key from external safe (64 hex characters): ')
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        raise SystemExit('Invalid key')
    if len(key) != 32:
        raise SystemExit('Invalid key length')
    root = Path('/run/chkpz/keys')
    current = Path('/')
    for component in root.parts[1:]:
        current = current / component
        if not current.exists():
            current.mkdir(mode=0o700)
        state = current.lstat()
        if not stat.S_ISDIR(state.st_mode) or state.st_uid != 0 or state.st_mode & 0o022:
            raise SystemExit('Unsafe key directory ancestor')
    from app.auth.keyring import load_key
    # Verify mount and directory policies before placing material on the filesystem.
    mounts = [line.split(' - ') for line in Path('/proc/self/mountinfo').read_text().splitlines()]
    candidates = [(len(a.split()[4]), b.split()[0]) for a,b in mounts
                  if str(root).startswith(a.split()[4].rstrip('/') + '/') or str(root) == a.split()[4]]
    if not candidates or max(candidates)[1] != 'tmpfs' or root.is_symlink():
        raise SystemExit('Root must be on tmpfs')
    st = root.stat()
    if st.st_uid != 0 or st.st_mode & 0o077:
        raise SystemExit('Unsafe key directory')
    path = root / f'key-{args.version}'
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, key)
        os.fsync(fd)
    finally:
        os.close(fd)
    if load_key(args.version) != key:
        raise SystemExit('Key verification failed')
    print('Key loaded; external escrow remains authoritative')


if __name__ == '__main__':
    main()
