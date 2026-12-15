"""Bounded consistent logical copies of InnoDB base tables, no arbitrary SQL imports.
Unsupported objects fail closed rather than silently disappearing from a backup.
"""
import base64
import datetime
import decimal
import gzip
import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from agent.database_runtime import IDENT

MAX_BYTES = 64*1024*1024


def quote(name):
    if not IDENT.fullmatch(name):
        raise ValueError('unsupported_identifier')
    return '`'+name+'`'


def encode(value):
    if isinstance(value, bytes):
        return {'bytes': base64.b64encode(value).decode()}
    if isinstance(value, (datetime.date, datetime.datetime, datetime.time, decimal.Decimal, datetime.timedelta)):
        return {'text': str(value)}
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise ValueError('unsupported_value')


def decode(value):
    if isinstance(value, dict):
        if set(value)=={'bytes'}:
            return base64.b64decode(value['bytes'], validate=True)
        if set(value)=={'text'}:
            return value['text']
        raise ValueError('invalid_value')
    return value


def snapshot(conn, schema, output):
    ident = quote(schema)
    with conn.cursor() as c:
        c.execute('SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        c.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY')
        for table in ('TRIGGERS','ROUTINES','EVENTS'):
            key={'TRIGGERS':'TRIGGER_SCHEMA','ROUTINES':'ROUTINE_SCHEMA','EVENTS':'EVENT_SCHEMA'}[table]
            c.execute('SELECT COUNT(*) FROM information_schema.'+table+' WHERE '+key+'=%s',(schema,))
            if c.fetchone()[0]:
                raise ValueError('unsupported_schema_objects')
        c.execute('SELECT COALESCE(SUM(DATA_LENGTH+INDEX_LENGTH),0) FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s',(schema,))
        if int(c.fetchone()[0])>MAX_BYTES: raise ValueError('backup_size_estimate_limit')
        c.execute('SELECT TABLE_NAME, ENGINE, TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s ORDER BY TABLE_NAME',(schema,))
        tables=c.fetchall()
        if len(tables)>100 or any(engine!='InnoDB' or kind!='BASE TABLE' for _,engine,kind in tables):
            raise ValueError('unsupported_schema_objects')
        c.execute('SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=%s AND REFERENCED_TABLE_NAME IS NOT NULL AND REFERENCED_TABLE_SCHEMA<>%s',(schema,schema))
        if c.fetchone()[0]:
            raise ValueError('cross_schema_foreign_keys_denied')
        data=[]
        total=0
        for name,_,_ in tables:
            table=quote(name)
            c.execute('SHOW CREATE TABLE '+ident+'.'+table)
            ddl=c.fetchone()[1]
            # Only server-generated InnoDB DDL; cross-schema references were rejected above.
            if not ddl.startswith('CREATE TABLE '+table+' (') or re.search(r'(?i)\b(DATA DIRECTORY|INDEX DIRECTORY|CONNECTION|TABLESPACE|PARTITION|GENERATED|CHECK)\b',ddl):
                raise ValueError('unsupported_ddl')
            import pymysql
            with conn.cursor(pymysql.cursors.SSCursor) as rows:
                rows.execute('SELECT * FROM '+ident+'.'+table)
                columns=[x[0] for x in rows.description]
                for col in columns: quote(col)
                values=[]
                for row in rows:
                    encoded=[encode(x) for x in row]
                    total+=len(json.dumps(encoded,ensure_ascii=False).encode())
                    if total>MAX_BYTES:
                        raise ValueError('backup_size_limit')
                    values.append(encoded)
            data.append({'name':name,'ddl':ddl,'columns':columns,'rows':values})
        conn.rollback()
    raw=json.dumps({'schema':schema,'tables':data},ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    if len(raw)>MAX_BYTES:
        raise ValueError('backup_size_limit')
    tmp=output.with_suffix('.partial')
    with tmp.open('xb') as f:
        with gzip.GzipFile(fileobj=f,mode='wb',mtime=0) as gz:
            gz.write(raw)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp,output)
    return {'checksum':hashlib.sha256(output.read_bytes()).hexdigest(),'size_bytes':output.stat().st_size,
            'tables':len(data),'rows':sum(len(t['rows']) for t in data)}


def rehearse(conn, source, expected_hash, original_schema, connect_scratch):
    if hashlib.sha256(source.read_bytes()).hexdigest()!=expected_hash:
        raise ValueError('checksum_mismatch')
    with gzip.open(source,'rb') as f:
        raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise ValueError('backup_size_limit')
    data=json.loads(raw)
    if data['schema']!=original_schema: raise PermissionError('backup_scope')
    scratch='chkpz_prj_verify_'+uuid.uuid4().hex[:20]
    q=quote(scratch)
    created=False
    account="chkpz_verify_"+uuid.uuid4().hex[:12]
    import secrets
    password=secrets.token_urlsafe(32)
    user_created=False
    scratch_conn=None
    try:
        with conn.cursor() as c:
            c.execute('CREATE DATABASE '+q+' CHARACTER SET utf8mb4')
            created=True
            c.execute('CREATE USER %s@%s IDENTIFIED BY %s',(account,'%',password))
            user_created=True
            grant='`'+scratch.replace('_',r'\_')+'`'
            c.execute('GRANT SELECT, INSERT, CREATE, REFERENCES ON '+grant+'.* TO %s@%s',(account,'%'))
        scratch_conn=connect_scratch(account,password,scratch)
        with scratch_conn.cursor() as c:
            c.execute('SET SESSION foreign_key_checks=0')
            for t in data['tables']:
                table=quote(t['name'])
                ddl=t['ddl']
                if not ddl.startswith('CREATE TABLE '+table+' (') or re.search(r'(?i)\b(DATA DIRECTORY|INDEX DIRECTORY|CONNECTION|TABLESPACE|PARTITION|GENERATED|CHECK)\b',ddl):
                    raise ValueError('unsupported_ddl')
                c.execute(ddl)
                columns=','.join(quote(x) for x in t['columns'])
                sql='INSERT INTO '+q+'.'+table+' ('+columns+') VALUES ('+','.join(['%s']*len(t['columns']))+')'
                for row in t['rows']:
                    c.execute(sql,tuple(decode(x) for x in row))
                c.execute('SELECT * FROM '+q+'.'+table)
                actual=sorted(json.dumps([encode(x) for x in row],sort_keys=True) for row in c.fetchall())
                expected=sorted(json.dumps(row,sort_keys=True) for row in t['rows'])
                if actual!=expected: raise ValueError('restore_verification_failed')
            c.execute('SET SESSION foreign_key_checks=1')
            scratch_conn.commit()
        return {'verified':True,'tables':len(data['tables']),'rows':sum(len(t['rows']) for t in data['tables'])}
    finally:
        if scratch_conn is not None:
            scratch_conn.close()
        conn.rollback()
        if user_created:
            with conn.cursor() as c:
                c.execute("DROP USER %s@%s",(account,"%"))
        if created:
            with conn.cursor() as c:
                c.execute('DROP DATABASE '+q)
