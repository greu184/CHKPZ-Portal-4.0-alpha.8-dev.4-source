"""Durable host-only operation journal; canonical states and fail-closed recovery.

Effects are supplied by registered host drivers, never by request shell commands.
An unfinished intent after crash is reconciled by the driver before any retry.
"""
import contextlib
import hashlib
import json
import math
import sqlite3
import time
from app.domain.canonical import canonical_bytes
from app.domain.states import Kind, State, can_transition, is_terminal, PRE_EFFECT


class Conflict(RuntimeError):
    pass


class Waiting(RuntimeError):
    pass


class UnknownOutcome(RuntimeError):
    pass


def space_admission(pools):
    if not pools:
        raise Waiting('storage_measurements_required')
    for pool in pools:
        free, peak, reserve = (pool[k] for k in ('free_usable', 'incremental_peak', 'emergency_reserve'))
        if any(type(x) is not int or x < 0 for x in (free, peak, reserve)):
            raise ValueError('invalid_storage_measurement')
        if free < math.ceil(1.2 * peak) + reserve:
            raise Waiting('storage_budget_exceeded')


class Journal:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        PRAGMA foreign_keys=ON;
        CREATE TABLE IF NOT EXISTS operations(
            id TEXT PRIMARY KEY, actor TEXT NOT NULL, project TEXT NOT NULL,
            idem TEXT NOT NULL, hash TEXT NOT NULL, kind TEXT NOT NULL,
            state TEXT NOT NULL, plan TEXT NOT NULL, expires INTEGER NOT NULL,
            cancelled INTEGER NOT NULL DEFAULT 0, reason TEXT,
            UNIQUE(actor,project,idem));
        CREATE TABLE IF NOT EXISTS operation_steps(
            seq INTEGER PRIMARY KEY AUTOINCREMENT, operation TEXT NOT NULL,
            step TEXT NOT NULL, state TEXT NOT NULL, status TEXT NOT NULL,
            at INTEGER NOT NULL, UNIQUE(operation,step,status));
        CREATE TABLE IF NOT EXISTS leases(
            resource TEXT PRIMARY KEY, operation TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS installations(
            project TEXT PRIMARY KEY, revision INTEGER NOT NULL,
            release TEXT NOT NULL, digest TEXT NOT NULL, config INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS rollback_sets(
            id TEXT PRIMARY KEY, operation TEXT NOT NULL UNIQUE,
            project TEXT NOT NULL, manifest TEXT NOT NULL, pinned INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS operation_outbox(
            id INTEGER PRIMARY KEY AUTOINCREMENT, operation TEXT NOT NULL,
            state TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
        ''')

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def get(self, ident):
        row = self.db.execute('SELECT * FROM operations WHERE id=?', (ident,)).fetchone()
        if not row:
            raise KeyError(ident)
        return dict(row)

    def submit(self, ident, actor, project, idem, kind, plan, expires):
        kind = Kind(kind)
        if not all(isinstance(v, str) and 1 <= len(v) <= 128 for v in (ident, actor, project, idem)):
            raise ValueError('invalid_identity')
        raw = canonical_bytes(plan).decode()
        digest = hashlib.sha256(raw.encode()).hexdigest()
        with self.transaction():
            old = self.db.execute('SELECT * FROM operations WHERE id=? OR (actor=? AND project=? AND idem=?)',
                                  (ident, actor, project, idem)).fetchone()
            if old:
                if (old['actor'], old['project'], old['idem'], old['kind'], old['hash']) != (actor, project, idem, kind.value, digest):
                    raise Conflict('idempotency_conflict')
                return old['id']
            self.db.execute('INSERT INTO operations(id,actor,project,idem,hash,kind,state,plan,expires) VALUES(?,?,?,?,?,?,?,?,?)',
                (ident, actor, project, idem, digest, kind.value, State.REQUESTED.value, raw, expires))
            self.db.execute('INSERT INTO operation_outbox(operation,state) VALUES(?,?)', (ident, 'requested'))
        return ident

    def transition(self, ident, target):
        row = self.get(ident)
        if not can_transition(Kind(row['kind']), State(row['state']), State(target)):
            raise Conflict('invalid_transition')
        self.db.execute('UPDATE operations SET state=?,reason=NULL WHERE id=?', (State(target).value, ident))
        self.db.execute('INSERT INTO operation_outbox(operation,state) VALUES(?,?)', (ident, State(target).value))

    def request_cancel(self, ident):
        with self.transaction():
            row = self.get(ident)
            if State(row['state']) not in PRE_EFFECT[Kind(row['kind'])]:
                raise Conflict('effect_started')
            self.db.execute('UPDATE operations SET cancelled=1 WHERE id=?', (ident,))

    def acquire(self, ident):
        row = self.get(ident)
        with self.transaction():
            for resource in ('heavy', 'project:' + row['project']):
                owner = self.db.execute('SELECT operation FROM leases WHERE resource=?', (resource,)).fetchone()
                if owner and owner[0] != ident:
                    raise Waiting('operation_lock')
                self.db.execute('INSERT OR IGNORE INTO leases VALUES(?,?)', (resource, ident))

    def effect(self, ident, step, driver, plan):
        row = self.get(ident)
        done = self.db.execute('SELECT 1 FROM operation_steps WHERE operation=? AND step=? AND status=?',
                               (ident, step, 'done')).fetchone()
        if done:
            return
        intent = self.db.execute('SELECT 1 FROM operation_steps WHERE operation=? AND step=? AND status=?',
                                 (ident, step, 'intent')).fetchone()
        if intent:
            outcome = driver.reconcile(step, plan, ident)
            if outcome == 'unknown':
                raise UnknownOutcome('effect_outcome_unknown')
            if outcome not in ('done', 'not_applied'):
                raise ValueError('invalid_reconcile_outcome')
        else:
            with self.transaction():
                self.db.execute('INSERT INTO operation_steps(operation,step,state,status,at) VALUES(?,?,?,?,?)',
                                (ident, step, row['state'], 'intent', int(time.time())))
            outcome = 'not_applied'
        if outcome != 'done':
            driver.perform(step, plan, ident)
        with self.transaction():
            self.db.execute('INSERT INTO operation_steps(operation,step,state,status,at) VALUES(?,?,?,?,?)',
                            (ident, step, row['state'], 'done', int(time.time())))

    def pin_backup(self, ident, manifest):
        row = self.get(ident)
        if not manifest.get('verified') or not manifest.get('checksum') or not manifest.get('rehearsed'):
            raise Conflict('verified_backup_required')
        raw = canonical_bytes(manifest).decode()
        with self.transaction():
            old = self.db.execute('SELECT manifest FROM rollback_sets WHERE operation=?', (ident,)).fetchone()
            if old and old[0] != raw:
                raise Conflict('backup_manifest_changed')
            self.db.execute('INSERT OR IGNORE INTO rollback_sets VALUES(?,?,?,?,1)',
                            (ident, ident, row['project'], raw))

    def advance(self, ident, target):
        with self.transaction():
            self.transition(ident, target)

    def release(self, ident):
        with self.transaction():
            self.db.execute('DELETE FROM leases WHERE operation=?', (ident,))

    def run_deployment(self, ident, driver):
        """Driver must enforce maintenance, DB fence and backup restore semantics.

        Lock ownership survives process death; it is never stolen on a wall-clock TTL.
        An administrator must reconcile an unknown effect before clearing maintenance.
        """
        row = self.get(ident)
        if row['kind'] != Kind.DEPLOYMENT.value:
            raise Conflict('wrong_operation_kind')
        if is_terminal(Kind.DEPLOYMENT, State(row['state'])):
            self.release(ident)
            return row['state']
        self.acquire(ident)
        plan = json.loads(row['plan'])
        try:
            while True:
                row = self.get(ident)
                state = State(row['state'])
                if is_terminal(Kind.DEPLOYMENT, state):
                    self.release(ident)
                    return state.value
                if state in PRE_EFFECT[Kind.DEPLOYMENT] and (row['cancelled'] or row['expires'] <= time.time()):
                    self.effect(ident, 'abort_maintenance', driver, plan)
                    self.advance(ident, State.ABORTED if row['cancelled'] else State.EXPIRED)
                    continue
                if state == State.REQUESTED:
                    driver.preflight(plan, ident)
                    self.advance(ident, State.ADMITTED)
                elif state == State.ADMITTED:
                    self.effect(ident, 'maintenance', driver, plan)
                    self.advance(ident, State.DUMPING)
                elif state == State.DUMPING:
                    self.effect(ident, 'backup', driver, plan)
                    self.pin_backup(ident, driver.backup_manifest(ident))
                    self.advance(ident, State.REHEARSING_FRESH)
                elif state == State.REHEARSING_FRESH:
                    self.effect(ident, 'rehearsal', driver, plan)
                    self.advance(ident, State.APPLYING)
                elif state == State.APPLYING:
                    self.effect(ident, 'apply', driver, plan)
                    self.advance(ident, State.VERIFYING)
                elif state == State.VERIFYING:
                    self.effect(ident, 'verify', driver, plan)
                    self.advance(ident, State.OPENING)
                elif state == State.OPENING:
                    self.effect(ident, 'open', driver, plan)
                    # Installation update and outbox transition are one durable commit.
                    with self.transaction():
                        current = self.db.execute('SELECT revision FROM installations WHERE project=?', (row['project'],)).fetchone()
                        revision = current[0] if current else 0
                        if revision != plan['expected_revision']:
                            raise Conflict('installation_revision_changed')
                        self.db.execute('INSERT INTO installations VALUES(?,?,?,?,?) ON CONFLICT(project) DO UPDATE SET revision=excluded.revision,release=excluded.release,digest=excluded.digest,config=excluded.config',
                            (row['project'], revision + 1, plan['release_id'], plan['image_digest'], plan['config_revision']))
                        self.transition(ident, State.OPEN)
                elif state == State.FAILED:
                    self.advance(ident, State.RESTORING)
                elif state == State.RESTORING:
                    # Driver must deny restore of an old dump after writes were opened.
                    self.effect(ident, 'restore', driver, plan)
                    self.effect(ident, 'verify_restored', driver, plan)
                    self.effect(ident, 'open_restored', driver, plan)
                    self.advance(ident, State.RESTORED)
                else:
                    raise UnknownOutcome('manual_reconciliation_required')
        except Waiting as exc:
            with self.transaction():
                self.db.execute('UPDATE operations SET reason=? WHERE id=?', (str(exc), ident))
            # Keep per-project maintenance lock if already admitted.
            if self.get(ident)['state'] == 'requested':
                self.release(ident)
            return 'waiting'
        except Exception:
            state = State(self.get(ident)['state'])
            # An unknown opening may have admitted writes: never restore automatically.
            if state == State.OPENING:
                return 'opening'
            if state in (State.APPLYING, State.VERIFYING):
                self.advance(ident, State.FAILED)
                return 'failed'
            if state == State.RESTORING:
                self.advance(ident, State.MANUAL_INTERVENTION)
                return 'manual_intervention'
            # Preserve intent, maintenance and lock for reconciliation/retry.
            raise
