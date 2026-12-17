"""Check the UPower battery drop-in against what UPower accepts and what the battery did."""
import configparser
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
NAME = "70-mbp14-battery.conf"
CONF = os.path.join(ROOT, "system", NAME)
INSTALLER = os.path.join(ROOT, "bin", "battery-policy-install")

# The replacement battery powered off hard at this gauge reading (2026-12-16).
OBSERVED_DEATH_PCT = 4.0


def thresholds():
    cp = configparser.ConfigParser()
    cp.optionxform = str  # UPower keys are case-sensitive
    with open(CONF) as f:
        cp.read_file(f)
    s = cp["UPower"]
    return {k: float(s[k]) for k in ("PercentageLow", "PercentageCritical", "PercentageAction")}


class BatteryPolicy(unittest.TestCase):
    def test_filename_is_one_upower_reads(self):
        # UPower ignores drop-ins whose names don't match this (UPower.conf.d/README.md).
        self.assertRegex(NAME, r"^([0-9][0-9])-([a-zA-Z0-9-_])*\.conf$")

    def test_thresholds_are_ordered(self):
        t = thresholds()
        self.assertLess(t["PercentageAction"], t["PercentageCritical"])
        self.assertLess(t["PercentageCritical"], t["PercentageLow"])

    def test_action_fires_well_before_the_observed_power_off(self):
        # At least 2 points of margin above where the pack died, so a hibernate
        # image can still be written.
        self.assertGreaterEqual(thresholds()["PercentageAction"], OBSERVED_DEATH_PCT + 2)

    def test_only_overrides_percentages(self):
        # Policy switches (CriticalPowerAction, UsePercentageForPolicy) stay in UPower.conf.
        cp = configparser.ConfigParser()
        cp.optionxform = str
        with open(CONF) as f:
            cp.read_file(f)
        self.assertEqual(cp.sections(), ["UPower"])
        for key in cp["UPower"]:
            self.assertTrue(key.startswith("Percentage"), key)


class BatteryPolicyInstaller(unittest.TestCase):
    def setUp(self):
        with open(INSTALLER) as f:
            self.text = f.read()

    def test_installs_into_the_drop_in_directory(self):
        self.assertIn(f"\nCONF=/etc/UPower/UPower.conf.d/{NAME}\n", self.text)

    def test_restarts_upower_on_install_and_uninstall(self):
        # UPower reads its config only at start; without a restart nothing changes.
        self.assertEqual(len(re.findall(r"systemctl try-restart upower\.service", self.text)), 2)


if __name__ == "__main__":
    unittest.main()
