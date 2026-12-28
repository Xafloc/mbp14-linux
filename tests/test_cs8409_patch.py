"""Check the patch bin/cs8409-build applies to the pinned speaker driver."""
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PATCH = os.path.join(ROOT, "patches", "cs8409-jack-list.patch")
BUILD = os.path.join(ROOT, "bin", "cs8409-build")


def read(path):
    with open(path) as f:
        return f.read()


def old_side(patch, target):
    """The source lines the patch expects, padded so each hunk sits at its line number."""
    lines, wanted = [], False
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            wanted = line.endswith(" b/" + target)
        elif wanted and line.startswith("@@"):
            start = int(re.match(r"@@ -(\d+)", line).group(1))
            lines += [f"filler {n}" for n in range(len(lines) + 1, start)]
        elif wanted and lines_started(line) and (lines or target.startswith("makefiles")):
            lines.append(line[1:])
    return "\n".join(lines) + "\n"


def lines_started(line):
    return line == "" or (line[0] in " -" and not line.startswith("--- "))


class Cs8409Patch(unittest.TestCase):
    targets = ["makefiles/Makefile_cirrus", "patch_cirrus/cirrus_apple.h"]

    def apply(self, sources):
        with tempfile.TemporaryDirectory() as d:
            for name, text in sources.items():
                os.makedirs(os.path.dirname(os.path.join(d, name)), exist_ok=True)
                with open(os.path.join(d, name), "w") as f:
                    f.write(text)
            r = subprocess.run(["patch", "-s", "-f", "-p1", "-d", d, "-i", os.path.abspath(PATCH)],
                               capture_output=True, text=True)
            return r, {n: read(os.path.join(d, n)) for n in sources}

    def test_touches_only_the_files_we_build(self):
        self.assertEqual(re.findall(r"^diff --git a/\S+ b/(\S+)$", read(PATCH), re.M), self.targets)

    def test_applies_and_handles_the_linked_list(self):
        r, out = self.apply({t: old_side(read(PATCH), t) for t in self.targets})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("-DHDA_JACKTBL_LIST", out[self.targets[0]])
        self.assertIn("codec->jacktbl_last->next = jack;", out[self.targets[1]])

    def test_fails_on_source_it_does_not_match(self):
        r, _ = self.apply({t: "something else\n" for t in self.targets})
        self.assertNotEqual(r.returncode, 0)

    def test_build_applies_it_before_compiling_and_stops_on_failure(self):
        text = read(BUILD)
        step = re.search(r'^patch .*< "\$PATCH" \|\| die ', text, re.M)
        self.assertIsNotNone(step)
        self.assertLess(step.start(), text.index("\nmake "))
        self.assertIn("/../patches/cs8409-jack-list.patch", text)


if __name__ == "__main__":
    unittest.main()
