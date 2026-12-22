"""Cron lock: one run at a time, released by the system when the process ends."""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from _env import ROOT, ba

TESTS_DIR = Path(__file__).resolve().parent


class LockLocationTests(unittest.TestCase):
    def test_by_default_the_lock_lives_next_to_the_script_not_in_tmp(self):
        env = {k: v for k, v in os.environ.items() if k != "DATA_DIR"}
        code = "from blog_agent import config; print(config.LOCK_FILE)"
        lock = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, check=True
        ).stdout.strip()
        self.assertEqual(os.path.dirname(lock), str(ROOT))
        self.assertFalse(lock.startswith("/tmp"))


class LockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lock_path = os.path.join(self.tmp.name, ".blog_automation.lock")
        patcher = mock.patch.object(ba, "LOCK_FILE", self.lock_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self._release)

    def _release(self):
        if ba._lock_fd is not None:
            os.close(ba._lock_fd)
            ba._lock_fd = None

    def test_second_run_is_refused_while_the_first_holds_the_lock(self):
        self.assertTrue(ba.acquire_lock())
        first_fd = ba._lock_fd
        with self.assertLogs(ba.log, level="WARNING"):
            self.assertFalse(ba.acquire_lock())
        self.assertEqual(ba._lock_fd, first_fd)
        if os.name == "posix":
            self.assertEqual(os.stat(self.lock_path).st_mode & 0o777, 0o600)

    def test_lock_is_released_when_the_holder_crashes(self):
        child = textwrap.dedent(
            f"""
            import os, sys
            sys.path.insert(0, {str(TESTS_DIR)!r})
            from _env import ba
            ba.LOCK_FILE = {self.lock_path!r}
            assert ba.acquire_lock()
            os._exit(3)  # simulated crash: no cleanup code runs
            """
        )
        result = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertTrue(os.path.exists(self.lock_path))  # stale file left behind...
        self.assertTrue(ba.acquire_lock())  # ...but the lock is free

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "no O_NOFOLLOW on this platform")
    def test_symlinked_lock_file_is_not_followed(self):
        target = os.path.join(self.tmp.name, "victim")
        with open(target, "w") as f:
            f.write("keep")
        os.symlink(target, self.lock_path)
        with self.assertRaises(ba.ErrorConfiguracion):
            ba.acquire_lock()
        with open(target) as f:
            self.assertEqual(f.read(), "keep")

    def test_a_data_dir_that_cannot_be_used_is_explained(self):
        blocker = os.path.join(self.tmp.name, "a-file")
        with open(blocker, "w"):
            pass
        with mock.patch.object(ba, "DATA_DIR", os.path.join(blocker, "data")):
            with self.assertRaisesRegex(ba.ErrorConfiguracion, "DATA_DIR"):
                ba.acquire_lock()


if __name__ == "__main__":
    unittest.main()
