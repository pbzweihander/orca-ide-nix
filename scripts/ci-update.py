"""Validate a release candidate; never commit or touch a user profile."""
import json
import os
import pathlib
import re
import subprocess
import sys


def metadata(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate metadata key")
            result[key] = value
        return result
    doc = json.loads(data, object_pairs_hook=unique)
    if not isinstance(doc, dict) or set(doc) != {"version", "x86_64-linux", "aarch64-linux"}:
        raise ValueError("Invalid metadata keys")
    version = doc["version"]
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Invalid release version")
    for system, arch in (("x86_64-linux", "amd64"), ("aarch64-linux", "arm64")):
        asset = doc[system]
        if not isinstance(asset, dict) or set(asset) != {"url", "hash"}:
            raise ValueError("Invalid asset keys")
        expected = f"https://github.com/stablyai/orca/releases/download/v{version}/orca-ide_{version}_{arch}.deb"
        if asset["url"] != expected:
            raise ValueError("Invalid release asset URL")
        if not isinstance(asset["hash"], str) or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", asset["hash"]):
            raise ValueError("Invalid SHA-512 SRI")
    return tuple(map(int, version.split(".")))


def validate(old, new):
    before, after = metadata(old), metadata(new)
    if after < before:
        raise ValueError("Automatic downgrade refused")
    if after == before and old != new:
        raise ValueError("Same-version metadata replacement refused")
    return old != new


def main():
    source = pathlib.Path("sources.json")
    old = source.read_bytes()
    try:
        subprocess.run(["bash", "update.sh"], check=True)
        candidate = source.read_bytes()
        changed = validate(old, candidate)
        if changed:
            subprocess.run(["python3", "test-update.py"], check=True)
            subprocess.run(["bash", "scripts/check.sh"], check=True)
        if source.read_bytes() != candidate:
            raise ValueError("Metadata changed during verification")
        output = "changed=true\n" if changed else "changed=false\n"
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
                stream.write(output)
        else:
            print(output, end="")
    except BaseException:
        source.write_bytes(old)
        raise


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--verify":
        if not validate(pathlib.Path(sys.argv[2]).read_bytes(), pathlib.Path(sys.argv[3]).read_bytes()):
            raise ValueError("Publication requires a new release")
    elif len(sys.argv) == 1:
        main()
    else:
        raise SystemExit("Usage: ci-update.py [--verify OLD NEW]")
