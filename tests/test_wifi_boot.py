"""Run the boot-time wifi recovery against a fake modprobe, sleep and sysfs."""
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPT = os.path.join(ROOT, "system", "mbp14-wifi-boot")
DEV = "0000:02:00.0"

# Loading brcmfmac marks the module loaded, and binds the chip when FAKE_BIND says so.
FAKE_MODPROBE = """#!/bin/bash
echo "$*" >> "$MODPROBE_LOG"
if [[ $1 == -r ]]; then
  rmdir "$MBP14_SYS_MODULE/brcmfmac" 2>/dev/null
else
  mkdir -p "$MBP14_SYS_MODULE/brcmfmac"
  [[ ${FAKE_BIND:-0} == 1 ]] && mkdir -p "$FAKE_DEV/driver"
fi
exit 0
"""


class WifiBootRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.bin = os.path.join(d, "bin")
        self.sys_module = os.path.join(d, "sys_module")
        self.pci = os.path.join(d, "pci")
        self.dev = os.path.join(self.pci, "devices", DEV)
        self.log = os.path.join(d, "modprobe.log")
        for p in (self.bin, self.sys_module, self.dev):
            os.makedirs(p)
        for name, body in (("modprobe", FAKE_MODPROBE), ("sleep", "#!/bin/sh\nexit 0\n")):
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, 0o755)
        for f in ("remove", "rescan"):
            target = self.dev if f == "remove" else self.pci
            open(os.path.join(target, f), "w").close()

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, bind_on_load=False):
        env = dict(os.environ,
                   PATH=f"{self.bin}:{os.environ['PATH']}",
                   MODPROBE_LOG=self.log,
                   FAKE_BIND="1" if bind_on_load else "0",
                   FAKE_DEV=self.dev,
                   MBP14_PCI_ROOT=self.pci,
                   MBP14_SYS_MODULE=self.sys_module,
                   MBP14_WIFI_WAIT="5", MBP14_WIFI_SETTLE="2")
        return subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def written(self, path):
        with open(path) as f:
            return f.read()

    def test_working_chip_is_left_alone(self):
        os.mkdir(os.path.join(self.sys_module, "brcmfmac"))
        os.mkdir(os.path.join(self.dev, "driver"))
        r = self.run_script()
        self.assertEqual(r.returncode, 0)
        self.assertIn("is up", r.stdout)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.written(os.path.join(self.pci, "rescan")), "")

    def test_driver_never_loaded_is_left_alone(self):
        r = self.run_script()
        self.assertEqual(r.returncode, 0)
        self.assertIn("isn't loaded", r.stdout)
        self.assertEqual(self.calls(), [])

    def test_failed_probe_is_recovered_by_remove_and_rescan(self):
        os.mkdir(os.path.join(self.sys_module, "brcmfmac"))
        r = self.run_script(bind_on_load=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("is back", r.stdout)
        self.assertEqual(self.calls(), ["-r brcmfmac_wcc brcmfmac", "brcmfmac"])
        self.assertEqual(self.written(os.path.join(self.dev, "remove")), "1\n")
        self.assertEqual(self.written(os.path.join(self.pci, "rescan")), "1\n")

    def test_chip_that_stays_wedged_fails_with_cold_boot_advice(self):
        os.mkdir(os.path.join(self.sys_module, "brcmfmac"))
        r = self.run_script(bind_on_load=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("shut down fully", r.stderr)
        # Two tries, each an unload and a load.
        self.assertEqual(len(self.calls()), 4)


class WifiBootInstaller(unittest.TestCase):
    def test_unit_runs_the_installed_script_without_blocking_boot(self):
        with open(os.path.join(ROOT, "system", "mbp14-wifi-boot.service")) as f:
            unit = f.read()
        with open(os.path.join(ROOT, "bin", "wifi-boot-install")) as f:
            installer = f.read()
        self.assertIn("\nSCRIPT=/usr/local/sbin/mbp14-wifi-boot\n", installer)
        self.assertIn("\nExecStart=/usr/local/sbin/mbp14-wifi-boot\n", unit)
        self.assertIn("\nType=exec\n", unit)


if __name__ == "__main__":
    unittest.main()
