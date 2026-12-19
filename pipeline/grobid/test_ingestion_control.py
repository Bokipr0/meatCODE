import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest

import ingestion_control


class PauseTests(unittest.TestCase):
    def test_explicit_pause_and_invalid_policy_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            self.assertFalse(ingestion_control.paused(out))
            p = out / 'pause.json'
            p.write_text('{"paused":true}')
            self.assertTrue(ingestion_control.paused(out))
            p.write_text('invalid')
            self.assertTrue(ingestion_control.paused(out))

    def test_window_prevents_daytime_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out/'pause.json').write_text(json.dumps({'paused':False,
                'resume_not_before':'2026-11-19T22:00:00+01:00',
                'resume_until':'2026-11-20T06:00:00+01:00'}))
            def when(s):return dt.datetime.fromisoformat(s)
            self.assertTrue(ingestion_control.paused(out,when('2026-11-19T16:00:00+01:00')))
            self.assertFalse(ingestion_control.paused(out,when('2026-11-19T22:00:00+01:00')))
            self.assertFalse(ingestion_control.paused(out,when('2026-11-20T05:59:00+01:00')))
            self.assertTrue(ingestion_control.paused(out,when('2026-11-20T06:00:00+01:00')))


if __name__ == '__main__':
    unittest.main()
