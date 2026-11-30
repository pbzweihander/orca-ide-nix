"""Real Nix/Git transactions in a temporary repository and explicit profile."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time

SOURCE = Path(__file__).resolve().parent


with tempfile.TemporaryDirectory(prefix="orca-updater-test-") as temporary:
    base = Path(temporary)
    repo = base / "repo"
    repo.mkdir()
    for name in ("flake.nix", "flake.lock", "update-profile.py"):
        shutil.copy(SOURCE / name, repo / name)
    (repo / "sources.json").write_text(json.dumps({"version": "1.4.280"}))
    (repo / "default.nix").write_text('''{ runCommand }:
let version = (builtins.fromJSON (builtins.readFile ./sources.json)).version;
in runCommand "orca-ide-${version}" {} "mkdir -p $out; echo ${version} > $out/version"
''')
    (repo / "update.sh").write_text('''#!/usr/bin/env bash
python3 -c 'import os,json,pathlib; data={"version":os.environ["TEST_VERSION"]}; data.update(json.loads(os.environ.get("TEST_EXTRA", "{}"))); pathlib.Path("sources.json").write_text(json.dumps(data))'
''')
    env = {**os.environ, "TEST_VERSION": "1.4.281", "ORCA_IDE_NIX_PROFILE": str(base / "profile")}
    def cmd(*args, check=True, environment=None):
        result = subprocess.run(args, cwd=repo, env=environment or env, text=True,
                                capture_output=True)
        if check and result.returncode:
            raise AssertionError((args, result.stdout, result.stderr))
        return result
    cmd("git", "init")
    cmd("git", "config", "user.name", "Updater test")
    cmd("git", "config", "user.email", "test@example.invalid")
    cmd("git", "config", "commit.gpgsign", "false")
    cmd("git", "add", ".")
    cmd("git", "commit", "-m", "fixture")
    cmd("nix", "profile", "install", "--profile", str(base / "profile"), f"{repo}#orca-ide")
    real_nix = shutil.which("nix")
    fakebin = base / "bin"
    fakebin.mkdir()
    wrapper = fakebin / "nix"
    wrapper.write_text(f'''#!/usr/bin/env python3
import os, pathlib, sys, time
args = sys.argv[1:]
if args[:2] == ["profile", "upgrade"] and os.environ.get("FAIL_UPGRADE"):
    sys.exit(42)
if args[:1] == ["build"] and os.environ.get("WAIT_BUILD"):
    pathlib.Path(os.environ["WAIT_BUILD"]).touch()
    time.sleep(60)
os.execv({real_nix!r}, [{real_nix!r}] + args)
''')
    wrapper.chmod(0o755)
    env["PATH"] = str(fakebin) + ":" + env["PATH"]
    def head():
        return cmd("git", "rev-parse", "HEAD").stdout.strip()
    def clean():
        assert not cmd("git", "status", "--porcelain").stdout
    before = head()
    failed = cmd("python3", "update-profile.py", check=False, environment={**env, "FAIL_UPGRADE": "1"})
    assert failed.returncode == 1 and head() != before, failed.stderr
    committed = head()
    result = cmd("python3", "update-profile.py", "--profile", str(base / "profile"))
    assert "UPDATED Orca IDE 1.4.280 -> 1.4.281" in result.stdout and head() == committed
    assert "UNCHANGED" in cmd("python3", "update-profile.py").stdout
    clean()
    for extras in ({"TEST_EXTRA": '{"hash":"replacement"}'}, {"TEST_VERSION": "1.4.279"}):
        result = cmd("python3", "update-profile.py", check=False, environment={**env, **extras})
        assert result.returncode == 1 and head() == committed, result.stderr
        clean()
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        marker = base / f"waiting-{sig}"
        process = subprocess.Popen(["python3", "update-profile.py"], cwd=repo,
                                   env={**env, "TEST_VERSION": "1.4.282", "WAIT_BUILD": str(marker)},
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 30
            while not marker.exists() and time.monotonic() < deadline:
                if process.poll() is not None:
                    raise AssertionError(process.communicate())
                time.sleep(0.05)
            assert marker.exists(), "build signal checkpoint not reached"
            process.send_signal(sig)
            stdout, stderr = process.communicate(timeout=10)
            assert process.returncode == 128 + sig, (stdout, stderr, process.returncode)
            assert "Traceback" not in stderr
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        assert head() == committed
        clean()

    # P3: real SSH signing while Git owns index.lock. Defer cancellation until
    # signing completes, retain the new commit, and finish profile upgrade later.
    key = base / "signing-key"
    cmd("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key))
    signer = base / "slow-sign"
    signer.write_text(f'''#!/usr/bin/env python3
import os, pathlib, sys, time
if os.environ.get("SIGN_MARKER"):
    pathlib.Path(os.environ["SIGN_MARKER"]).touch()
    while not pathlib.Path(os.environ["SIGN_RELEASE"]).exists():
        time.sleep(0.02)
os.execv({shutil.which("ssh-keygen")!r}, [{shutil.which("ssh-keygen")!r}] + sys.argv[1:])
''')
    signer.chmod(0o755)
    cmd("git", "config", "gpg.format", "ssh")
    cmd("git", "config", "user.signingkey", str(key))
    cmd("git", "config", "gpg.ssh.program", str(signer))
    cmd("git", "config", "commit.gpgsign", "true")
    for sig, version in ((signal.SIGTERM, "1.4.282"), (signal.SIGHUP, "1.4.283")):
        marker, release = base / f"sign-{sig}", base / f"release-{sig}"
        env["TEST_VERSION"] = version
        before_head = head()
        profile_before = cmd("nix", "profile", "list", "--profile", str(base / "profile"), "--json").stdout
        process = subprocess.Popen(["python3", "update-profile.py"], cwd=repo,
                                   env={**env, "SIGN_MARKER": str(marker), "SIGN_RELEASE": str(release)},
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 30
            while not marker.exists() and time.monotonic() < deadline:
                if process.poll() is not None:
                    raise AssertionError(process.communicate())
                time.sleep(0.05)
            assert marker.exists() and (repo / ".git/index.lock").exists()
            process.send_signal(sig)
            time.sleep(0.1)
            assert process.poll() is None, "cancellation interrupted signing"
            release.touch()
            stdout, stderr = process.communicate(timeout=15)
            assert process.returncode == 128 + sig and "Traceback" not in stderr, (stdout, stderr)
        finally:
            release.touch()
            if process.poll() is None:
                process.kill()
                process.wait()
        assert head() != before_head and not (repo / ".git/index.lock").exists()
        clean()
        assert profile_before == cmd("nix", "profile", "list", "--profile", str(base / "profile"), "--json").stdout
        committed = head()
        assert "UPDATED" in cmd("python3", "update-profile.py").stdout
        assert head() == committed
        assert "UNCHANGED" in cmd("python3", "update-profile.py").stdout
        clean()

    # Real update.sh interrupted inside curl: its owned scratch tree is removed.
    shutil.copy(SOURCE / "update.sh", repo / "update.sh")
    cmd("git", "add", "update.sh")
    cmd("git", "commit", "-m", "real metadata updater fixture")
    curl = fakebin / "curl"
    curl.write_text('''#!/usr/bin/env python3
import os, pathlib, sys, time
if "%{url_effective}" in sys.argv:
    print("https://github.com/stablyai/orca/releases/tag/v1.4.283", end="")
else:
    pathlib.Path(os.environ["CURL_MARKER"]).touch()
    time.sleep(60)
''')
    curl.chmod(0o755)
    marker = base / "curl-waiting"
    process = subprocess.Popen(["python3", "update-profile.py"], cwd=repo,
                               env={**env, "CURL_MARKER": str(marker)},
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 30
        while not marker.exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                raise AssertionError(process.communicate())
            time.sleep(0.05)
        assert marker.exists() and list(repo.glob(".update.*"))
        process.send_signal(signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 143, (stdout, stderr)
        assert not list(repo.glob(".update.*"))
        clean()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    print("PASS: real profile retry; TERM/HUP/INT build rollback; slow SSH signing TERM/HUP preserves commit, removes index.lock and retries; real metadata scratch cleanup")
