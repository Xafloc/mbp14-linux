"""Run the wifi sleep hook against a fake modprobe and a fake /sys/module."""
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
HOOK = os.path.join(ROOT, "system", "mbp14-wifi-sleep")

FAKE_MODPROBE = """#!/bin/bash
echo "$*" >> "$MODPROBE_LOG"
exit "${MODPROBE_EXIT:-0}"
"""


class WifiSleepHook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.bin = os.path.join(d, "bin")
        self.sys_module = os.path.join(d, "sys_module")
        self.run_dir = os.path.join(d, "run")
        self.log = os.path.join(d, "modprobe.log")
        for p in (self.bin, self.sys_module, self.run_dir):
            os.mkdir(p)
        modprobe = os.path.join(self.bin, "modprobe")
        with open(modprobe, "w") as f:
            f.write(FAKE_MODPROBE)
        os.chmod(modprobe, 0o755)
        self.mark = os.path.join(self.run_dir, "mbp14-wifi-sleep.unloaded")

    def tearDown(self):
        self.tmp.cleanup()

    def driver_loaded(self):
        os.mkdir(os.path.join(self.sys_module, "brcmfmac"))

    def hook(self, *args, modprobe_exit=0):
        env = dict(os.environ,
                   PATH=f"{self.bin}:{os.environ['PATH']}",
                   MODPROBE_LOG=self.log,
                   MODPROBE_EXIT=str(modprobe_exit),
                   MBP14_SYS_MODULE=self.sys_module,
                   MBP14_RUN_DIR=self.run_dir)
        return subprocess.run(["bash", HOOK, *args], env=env, capture_output=True, text=True)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def test_hibernate_cycle_unloads_then_reloads(self):
        self.driver_loaded()
        self.assertEqual(self.hook("pre", "hibernate").returncode, 0)
        self.assertTrue(os.path.exists(self.mark))
        self.assertEqual(self.hook("post", "hibernate").returncode, 0)
        self.assertEqual(self.calls(), ["-r brcmfmac_wcc brcmfmac", "brcmfmac"])
        self.assertFalse(os.path.exists(self.mark))

    def test_driver_not_loaded_is_left_alone_after_resume(self):
        self.hook("pre", "suspend")
        self.hook("post", "suspend")
        self.assertEqual(self.calls(), [])

    def test_failed_unload_does_not_block_sleep_or_reload(self):
        self.driver_loaded()
        r = self.hook("pre", "hibernate", modprobe_exit=1)
        self.assertEqual(r.returncode, 0)
        self.assertIn("could not unload", r.stderr)
        self.assertFalse(os.path.exists(self.mark))
        self.hook("post", "hibernate")
        self.assertEqual(self.calls(), ["-r brcmfmac_wcc brcmfmac"])

    def test_failed_reload_points_at_fixwifi(self):
        self.driver_loaded()
        self.hook("pre", "hibernate")
        r = self.hook("post", "hibernate", modprobe_exit=1)
        self.assertEqual(r.returncode, 0)
        self.assertIn("fixwifi", r.stderr)

    def test_stale_mark_is_cleared_by_pre(self):
        open(self.mark, "w").close()
        self.hook("pre", "suspend")
        self.hook("post", "suspend")
        self.assertEqual(self.calls(), [])

    def test_unknown_phase_does_nothing(self):
        self.driver_loaded()
        self.assertEqual(self.hook("bogus").returncode, 0)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()


class WifiSleepInstaller(unittest.TestCase):
    def test_installs_where_systemd_sleep_reads_hooks(self):
        # systemd-sleep runs hooks only from /usr/lib/systemd/system-sleep. A hook
        # in /etc/systemd/system-sleep is silently ignored (found 2026-11-30).
        with open(os.path.join(ROOT, "bin", "wifi-sleep-install")) as f:
            text = f.read()
        self.assertIn("\nHOOK=/usr/lib/systemd/system-sleep/mbp14-wifi-sleep\n", text)
