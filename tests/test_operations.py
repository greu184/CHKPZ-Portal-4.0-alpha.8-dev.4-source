import tempfile
import time
import unittest
from pathlib import Path
from agent.operations import Journal, Conflict, Waiting, space_admission


class Driver:
    def __init__(self, crash=None):
        self.effects = []
        self.crash = crash

    def preflight(self, plan, ident):
        pass

    def perform(self, step, plan, ident):
        self.effects.append(step)
        if step == self.crash:
            self.crash = None
            raise SystemExit('simulated process death after effect')

    def reconcile(self, step, plan, ident):
        return 'done' if step in self.effects else 'not_applied'

    def backup_manifest(self, ident):
        return {'verified': True, 'rehearsed': True, 'checksum': 'a' * 64}


class OperationTest(unittest.TestCase):
    def test_each_crash_is_reconciled_without_repeating_effect(self):
        for crash in ('maintenance', 'backup', 'rehearsal', 'apply', 'verify', 'open'):
            with self.subTest(crash=crash), tempfile.TemporaryDirectory() as td:
                path = Path(td)/'journal.sqlite'
                j = Journal(path)
                plan = dict(expected_revision=0, release_id='r1', image_digest='sha256:'+'a'*64, config_revision=1)
                j.submit('op', 'actor', 'project', 'key', 'deployment', plan, int(time.time())+300)
                self.assertEqual(j.submit('other-id', 'actor', 'project', 'key', 'deployment', plan, 1), 'op')
                with self.assertRaises(Conflict):
                    j.submit('op', 'actor', 'project', 'key', 'deployment', {**plan, 'config_revision': 2}, 1)
                driver = Driver(crash)
                with self.assertRaises(SystemExit):
                    j.run_deployment('op', driver)
                j.db.close()
                j = Journal(path)
                self.assertEqual(j.run_deployment('op', driver), 'open')
                self.assertEqual(len(driver.effects), len(set(driver.effects)))
                self.assertEqual(j.db.execute('SELECT revision FROM installations').fetchone()[0], 1)
                self.assertEqual(j.db.execute('SELECT count(*) FROM rollback_sets WHERE pinned=1').fetchone()[0], 1)
                j.db.close()

    def test_abort_restores_availability_and_preserves_backup(self):
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td)/'j.sqlite')
            j.submit('op', 'a', 'p', 'k', 'deployment', {}, int(time.time())+100)
            j.advance('op', 'admitted')
            j.advance('op', 'dumping')
            j.pin_backup('op', {'verified': True, 'rehearsed': True, 'checksum': 'b'*64})
            j.request_cancel('op')
            driver = Driver()
            self.assertEqual(j.run_deployment('op', driver), 'aborted')
            self.assertEqual(driver.effects, ['abort_maintenance'])
            self.assertEqual(j.db.execute('SELECT pinned FROM rollback_sets').fetchone()[0], 1)
            j.db.close()

    def test_pool_budget_and_heavy_serialization(self):
        with self.assertRaises(Waiting):
            space_admission([dict(free_usable=119, incremental_peak=100, emergency_reserve=10)])
        space_admission([dict(free_usable=130, incremental_peak=100, emergency_reserve=10)])
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td)/'j.sqlite')
            j.submit('a','a','p','k','deployment',{},1)
            j.submit('b','a','q','k','deployment',{},1)
            j.acquire('a')
            with self.assertRaises(Waiting):
                j.acquire('b')
            j.db.close()
