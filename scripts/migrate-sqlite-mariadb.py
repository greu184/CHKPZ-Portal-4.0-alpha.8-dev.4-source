#!/usr/bin/env python3
"""Offline portal migration into a NEW EMPTY dedicated MariaDB schema.
Source is backed up using SQLite backup API; source never modified. No auto cutover.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from sqlalchemy import create_engine, inspect, select, insert, text
from sqlalchemy.engine import URL
from app.db.schema import metadata
import app.projects.schema, app.ingest.registry, app.storage.schema, app.releases.schema
import app.auth.schema, app.operations_schema


def fingerprint(conn, table):
    rows=[]
    for r in conn.execute(select(table)).mappings():
        rows.append(json.dumps(dict(r),sort_keys=True,ensure_ascii=False,separators=(',',':'),default=str))
    return len(rows),hashlib.sha256('\n'.join(sorted(rows)).encode()).hexdigest()


def copy(source, target):
    names=set(inspect(source).get_table_names())
    expected=set(metadata.tables)|{'alembic_version'}
    if names!=expected: raise ValueError('source_schema_mismatch')
    if inspect(target).get_table_names(): raise ValueError('target_not_empty')
    with source.connect() as src:
        version=src.scalar(text('SELECT version_num FROM alembic_version'))
        if version!='0007_wiki': raise ValueError('source_upgrade_required')
        # DDL in MariaDB commits implicitly. Any partial target remains isolated.
        metadata.create_all(target)
        with target.begin() as dst:
            dst.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)'))
        with target.begin() as dst:
            report={}
            for table in metadata.sorted_tables:
                result=src.execute(select(table)).mappings()
                while True:
                    batch=result.fetchmany(500)
                    if not batch: break
                    dst.execute(insert(table),[dict(x) for x in batch])
                original=fingerprint(src,table); observed=fingerprint(dst,table)
                if original!=observed: raise ValueError('content_mismatch:'+table.name)
                report[table.name]={'rows':original[0],'sha256':original[1]}
            dst.execute(text('INSERT INTO alembic_version(version_num) VALUES (:v)'),{'v':version})
        return report


def main():
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--snapshot',type=Path,required=True)
    p.add_argument('--host',required=True);p.add_argument('--port',type=int,default=3306);p.add_argument('--schema',required=True);p.add_argument('--user',required=True)
    p.add_argument('--password-file',type=Path,required=True);p.add_argument('--ca',type=Path,required=True);p.add_argument('--report',type=Path,required=True);p.add_argument('--offline-confirmed',action='store_true');a=p.parse_args()
    if not a.offline_confirmed or not a.source.is_file() or a.snapshot.exists() or a.report.exists() or a.schema.lower() in ('mysql','sys','information_schema','performance_schema','forgejo','chkpz_ingest'):
        raise SystemExit('Stop writers; use a dedicated empty target and fresh snapshot/report')
    os.umask(0o077)
    with sqlite3.connect(a.source.resolve().as_uri()+'?mode=ro',uri=True) as src, sqlite3.connect(a.snapshot) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or dst.execute('PRAGMA foreign_key_check').fetchone(): raise SystemExit('Source consistency failed')
    source=create_engine('sqlite:///'+str(a.snapshot.resolve()))
    target=create_engine(URL.create('mysql+pymysql',username=a.user,password=a.password_file.read_text().strip(),host=a.host,port=a.port,database=a.schema),
                         connect_args={'ssl_ca':str(a.ca),'ssl_verify_cert':True,'ssl_verify_identity':True,'local_infile':False},hide_parameters=True)
    try:
        report=copy(source,target)
        a.report.write_text(json.dumps({'status':'verified','snapshot_sha256':hashlib.sha256(a.snapshot.read_bytes()).hexdigest(),'tables':report,'cutover':False},indent=2)+'\n')
    except Exception:
        raise SystemExit('Migration failed: source unchanged; inspect isolated target. No automatic cleanup or cutover.')
    finally: source.dispose();target.dispose()
    print('Verified copy; original SQLite retained. Configure cutover separately after review.')


if __name__=='__main__': main()
