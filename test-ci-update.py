import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).parent.resolve()
spec = importlib.util.spec_from_file_location("ci", ROOT / "scripts/ci-update.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


def fixture(version, changed=False):
    doc = {"version": version}
    for system, arch in (("x86_64-linux", "amd64"), ("aarch64-linux", "arm64")):
        doc[system] = {"url": f"https://github.com/stablyai/orca/releases/download/v{version}/orca-ide_{version}_{arch}.deb", "hash": "sha512-" + ("B" if changed else "A") * 86 + "=="}
    return json.dumps(doc).encode()


class GateTests(unittest.TestCase):
    def test_release_boundaries(self):
        for mode in ("unchanged", "new", "downgrade", "replacement", "build-fail", "tamper", "multi"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / "sources.json"
                old = fixture("1.4.999" if mode == "multi" else "1.4.283")
                output = Path(directory) / "output"
                source.write_bytes(old)
                calls = []
                def run(args, **kwargs):
                    calls.append(args)
                    if args == ["bash", "update.sh"]:
                        version = {"new": "1.4.284", "build-fail": "1.4.284", "downgrade": "1.4.282", "tamper": "1.4.284", "multi": "1.4.1000"}.get(mode, "1.4.283")
                        source.write_bytes(fixture(version, mode == "replacement"))
                    if args == ["bash", "scripts/check.sh"] and mode == "tamper":
                        source.write_bytes(fixture("99.0.0"))
                    if args == ["bash", "scripts/check.sh"] and mode == "build-fail":
                        raise subprocess.CalledProcessError(1, args)
                previous = Path.cwd()
                try:
                    os.chdir(directory)
                    with patch.object(ci.subprocess, "run", side_effect=run), patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
                        if mode in ("downgrade", "replacement", "build-fail", "tamper"):
                            with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                                ci.main()
                        else:
                            ci.main()
                finally:
                    os.chdir(previous)
                self.assertEqual(["bash", "scripts/check.sh"] in calls, mode in ("new", "build-fail", "tamper", "multi"))
                if mode not in ("new", "multi"):
                    self.assertEqual(source.read_bytes(), old)

                if mode in ("unchanged", "new", "multi"):
                    self.assertEqual(output.read_text(), "changed=false\n" if mode == "unchanged" else "changed=true\n")
                else:
                    self.assertFalse(output.exists())

    def test_schema(self):
        for field, value in (("url", "https://example.invalid/asset"), ("hash", "sha512-bad")):
            doc = json.loads(fixture("1.4.284"))
            doc["x86_64-linux"][field] = value
            with self.assertRaises(ValueError):
                ci.validate(fixture("1.4.283"), json.dumps(doc).encode())
        with self.assertRaises(ValueError):
            ci.metadata(b"{}")

    def test_fixture_independent_of_release(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            for name in ("test-update.py", "update-profile.py", "update.sh"):
                shutil.copy(ROOT / name, target)
            (target / "sources.json").write_text('{"version":"9.9.999"}')
            subprocess.run(["python3", "test-update.py"], cwd=target, check=True)


if __name__ == "__main__":
    unittest.main()
