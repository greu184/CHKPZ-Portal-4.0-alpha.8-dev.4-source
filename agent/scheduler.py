"""Durable agent calendar: IANA zones, occurrence dedup and explicit missed policy.

Calendar input is a typed business schedule, never a shell or external URL.
UTC minute traversal skips nonexistent local times; a local occurrence key collapses
both folds of repeated time. Dispatch reuses the same operation ID after a crash.
"""
import datetime as dt
import json
import sqlite3
import time
import uuid
from zoneinfo import ZoneInfo
from app.domain.canonical import canonical_bytes

UTC = dt.timezone.utc
NS = uuid.UUID('c2ddfb1a-6c2c-4c36-a48d-aaedda752cad')


def validate(rule):
    if set(rule) != {'project', 'task_key', 'timezone', 'hour', 'minute', 'weekdays', 'monthdays', 'months', 'missed', 'overlap', 'idempotent'}:
        raise ValueError('invalid_schedule')
    if not isinstance(rule['project'], str) or not rule['project']:
        raise ValueError('invalid_project')
    import re
    if not re.fullmatch(r'[a-z][a-z0-9_.-]{0,63}', rule['task_key']):
        raise ValueError('invalid_task_key')
    ZoneInfo(rule['timezone'])
    for key, low, high in [('hour',0,23), ('minute',0,59)]:
        if type(rule[key]) is not int or not low <= rule[key] <= high:
            raise ValueError('invalid_time')
    for key, low, high in [('weekdays',0,6), ('monthdays',1,31), ('months',1,12)]:
        items = rule[key]
        if not isinstance(items, list) or not items or len(items) != len(set(items)) or any(type(v) is not int or not low <= v <= high for v in items):
            raise ValueError('invalid_calendar_field')
    if rule['missed'] not in ('skip', 'coalesce_once') or rule['overlap'] not in ('skip', 'queue') or type(rule['idempotent']) is not bool:
        raise ValueError('invalid_policy')
    return rule


def occurrences(rule, start, end, limit=5):
    validate(rule)
    if start.tzinfo is None or end.tzinfo is None or end < start or end-start > dt.timedelta(days=370):
        raise ValueError('invalid_calendar_range')
    zone = ZoneInfo(rule['timezone'])
    cursor = start.astimezone(UTC).replace(second=0, microsecond=0)
    if cursor < start:
        cursor += dt.timedelta(minutes=1)
    seen, result = set(), []
    while cursor <= end and len(result) < limit:
        local = cursor.astimezone(zone)
        key = local.strftime('%Y-%m-%dT%H:%M')
        if local.hour == rule['hour'] and local.minute == rule['minute'] and local.weekday() in rule['weekdays'] and local.day in rule['monthdays'] and local.month in rule['months']:
            # Always choose fold=0, including searches starting between both folds.
            if key not in seen and local.fold == 0:
                seen.add(key)
                result.append((key, int(cursor.timestamp())))
        cursor += dt.timedelta(minutes=1)
    return result


class Scheduler:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY,revision INTEGER NOT NULL,rule TEXT NOT NULL,cursor INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS occurrences(
            schedule TEXT NOT NULL, local_key TEXT NOT NULL, utc INTEGER NOT NULL,
            operation TEXT NOT NULL UNIQUE, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
            next_attempt INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(schedule,local_key));
        ''')

    def sync(self, ident, revision, rule, now=None):
        validate(rule)
        raw = canonical_bytes(rule).decode()
        now = int(time.time()) if now is None else now
        self.db.execute('BEGIN IMMEDIATE')
        try:
            old = self.db.execute('SELECT * FROM schedules WHERE id=?', (ident,)).fetchone()
            if old and (revision < old['revision'] or revision == old['revision'] and old['rule'] != raw):
                raise ValueError('schedule_revision_conflict')
            if not old:
                if revision != 1:
                    raise ValueError('schedule_initial_revision')
                self.db.execute('INSERT INTO schedules VALUES(?,?,?,?)', (ident, revision, raw, now))
            elif revision > old['revision']:
                if revision != old['revision']+1:
                    raise ValueError('schedule_revision_gap')
                self.db.execute('UPDATE schedules SET revision=?,rule=?,cursor=? WHERE id=?', (revision, raw, now, ident))
                # Already dispatched operations stay immutable.
                self.db.execute("UPDATE occurrences SET state='cancelled' WHERE schedule=? AND state='pending'", (ident,))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        return {'schedule_id': ident, 'revision': revision, 'ack': True}

    def tick(self, dispatch, now=None):
        now = int(time.time()) if now is None else now
        for row in self.db.execute('SELECT * FROM schedules').fetchall():
            rule = json.loads(row['rule'])
            # A bounded maximum one-year scan; older missed times are intentionally skipped.
            start = dt.datetime.fromtimestamp(max(row['cursor']+1, now-366*86400), UTC)
            end = dt.datetime.fromtimestamp(now, UTC)
            due = occurrences(rule, start, end, limit=400) if start <= end else []
            self.db.execute('BEGIN IMMEDIATE')
            try:
                for key, utc in due:
                    state = 'pending'
                    if utc < now-60 and (rule['missed'] == 'skip' or (key,utc) != due[-1]):
                        state = 'skipped'
                    operation = str(uuid.uuid5(NS, row['id'] + ':' + key))
                    self.db.execute('INSERT OR IGNORE INTO occurrences(schedule,local_key,utc,operation,state) VALUES(?,?,?,?,?)',
                                    (row['id'], key, utc, operation, state))
                self.db.execute('UPDATE schedules SET cursor=? WHERE id=? AND cursor<?', (now, row['id'], now))
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise
        due = self.db.execute("SELECT o.*,s.rule FROM occurrences o JOIN schedules s ON s.id=o.schedule WHERE o.state IN ('pending','dispatching') AND next_attempt<=? ORDER BY utc LIMIT 20", (now,)).fetchall()
        for occurrence in due:
            rule = json.loads(occurrence['rule'])
            active = self.db.execute("SELECT 1 FROM occurrences o JOIN schedules s ON o.schedule=s.id WHERE o.state='running' AND json_extract(s.rule,'$.project')=? LIMIT 1", (rule['project'],)).fetchone()
            if active:
                if rule['overlap'] == 'skip':
                    self.db.execute("UPDATE occurrences SET state='skipped' WHERE operation=?", (occurrence['operation'],))
                continue
            if occurrence['state'] == 'dispatching' and not rule['idempotent']:
                self.db.execute("UPDATE occurrences SET state='reconcile_required' WHERE operation=?", (occurrence['operation'],))
                continue
            self.db.execute("UPDATE occurrences SET state='dispatching',attempts=attempts+1 WHERE operation=?", (occurrence['operation'],))
            try:
                state = dispatch(rule, occurrence['operation'])
                if state not in ('running', 'succeeded', 'failed', 'cancelled'):
                    raise ValueError('invalid_task_state')
                self.db.execute('UPDATE occurrences SET state=? WHERE operation=?', (state, occurrence['operation']))
            except Exception:
                attempts = occurrence['attempts']+1
                retry = rule['idempotent'] and attempts < 5
                self.db.execute('UPDATE occurrences SET state=?,next_attempt=? WHERE operation=?',
                    ('pending' if retry else 'reconcile_required', now+(60,300,900,3600)[min(attempts-1,3)], occurrence['operation']))

    def complete(self, operation, state):
        if state not in ('succeeded','failed','cancelled'):
            raise ValueError('invalid_task_state')
        self.db.execute("UPDATE occurrences SET state=? WHERE operation=? AND state='running'", (state, operation))
