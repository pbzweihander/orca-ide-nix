"""Build, commit, then upgrade only this repository's profile entry."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
import pathlib
import signal
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent


@contextmanager
def defer_signals():
    """Finish Git's lock-owning transaction before acting on cancellation."""
    pending = []
    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    try:
        for sig in previous:
            signal.signal(sig, lambda number, _frame: pending.append(number))
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        if pending:
            sys.exit(128 + pending[0])


def run(*args, env=None):
    with subprocess.Popen(args, cwd=ROOT, text=True, stdout=subprocess.PIPE,
                          start_new_session=True, env=env) as child:
        try:
            output, _ = child.communicate()
        except BaseException:
            # Let Git/shell traps release locks before resorting to SIGKILL.
            with defer_signals():
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    child.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.communicate()
            raise
        if child.returncode:
            raise subprocess.CalledProcessError(child.returncode, args)
        return output.strip()


def profile_entry(profile_args=()):
    entries = json.loads(run("nix", "profile", "list", *profile_args, "--json"))["elements"]
    matches = [(name, entry) for name, entry in entries.items()
               if entry.get("originalUrl") == ROOT.as_uri().replace("file:", "git+file:")
               and entry.get("attrPath", "").endswith(".orca-ide")]
    if len(matches) != 1:
        raise RuntimeError("Expected exactly one installed orca-ide entry from this repository")
    return matches[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", default=os.environ.get("ORCA_IDE_NIX_PROFILE"))
    options = parser.parse_args()
    # Profile paths are mutable symlinks; never resolve them into a store path.
    profile_args = ("--profile", os.path.abspath(os.path.expanduser(options.profile))) if options.profile else ()
    with open(ROOT / ".git" / "update-profile.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("SKIPPED Orca IDE update: another update is running")
            return
        if run("git", "status", "--porcelain"):
            raise RuntimeError("Repository must be clean before an automated update")
        name, entry = profile_entry(profile_args)
        old = pathlib.Path(entry["storePaths"][0]).name.split("-orca-ide-", 1)[1]
        source = ROOT / "sources.json"
        previous = source.read_bytes()
        previous_head = run("git", "rev-parse", "HEAD")
        committed = False
        try:
            # Python owns this directory even if the shell cannot run its trap.
            with tempfile.TemporaryDirectory(prefix=".update.", dir=ROOT) as scratch:
                run("bash", "update.sh", env={**os.environ, "ORCA_IDE_UPDATE_TMPDIR": scratch})
            new = json.loads(source.read_text())["version"]
            changed = source.read_bytes() != previous
            if changed and new == json.loads(previous)["version"]:
                raise RuntimeError("Release metadata changed for the same version; refusing possible asset replacement")
            if tuple(map(int, new.split("."))) < tuple(map(int, old.split("."))):
                raise RuntimeError("Refusing automatic downgrade")
            # Evaluation also detects a commit from an earlier failed upgrade.
            target = run("nix", "eval", "--raw", ".#orca-ide.outPath")
            if not changed and entry["storePaths"] == [target]:
                print(f"UNCHANGED Orca IDE {new}")
                return
            built = run("nix", "build", "--no-link", "--print-out-paths", ".#orca-ide")
            if built != target:
                raise RuntimeError("Build output did not match evaluated package")
            if changed:
                with defer_signals():
                    run("git", "add", "sources.json")
                    run("git", "commit", "-m", f"orca-ide: update to {new}", "--", "sources.json")
                    committed = True
            run("nix", "profile", "upgrade", *profile_args, name)
            if profile_entry(profile_args)[1]["storePaths"] != [target]:
                raise RuntimeError("Profile upgrade did not select the built package")
            print(f"UPDATED Orca IDE {old} -> {new}; restart Orca to apply")
        except BaseException:
            try:
                with defer_signals():
                    # HEAD is authoritative even if commit returned an error or
                    # cancellation arrived before Python recorded its success.
                    if not committed and run("git", "rev-parse", "HEAD") == previous_head:
                        source.write_bytes(previous)
                        run("git", "reset", "--quiet", "--", "sources.json")
            except Exception as recovery_error:
                print(f"ERROR restoring sources: {recovery_error}; inspect git status and .git/index.lock before retrying", file=sys.stderr)
            raise


if __name__ == "__main__":
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, lambda number, _frame: sys.exit(128 + number))
    try:
        main()
    except Exception as error:
        print(f"ERROR Orca IDE update: {error}", file=sys.stderr)
        sys.exit(1)
