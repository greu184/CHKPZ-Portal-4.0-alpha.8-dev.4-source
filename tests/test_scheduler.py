import datetime as dt
import tempfile
import unittest
from pathlib import Path
from agent.scheduler import Scheduler, occurrences, UTC


def rule(**kw):
    return dict(project='synthetic', task_key='sync', timezone='Europe/Berlin', hour=2, minute=30,
        weekdays=list(range(7)), monthdays=list(range(1,32)), months=list(range(1,13)),
        missed='coalesce_once', overlap='queue', idempotent=True, **kw)


class SchedulerTest(unittest.TestCase):
    def test_dst_spring_skip_and_fall_once(self):
        spring = occurrences(rule(), dt.datetime(2026,3,29,tzinfo=UTC), dt.datetime(2026,3,30,tzinfo=UTC))
        self.assertEqual(spring, [])
        fall = occurrences(rule(), dt.datetime(2026,10,25,tzinfo=UTC), dt.datetime(2026,10,26,tzinfo=UTC))
        self.assertEqual(len(fall), 1)
        self.assertEqual(fall[0][1], int(dt.datetime(2026,10,25,0,30,tzinfo=UTC).timestamp()))

    def test_restart_duplicate_ack_and_idempotent_dispatch(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'s.sqlite'
            now=int(dt.datetime(2026,12,10,0,tzinfo=UTC).timestamp())
            s=Scheduler(path)
            self.assertTrue(s.sync('one',1,rule(),now)['ack'])
            self.assertTrue(s.sync('one',1,rule(),now)['ack'])
            with self.assertRaises(ValueError):
                s.sync('one',1,{**rule(),'hour':3},now)
            calls=[]
            def dispatch(r, ident):
                calls.append(ident)
                raise RuntimeError('synthetic unavailable')
            s.tick(dispatch, now+2*3600)
            self.assertEqual(len(calls),1)
            s.db.close()
            s=Scheduler(path)
            s.tick(lambda r,i: calls.append(i) or 'succeeded', now+2*3600+61)
            self.assertEqual(len(calls),2)
            self.assertEqual(calls[0],calls[1])
            s.tick(lambda r,i: self.fail('duplicate'), now+2*3600+62)
            s.db.close()
