"""Saving the settings (and the recording and voice options) while another program holds the file for a moment: Windows
refuses to replace it ("Access is denied"), which answered the page with an error 500 before web tool 0.7.5. The write
is tried again for half a second, as the pack files already were."""
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import recordings
import settings


class WriteRetry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cdb-retry-")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _flaky_replace(self, fails):
        real = os.replace
        calls = {"n": 0}

        def replace(a, b):
            calls["n"] += 1
            if calls["n"] <= fails:
                raise PermissionError(5, "Access is denied")
            return real(a, b)
        return replace, calls

    def test_settings_save_waits_for_a_held_file(self):
        replace, calls = self._flaky_replace(3)
        s = dict(settings.DEFAULTS, port=8799)
        with mock.patch("os.replace", replace):
            settings.save(self.dir, s)
        self.assertEqual(calls["n"], 4)
        self.assertEqual(settings.load(self.dir)["port"], 8799)

    def test_recordings_options_wait_too(self):
        replace, calls = self._flaky_replace(2)
        target = os.path.join(self.dir, "recording-options.json")
        with mock.patch("os.replace", replace):
            recordings._write_json_atomic(target, {"modsDir": "x"})
        with open(target, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"modsDir": "x"})

    def test_a_file_held_for_good_still_says_so(self):
        replace, _ = self._flaky_replace(1000)
        with mock.patch("os.replace", replace), mock.patch("time.sleep"):
            with self.assertRaises(PermissionError):
                settings.save(self.dir, dict(settings.DEFAULTS))


if __name__ == "__main__":
    unittest.main()
