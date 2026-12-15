"""Restricted file worker, invoked with a pre-opened directory descriptor and project UID."""
import base64
import hashlib
import json
import os
import stat
import sys
import uuid
from agent.files import Root, components, MAX_FILE


def usage(root):
    count = 0
    total = 0
    def walk(fd, depth):
        nonlocal count, total
        if depth > 16:
            raise ValueError('directory_depth')
        for entry in os.scandir(fd):
            count += 1
            if count > 20000:
                raise ValueError('entry_limit')
            st = entry.stat(follow_symlinks=False)
            if st.st_dev != root.device:
                raise ValueError('device_escape')
            if stat.S_ISDIR(st.st_mode):
                child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    walk(child, depth+1)
                finally:
                    os.close(child)
            elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
                total += st.st_size
            else:
                raise ValueError('unsafe_entry')
    walk(root.fd, 0)
    return total


def run(root, quota, request):
    action = request['action']
    path = request.get('path', '')
    parts = components(path)
    if action == 'list':
        return {'items': root.list(path), 'used_bytes': usage(root), 'quota_bytes': quota}
    if not parts:
        raise ValueError('file_required')
    if action == 'read':
        data = root.read(path)
        return {'data': base64.b64encode(data).decode(), 'sha256': hashlib.sha256(data).hexdigest()}
    if root.ownership != 'mutable-data':
        raise PermissionError('immutable_root')
    if action == 'mkdir':
        with root.directory(parts[:-1]) as fd:
            os.mkdir(parts[-1], mode=0o700, dir_fd=fd)
            os.fsync(fd)
        return {'status': 'created'}
    if not path.lower().endswith(('.epf', '.json')):
        raise ValueError('extension_denied')
    if action == 'write':
        raw = base64.b64decode(request['data'], validate=True)
        if len(raw) > MAX_FILE or usage(root)+len(raw) > quota:
            raise ValueError('quota_or_size')
        if path.lower().endswith('.json'):
            def unique(pairs):
                result={}
                for key,value in pairs:
                    if key in result: raise ValueError('duplicate_json_key')
                    result[key]=value
                return result
            json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError('invalid_json')))
        with root.directory(parts[:-1]) as fd:
            expected = request.get('expected_hash')
            temp = '.chkpz-' + uuid.uuid4().hex
            try:
                if expected is not None:
                    if hashlib.sha256(root.read(path)).hexdigest() != expected:
                        raise ValueError('revision_conflict')
                out = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
                with os.fdopen(out, 'wb') as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                if expected is None:
                    os.link(temp, parts[-1], src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
                    os.unlink(temp, dir_fd=fd)
                else:
                    if hashlib.sha256(root.read(path)).hexdigest() != expected:
                        raise ValueError('revision_conflict')
                    os.replace(temp, parts[-1], src_dir_fd=fd, dst_dir_fd=fd)
                os.fsync(fd)
            finally:
                try:
                    os.unlink(temp, dir_fd=fd)
                except FileNotFoundError:
                    pass
        return {'sha256': hashlib.sha256(raw).hexdigest(), 'size_bytes': len(raw)}
    if action == 'rename':
        destination=components(request['destination'])
        if not destination or not request['destination'].lower().endswith(('.epf','.json')):
            raise ValueError('extension_denied')
        if hashlib.sha256(root.read(path)).hexdigest()!=request['expected_hash']:
            raise ValueError('revision_conflict')
        with root.directory(parts[:-1]) as src, root.directory(destination[:-1]) as dst:
            os.link(parts[-1],destination[-1],src_dir_fd=src,dst_dir_fd=dst,follow_symlinks=False)
            os.unlink(parts[-1],dir_fd=src)
            os.fsync(src); os.fsync(dst)
        return {'status':'renamed'}
    if action == 'delete':
        if hashlib.sha256(root.read(path)).hexdigest() != request['expected_hash']:
            raise ValueError('revision_conflict')
        with root.directory(parts[:-1]) as fd:
            os.unlink(parts[-1], dir_fd=fd)
            os.fsync(fd)
        return {'status': 'deleted'}
    raise ValueError('unknown_action')


def main():
    fd, ownership, quota = int(sys.argv[1]), sys.argv[2], int(sys.argv[3])
    try:
        request = json.loads(sys.stdin.buffer.read(24*1024*1024))
        result = run(Root(fd, ownership), quota, request)
        print(json.dumps(result, ensure_ascii=False))
    except Exception:
        print(json.dumps({'error': 'file_operation_denied_or_failed'}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
