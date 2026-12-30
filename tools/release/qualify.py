"""Release qualification on a clean copy (WP-3.61). Prints one line per gate and ends with 1 when any fails.

    uv run python tools/release/qualify.py

It copies the tracked files into an empty folder, installs there, and works only there:
install, run without a network, backup and restore, project migration and rollback, licences.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Permissive, or weak copyleft that covers only its own files. A GPL or unknown licence stops the release (PLAN.md section 2).
ALLOWED = ("mit", "bsd", "apache", "isc", "psf", "python software", "mpl", "mozilla", "zlib", "cc0", "0bsd", "unlicense", "hpnd")
LICENCES = """
import json
from importlib.metadata import distributions
found = {}
for d in distributions():
    m = d.metadata
    found[m["Name"]] = m.get("License-Expression") or "; ".join(c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License")) or (m.get("License") or "").split("\\n")[0]
print(json.dumps(found))
"""
WITHOUT_NETWORK = """
import socket, sys
def refuse(*a, **k): raise OSError("the network is switched off for this test")
socket.socket.connect = socket.create_connection = socket.getaddrinfo = refuse
from qe_cli.main import main
sys.exit(main(sys.argv[1:]))
"""


class Gate:
    def __init__(self):
        self.failed = False

    def __call__(self, name, passed, detail=""):
        self.failed |= not passed
        print(f"{'PASS' if passed else 'FAIL'}  {name}{': ' if detail else ''}{detail}")


def run(command, folder, **more):
    environment = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH", "QE_REFERENCES")}
    return subprocess.run(command, cwd=folder, env=environment, capture_output=True, text=True, **more)


def digest(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def results(path):
    return {k: v for k, v in json.loads(path.read_text()).items() if k != "provenance"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", type=Path, help="work in this empty folder and leave it for inspection")
    keep, gate = parser.parse_args().keep, Gate()
    place = keep or Path(tempfile.mkdtemp(prefix="quantic-release-"))
    place.mkdir(parents=True, exist_ok=True)
    clean, projects = place / "clean", place / "projects"
    try:
        for name in subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0"):
            if name and (ROOT / name).is_file():
                (clean / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, clean / name)
        done = run(["uv", "sync", "--all-packages", "--locked"], clean)
        gate("install from the lock file into an empty folder", done.returncode == 0, done.stderr.strip().splitlines()[-1][:200] if done.returncode else "")
        python = next((p for p in (clean / ".venv/bin/python", clean / ".venv/Scripts/python.exe") if p.exists()), None)
        if done.returncode or python is None:
            return 1

        def study(kind, folder, command, out):
            return run([python, "-c", WITHOUT_NETWORK, "power", kind, str(folder / "network.json"), "--study-command", str(folder / f"{command}.json"), "--out", str(out)], clean)

        shutil.copytree(clean / "examples/power_v1", projects / "plant", ignore=shutil.ignore_patterns("out", "results"))
        for kind, command in (("loadflow", "loadflow"), ("contingency", "contingency"), ("shortcircuit", "iec60909"), ("plant", "arc-flash"), ("plant", "capacitors")):
            done = study(kind, projects / "plant", command, place / "first" / command)
            gate(f"{command} without a network", done.returncode == 0 and (place / "first" / command / "report.md").exists(), done.stderr.strip()[-200:] if done.returncode else "")

        shutil.make_archive(str(place / "backup"), "zip", projects / "plant")
        before = digest(projects / "plant")
        shutil.rmtree(projects / "plant")
        shutil.unpack_archive(place / "backup.zip", projects / "plant")
        same = digest(projects / "plant") == before
        study("loadflow", projects / "plant", "loadflow", place / "again")
        gate("backup and restore of a project folder", same and results(place / "again/results.json") == results(place / "first/loadflow/results.json"), "same files and same results")

        old = projects / "old"
        shutil.copytree(clean / "examples/fourteen_bus", old)
        before = digest(old)
        done = run([python, "-m", "qe_cli.main", "power", "import", str(old / "network.json"), "--frequency", "60", "--out", str(place / "migrated")], clean)
        moved = json.loads((place / "migrated/network.json").read_text()) if done.returncode == 0 else {}
        shutil.copy2(clean / "examples/power_v1/loadflow.json", place / "migrated/loadflow.json")
        solved = study("loadflow", place / "migrated", "loadflow", place / "migrated/out")
        gate("migration of a version 0.2 project", moved.get("schema_version", "").startswith("1.") and solved.returncode == 0, "the new network solves")
        gate("rollback", digest(old) == before, "the old project is untouched, so going back means opening it with the old release")

        found = json.loads(run([python, "-c", LICENCES], clean).stdout)
        bad = {name: text for name, text in found.items() if not name.startswith("qe-") and ("gpl" in text.lower().replace("lgpl", "") or not any(word in text.lower() for word in ALLOWED))}
        gate("licences of the Python packages", not bad, f"{len(found)} packages" if not bad else json.dumps(bad))
        for name in ("libraries/power/NOTICE.md",):
            gate("notices of shipped data", (clean / name).is_file(), name)
        has = any((clean / name).is_file() for name in ("LICENSE", "LICENSE.md", "LICENCE"))
        print(f"{'PASS' if has else 'OPEN'}  licence of Quantic Studio itself{'' if has else ': not chosen yet, the decision is with the owner'}")
        return int(gate.failed)
    finally:
        if keep is None:
            shutil.rmtree(place, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
