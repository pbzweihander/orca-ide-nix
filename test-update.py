import contextlib
import fcntl
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import tempfile
import shutil
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("updater", pathlib.Path(__file__).with_name("update-profile.py"))
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class UpdateTests(unittest.TestCase):
    def scenario(self, mode):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / ".git").mkdir()
            source = root / "sources.json"
            source.write_text(json.dumps({"version": "1.4.280"}))
            original = source.read_bytes()
            old = "/nix/store/old-orca-ide-1.4.280"
            new = old if mode == "latest" else "/nix/store/new-orca-ide-1.4.283"
            entry = {"originalUrl": "git+" + root.as_uri(), "attrPath": "packages.x86_64-linux.orca-ide", "storePaths": [old]}
            calls = []

            failed_upgrade = False
            current_head = "before"
            def run(*args, **_kwargs):
                nonlocal failed_upgrade, current_head
                calls.append(args)
                if args == ("git", "rev-parse", "HEAD"):
                    return current_head
                if args[:2] == ("git", "commit") and mode == "commit_error":
                    current_head = "after"
                    raise subprocess.CalledProcessError(1, args)
                if args[:3] == ("nix", "profile", "list"):
                    return json.dumps({"elements": {"orca-ide": entry}})
                if args == ("bash", "update.sh"):
                    if mode == "network":
                        raise subprocess.CalledProcessError(22, args)
                    if mode == "hash":
                        source.write_text(json.dumps({"version": "1.4.280", "hash": "changed"}))
                    elif mode == "downgrade":
                        source.write_text(json.dumps({"version": "1.4.279"}))
                    elif mode != "latest":
                        source.write_text(json.dumps({"version": "1.4.283"}))
                if args[:2] == ("nix", "eval"):
                    return new
                if args[:2] == ("nix", "build"):
                    if mode == "signal":
                        raise SystemExit(143)
                    if mode == "build":
                        raise subprocess.CalledProcessError(1, args)
                    return new
                if args[:3] == ("nix", "profile", "upgrade"):
                    if mode in ("upgrade", "retry") and not failed_upgrade:
                        failed_upgrade = True
                        raise subprocess.CalledProcessError(1, args)
                    entry["storePaths"] = [new]
                return ""

            with patch.object(updater, "ROOT", root), patch.object(updater, "run", run), patch("sys.argv", ["update-profile.py"]), contextlib.redirect_stdout(io.StringIO()) as output:
                if mode in ("hash", "downgrade"):
                    with self.assertRaises(RuntimeError):
                        updater.main()
                elif mode == "signal":
                    with self.assertRaises(SystemExit) as error:
                        updater.main()
                    self.assertEqual(error.exception.code, 143)
                elif mode in ("network", "build", "upgrade", "retry", "commit_error"):
                    with self.assertRaises(subprocess.CalledProcessError):
                        updater.main()
                    if mode == "retry":
                        updater.main()
                else:
                    updater.main()
            commits = [c for c in calls if c[:2] == ("git", "commit")]
            self.assertEqual(len(commits), 1 if mode in ("new", "upgrade", "retry", "commit_error") else 0)
            self.assertEqual(entry["storePaths"], [new if mode in ("new", "retry") else old])
            if mode in ("network", "build", "latest", "hash", "downgrade", "signal"):
                self.assertEqual(source.read_bytes(), original)
            if mode in ("hash", "downgrade"):
                self.assertFalse(any(c[:2] == ("nix", "build") for c in calls))
            if mode == "commit_error":
                self.assertEqual(json.loads(source.read_text())["version"], "1.4.283")
                self.assertFalse(any(c[:2] == ("git", "reset") for c in calls))
            if mode == "new":
                self.assertLess(next(i for i,c in enumerate(calls) if c[:2] == ("nix", "build")), calls.index(commits[0]))
                self.assertIn("restart Orca to apply", output.getvalue())
            if mode == "latest":
                self.assertIn("UNCHANGED", output.getvalue())
                self.assertFalse(any(c[:2] == ("nix", "build") for c in calls))

    def test_boundaries(self):
        for mode in ("latest", "new", "build", "network", "upgrade", "retry", "hash", "downgrade", "signal", "commit_error"):
            with self.subTest(mode=mode):
                self.scenario(mode)

    def test_lock_and_dirty_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / ".git").mkdir()
            with patch.object(updater, "ROOT", root), patch("sys.argv", ["update-profile.py"]):
                with open(root / ".git/update-profile.lock", "w") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    with patch.object(updater, "run") as run, contextlib.redirect_stdout(io.StringIO()) as output:
                        updater.main()
                        run.assert_not_called()
                        self.assertIn("another update is running", output.getvalue())
                with patch.object(updater, "run", return_value=" M sources.json"):
                    with self.assertRaisesRegex(RuntimeError, "must be clean"):
                        updater.main()

    def test_mobile_latest_selects_desktop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            shutil.copy(pathlib.Path(__file__).with_name("update.sh"), root)
            fixture = {"version": "1.4.283"}
            for system, arch in (("x86_64-linux", "amd64"), ("aarch64-linux", "arm64")):
                fixture[system] = {"url": f"https://github.com/stablyai/orca/releases/download/v1.4.283/orca-ide_1.4.283_{arch}.deb", "hash": "sha512-" + "A" * 86 + "=="}
            (root / "sources.json").write_text(json.dumps(fixture, indent=2) + "\n")
            fake = root / "curl"
            fake.write_text('''#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
if "%{url_effective}" in args:
    import os
    print("https://github.com/stablyai/orca/releases/tag/" + os.environ.get("FAKE_TAG", "android-v0.0.72"), end="")
elif any("api.github.com" in a for a in args):
    print(json.dumps([
        {"tag_name":"android-v0.0.72","draft":False,"prerelease":False,"assets":[]},
        {"tag_name":"v1.4.284","draft":False,"prerelease":True,"assets":[]},
        {"tag_name":"v1.4.283","draft":False,"prerelease":False,"assets":[{"name":"latest-linux.yml"},{"name":"latest-linux-arm64.yml"}]}
    ]))
else:
    if any("/v1.4.284/" in a for a in args):
        print("404", end="")
        sys.exit(22)
    target = pathlib.Path(args[args.index("--output") + 1])
    arch = "arm64" if any("arm64.yml" in a for a in args) else "amd64"
    source = json.loads(pathlib.Path("sources.json").read_text())
    key = "aarch64-linux" if arch == "arm64" else "x86_64-linux"
    target.write_text(json.dumps({"version":"1.4.283","files":[{"url":f"orca-ide_1.4.283_{arch}.deb","sha512":source[key]["hash"].removeprefix("sha512-")}]}))
    print("200", end="")
''')
            fake.chmod(0o755)
            before = (root / "sources.json").read_bytes()
            subprocess.run(["bash", "update.sh"], cwd=root,
                           env={**os.environ, "PATH": str(root) + ":" + os.environ["PATH"]}, check=True)
            self.assertEqual((root / "sources.json").read_bytes(), before)
            subprocess.run(["bash", "update.sh"], cwd=root,
                           env={**os.environ, "FAKE_TAG": "v1.4.284", "PATH": str(root) + ":" + os.environ["PATH"]}, check=True)
            self.assertEqual((root / "sources.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
