"""Host DB driver: exact schema grants, bounded read-only SQL, no root persistence."""
import re
import ssl
import pymysql
from app.storage.sql_policy import parse

IDENT = re.compile(r'^[a-zA-Z][a-zA-Z0-9_]{0,63}$')
ACCOUNT = re.compile(r'^chkpz_[a-z0-9_]{1,25}$')


def schema_identifier(name, registered, protected):
    if not IDENT.fullmatch(name) or name not in registered or name in protected:
        raise PermissionError('schema_not_registered')
    return '`' + name + '`'


def connection(profile, username, password, database=None, timeout=5):
    if profile['tls_mode'] == 'verify_identity':
        context = ssl.create_default_context(cafile=profile['ca_file'])
        context.check_hostname = True
        context.verify_mode = ssl.CERT_REQUIRED
    elif profile['tls_mode'] == 'internal' and profile.get('internal_network_verified') is True:
        context = None
    else:
        raise PermissionError('tls_policy_not_verified')
    return pymysql.connect(host=profile['host'], port=profile['port'], user=username,
        password=password, database=database, ssl=context, local_infile=False,
        connect_timeout=timeout, read_timeout=timeout, write_timeout=timeout,
        charset='utf8mb4', autocommit=False)


def provision(admin_conn, schema, registered, protected, account, account_host, password, adopt=False):
    quoted = schema_identifier(schema, registered, protected)
    if not ACCOUNT.fullmatch(account) or account_host not in ('localhost', '%'):
        raise ValueError('invalid_account')
    if not adopt and not schema.startswith('chkpz_prj_'):
        raise PermissionError('managed_schema_prefix_required')
    # The caller owns a one-shot in-memory connection and must close it afterward.
    grant_schema = '`' + schema.replace('_', r'\_') + '`'
    with admin_conn.cursor() as c:
        c.execute('SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s', (schema,))
        exists = c.fetchone() is not None
        if adopt != exists:
            raise ValueError('schema_adoption_mismatch')
        if not adopt:
            c.execute('CREATE DATABASE ' + quoted + ' CHARACTER SET utf8mb4')
        # Never IF NOT EXISTS an account: it could hide a prior mismatched grant.
        c.execute('CREATE USER %s@%s IDENTIFIED BY %s', (account, account_host, password))
        c.execute('GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES, '
                  'CREATE VIEW, SHOW VIEW, TRIGGER, EVENT, EXECUTE, CREATE ROUTINE, ALTER ROUTINE ON '
                  + grant_schema + '.* TO %s@%s', (account, account_host))
        c.execute('SHOW GRANTS FOR %s@%s', (account, account_host))
        grants = [str(x[0]) for x in c.fetchall()]
        if any(re.search(r'\b(FILE|SUPER|PROCESS|SHUTDOWN|GRANT OPTION)\b', value) for value in grants):
            raise PermissionError('unsafe_grant')
    return {'schema': schema, 'account': account, 'grant_verified': True}

def provision_reader(conn, schema, account, host, password):
    if not ACCOUNT.fullmatch(account) or host not in ('localhost', '%') or not IDENT.fullmatch(schema):
        raise ValueError('invalid_account')
    grant_schema = '`' + schema.replace('_', r'\_') + '`'
    with conn.cursor() as c:
        c.execute('CREATE USER %s@%s IDENTIFIED BY %s', (account, host, password))
        c.execute('GRANT SELECT ON ' + grant_schema + '.* TO %s@%s', (account, host))



def read_only_query(conn, query, expected_schema, max_rows=200, max_bytes=262144):
    """The connection must use a separate SELECT-only account with no global rights."""
    if not IDENT.fullmatch(expected_schema) or not 1 <= max_rows <= 200:
        raise ValueError('invalid_query_limits')
    planned = parse(query)
    # parse() returns the normalized strict SELECT grammar used by Alpha 7.
    sql = planned.render(expected_schema)
    with conn.cursor() as c:
        c.execute('SELECT DATABASE()')
        if c.fetchone()[0] != expected_schema:
            raise PermissionError('schema_mismatch')
        c.execute('SHOW GRANTS')
        expected='`'+expected_schema.replace('_',r'\_')+'`.*'
        select_grant=False
        for row in c.fetchall():
            grant=str(row[0])
            if re.match(r'^GRANT USAGE ON \*\.\* TO ',grant,re.I) and 'WITH GRANT OPTION' not in grant.upper():
                continue
            if grant.startswith('GRANT SELECT ON '+expected+' TO ') and 'WITH GRANT OPTION' not in grant.upper():
                select_grant=True
                continue
            raise PermissionError('console_account_not_readonly')
        if not select_grant: raise PermissionError('console_schema_grant_missing')
        c.execute('SELECT TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s',(expected_schema,planned.table))
        row=c.fetchone()
        if not row or row[0]!='BASE TABLE': raise PermissionError('base_table_required')
        c.execute('SET SESSION max_statement_time=5')
        c.execute('SET SESSION TRANSACTION READ ONLY')
        c.execute('START TRANSACTION READ ONLY')
        try:
            c.execute(sql)
            names = [x[0] for x in c.description]
            rows, size = [], 0
            while len(rows) < max_rows:
                row = c.fetchone()
                if row is None:
                    break
                safe = [str(x)[:4096] if x is not None else None for x in row]
                size += sum(len(x.encode()) for x in safe if x is not None)
                if size > max_bytes:
                    break
                rows.append(safe)
            return {'columns': names, 'rows': rows, 'truncated': size > max_bytes or (len(rows) == max_rows and c.fetchone() is not None)}
        finally:
            conn.rollback()
