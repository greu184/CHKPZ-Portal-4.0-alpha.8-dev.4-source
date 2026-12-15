"""Single-owner SQLite ledger and leased queue. All state changes commit before return."""
import contextlib
import datetime
import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from app.domain.canonical import canonical_bytes, receipt_id, ContractError
from app.ingest.validation import validate, event_id

MIB = 1024 * 1024
HORIZON = 30 * 86400
MAX_BYTES = 400 * MIB
# Reserve room for WAL frames, indexes, cache and a bounded IPC transaction.
PAGE_BUDGET = 390 * MIB


class Refusal(Exception):
    def __init__(self, status, code):
        self.status, self.code = status, code


def stamp(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Spool:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self.lock = threading.RLock()
        self.rates = {}
        self.worker_status = {"state":"unknown","last_seen":None}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA wal_autocheckpoint=0")
        self.db.execute(f"PRAGMA max_page_count={PAGE_BUDGET // self.db.execute('PRAGMA page_size').fetchone()[0]}")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS sources (
          id TEXT PRIMARY KEY, config TEXT NOT NULL, checksum TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS receipts (
          source TEXT NOT NULL, event TEXT NOT NULL, hash TEXT NOT NULL,
          received REAL NOT NULL, state TEXT NOT NULL, processed REAL, error TEXT,
          payload BLOB, charge INTEGER NOT NULL, lease TEXT, lease_until REAL,
          attempts INTEGER NOT NULL DEFAULT 0, project TEXT NOT NULL,
          PRIMARY KEY(source,event));
        CREATE INDEX IF NOT EXISTS pending_idx ON receipts(state,lease_until,received);
        CREATE INDEX IF NOT EXISTS source_queue ON receipts(source,state);
        CREATE TABLE IF NOT EXISTS counters (key TEXT PRIMARY KEY, value INTEGER NOT NULL);
        """)
        if self.db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("spool integrity failure")
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def physical(self):
        return sum(Path(str(self.path) + suffix).stat().st_size
                   for suffix in ("", "-wal", "-shm") if Path(str(self.path) + suffix).exists())

    @contextlib.contextmanager
    def tx(self):
        with self.lock:
            try:
                if self.physical() > MAX_BYTES - 4*MIB:
                    raise Refusal(503, "spool_unavailable")
                self.db.execute("BEGIN IMMEDIATE")
                yield
                if self.physical() > MAX_BYTES - 2*MIB:
                    raise Refusal(503, "spool_unavailable")
                self.db.execute("COMMIT")
            except (sqlite3.Error, OSError):
                if self.db.in_transaction:
                    self.db.rollback()
                raise Refusal(503, "spool_unavailable") from None
            except BaseException:
                if self.db.in_transaction:
                    self.db.rollback()
                raise
            finally:
                # No other reader can pin WAL; committed rows remain durable if checkpoint fails.
                try:
                    self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.Error:
                    pass

    def configs(self):
        result = {}
        for row in self.db.execute("SELECT * FROM sources"):
            if token_hash(row["config"]) != row["checksum"]:
                raise Refusal(503, "cache_incomplete")
            try:
                obj = json.loads(row["config"])
            except (ValueError, TypeError):
                raise Refusal(503, "cache_incomplete") from None
            if not isinstance(obj,dict) or not obj.get("complete"):
                raise Refusal(503, "cache_incomplete")
            result[row["id"]] = obj
        return result

    def configure(self, source, config, expected):
        with self.tx():
            configs = self.configs()
            old = configs.get(source)
            if old == config:
                return
            if (old["revision"] if old else 0) != expected or config["revision"] != expected+1:
                raise Refusal(409, "payload_conflict")
            if old and old["project_id"] != config["project_id"]:
                raise Refusal(409, "payload_conflict")
            if not 0 < config["quota_bytes"] <= 300*MIB:
                raise Refusal(422, "schema_violation")
            configs[source] = config
            if len(configs) > 300 or sum(c["quota_bytes"] for c in configs.values()) > 300*MIB:
                raise Refusal(429, "quota_exceeded")
            raw = canonical_bytes(config).decode()
            if len(raw.encode()) > 65536:
                raise Refusal(413, "event_too_large")
            self.db.execute("INSERT INTO sources VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET config=excluded.config,checksum=excluded.checksum",
                            (source, raw, token_hash(raw)))

    def authenticate(self, token):
        if not token or len(token) > 256:
            raise Refusal(401, "token_invalid")
        h = token_hash(token)
        now = self.clock()
        with self.lock:
            for source, config in self.configs().items():
                current = secrets.compare_digest(h, config["token_hash"])
                nxt = secrets.compare_digest(h, config.get("token_hash_next") or "")
                if not (current or nxt):
                    continue
                if config.get("revoked_at"):
                    raise Refusal(401, "token_invalid")
                if not config["enabled"]:
                    raise Refusal(403, "source_disabled")
                if current and (config.get("current_expires_at") is None or now < config["current_expires_at"]):
                    return source, config
                if nxt and now >= config["next_valid_from"]:
                    return source, config
            raise Refusal(401, "token_invalid")

    def consume(self, source, count):
        with self.lock:
            now = self.clock()
            available, last = self.rates.get(source, (20, now))
            available = min(20, available + max(0, now-last)*5)
            allowed = min(count, int(available))
            self.rates[source] = (available-allowed, now)
            return allowed

    def receipt(self, row, duplicate=False):
        result = dict(event_id=row["event"], receipt_id=receipt_id(row["source"], row["event"]),
                      state=row["state"], received_at=stamp(row["received"]), payload_hash=row["hash"])
        if duplicate:
            result["duplicate"] = True
        if row["processed"] is not None:
            result["processed_at"] = stamp(row["processed"])
        if row["error"]:
            result["error_code"] = row["error"]
        return result

    def get(self, source, eid):
        with self.lock:
            row = self.db.execute("SELECT * FROM receipts WHERE source=? AND event=?", (source,eid)).fetchone()
            if not row or self.clock()-row["received"] >= HORIZON:
                raise Refusal(404, "receipt_not_found")
            return self.receipt(row)

    def accept(self, source, config, event):
        raw = canonical_bytes(event)
        if len(raw) > 65536:
            raise Refusal(413, "event_too_large")
        eid = event_id(event["event_id"])
        h = hashlib.sha256(raw).hexdigest()
        now = self.clock()
        with self.tx():
            # Revalidate revision after authentication, including concurrent revocations.
            if self.configs().get(source) != config:
                raise Refusal(503, "cache_incomplete")
            old = self.db.execute("SELECT * FROM receipts WHERE source=? AND event=?", (source,eid)).fetchone()
            if old and (now-old["received"] < HORIZON or old["state"] == "pending"):
                if old["hash"] != h:
                    raise Refusal(409, "payload_conflict")
                return 200, self.receipt(old, True)
            validate(event, config["event_code_schemas"], now)
            charge = len(raw)
            used, ledger = self.db.execute("SELECT COALESCE(SUM(charge),0),COUNT(*) FROM receipts WHERE source=?", (source,)).fetchone()
            if used+charge > config["quota_bytes"]:
                raise Refusal(429, "quota_exceeded")
            # Bound retained receipt overhead independently per source; prevent ledger starvation.
            if not old and (ledger+1)*512 > max(20*1024, config["quota_bytes"]//4):
                raise Refusal(429, "quota_exceeded")
            if old:
                self.db.execute("DELETE FROM receipts WHERE source=? AND event=?", (source,eid))
            self.db.execute("INSERT INTO receipts(source,event,hash,received,state,payload,charge,project) VALUES(?,?,?,?,?,?,?,?)",
                            (source,eid,h,now,"pending",raw,charge,config["project_id"]))
            row = self.db.execute("SELECT * FROM receipts WHERE source=? AND event=?", (source,eid)).fetchone()
            return 202, self.receipt(row)

    def lease(self):
        now = self.clock()
        with self.tx():
            rows = self.db.execute("SELECT * FROM receipts WHERE state='pending' AND (lease_until IS NULL OR lease_until<=?) ORDER BY received LIMIT 8", (now,)).fetchall()
            lease = str(uuid.uuid4())
            result = []
            for row in rows:
                self.db.execute("UPDATE receipts SET lease=?,lease_until=?,attempts=attempts+1 WHERE source=? AND event=?", (lease,now+60,row["source"],row["event"]))
                result.append(dict(source=row["source"],project=row["project"],event=row["event"],hash=row["hash"],
                                   received=row["received"],payload=row["payload"].decode(),lease=lease))
            return result

    def ack(self, source, eid, lease, conflict):
        with self.tx():
            self.db.execute("UPDATE receipts SET state=?,processed=?,error=?,payload=NULL,charge=0,lease=NULL,lease_until=NULL WHERE source=? AND event=? AND lease=? AND state='pending'",
                            ("rejected" if conflict else "processed", self.clock(), "payload_conflict" if conflict else None, source,eid,lease))

    def cleanup(self):
        with self.tx():
            self.db.execute("DELETE FROM receipts WHERE rowid IN (SELECT rowid FROM receipts WHERE state!='pending' AND received<=? LIMIT 200)", (self.clock()-HORIZON,))

    def diagnostics(self):
        with self.lock:
            now = self.clock()
            items = []
            for source, config in self.configs().items():
                n, used, oldest, retries = self.db.execute("SELECT COUNT(*),COALESCE(SUM(charge),0),MIN(received),COALESCE(SUM(MAX(attempts-1,0)),0) FROM receipts WHERE source=? AND state='pending'", (source,)).fetchone()
                rejected = self.db.execute("SELECT COUNT(*) FROM receipts WHERE source=? AND state='rejected'", (source,)).fetchone()[0]
                done = self.db.execute("SELECT COUNT(*) FROM receipts WHERE source=? AND state='processed' AND processed>=?", (source,now-60)).fetchone()[0]
                items.append(dict(source_id=source,project_id=config["project_id"],enabled=config["enabled"],revision=config["revision"],
                                  quota_bytes=config["quota_bytes"],used_bytes=used,depth=n,oldest_age=max(0,int(now-oldest)) if oldest else 0,
                                  retries=retries,dlq=rejected,throughput_per_sec=done/60,drain_estimate_sec=n/(done/60) if done else None))
            physical = self.physical()
            return dict(ready=physical < MAX_BYTES-2*MIB,physical_bytes=physical,limit_bytes=MAX_BYTES,
                        depth=sum(x["depth"] for x in items),sources=items,worker=self.worker_status.copy())
