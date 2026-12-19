"""Plan or upload the bike computer application without reflashing MicroPython."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("manifest.json")
STATE = ROOT / "build/deploy/upload-state.json"
CACHE_SUFFIXES = ("bin", "nav", "sha256")
PROTECTED = {"/routes/ride.gpx", "/routes/ride.gpx.part"}


def deployment_plan(root, spec, include_cache=True):
    """Return (source, device path, generated) entries, with main.py last."""
    entries = {}

    def add(source, destination, generated=False):
        if not source.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Source is outside the checkout: {source}")
        path = PurePosixPath(destination)
        if (not destination.startswith("/") or str(path) != destination or
                ".." in path.parts or destination.endswith("/") or
                "\\" in destination or destination.startswith("//")):
            raise ValueError(f"Invalid device path: {destination}")
        key = destination.casefold()
        if any(key == name or key.startswith(name + "/") or name.startswith(key + "/")
               for name in PROTECTED):
            raise ValueError(f"Protected recording path: {destination}")
        if any(key == other or key.startswith(other + "/") or other.startswith(key + "/")
               for other in entries):
            raise ValueError(f"Conflicting device destination: {destination}")
        if not generated and not source.is_file():
            raise ValueError(f"Missing upload source: {source}")
        entries[key] = (source, destination, generated)

    for source, destination in spec["files"]:
        add(root / source, destination)
    for pattern, directory in spec["groups"]:
        sources = sorted(root.glob(pattern))
        if not sources:
            raise ValueError(f"No upload sources match: {pattern}")
        for source in sources:
            add(source, f"{directory}/{source.name}")

    routes = root / spec["routes"]
    if not routes.is_dir():
        raise ValueError(f"Missing route directory: {routes}")
    for source in sorted(routes.glob("*.gpx")):
        if source.name.casefold() == "ride.gpx":
            continue
        add(source, f"/routes/{source.name}")
        if include_cache:
            for suffix in CACHE_SUFFIXES:
                filename = f"{source.stem}.{suffix}"
                add(root / spec["cache"] / filename, f"/cache/routes/{filename}", True)
    return sorted(entries.values(), key=lambda entry: entry[1] == "/main.py")


def run(args):
    spec = json.loads(MANIFEST.read_text())
    plan = deployment_plan(ROOT, spec, not args.no_cache)
    if args.dry_run:
        for source, destination, generated in plan:
            label = " (prepared on host)" if generated else ""
            print(f"{source.relative_to(ROOT)} -> {destination}{label}")
        print(f"{len(plan)} files planned; no device access")
        return

    if not args.no_cache:
        subprocess.run([
            sys.executable, "-B", str(ROOT / "tools/routes/prepare_routes.py"),
            "--routes", str(ROOT / spec["routes"]), "--output", str(ROOT / spec["cache"]),
        ], check=True)

    # Verify and hash all inputs, including generated artifacts, before opening serial.
    checked = [(source, destination, hashlib.sha256(source.read_bytes()).hexdigest())
               for source, destination, _ in plan]
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    device_state = state.setdefault(args.device, {})
    pending = [(source, dest, digest) for source, dest, digest in checked
               if args.force or device_state.get(dest) != digest]
    base = ["mpremote", "connect", args.device]
    directories = {parent for _, dest, _ in pending
                   for parent in PurePosixPath(dest).parents if str(parent) != "/"}
    if directories:
        commands = ["import os"]
        for path in sorted(directories, key=lambda path: (len(path.parts), str(path))):
            commands.append(f"if {path.name!r} not in os.listdir({str(path.parent)!r}): os.mkdir({str(path)!r})")
        subprocess.run(base + ["exec", "\n".join(commands)], check=True)
    for source, dest, digest in pending:
        subprocess.run(base + ["fs", "cp", str(source), f":{dest}"], check=True)
        device_state[dest] = digest
        STATE.parent.mkdir(parents=True, exist_ok=True)
        temporary = STATE.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=2) + "\n")
        temporary.replace(STATE)
    print(f"Uploaded {len(pending)} of {len(checked)} files", flush=True)
    subprocess.run(base + ["reset"], check=True)
    if not args.no_monitor:
        time.sleep(1)
        subprocess.run(["picocom", "-b", "115200", args.device], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="list destinations without device access or writes")
    parser.add_argument("--device", default=os.environ.get("DEVICE", "/dev/ttyACM0"))
    parser.add_argument("--force", action="store_true", default=os.environ.get("FORCE_UPLOAD") == "1")
    parser.add_argument("--no-cache", action="store_true", default=os.environ.get("PREPARE_ROUTES") == "0")
    parser.add_argument("--no-monitor", action="store_true", default=os.environ.get("MONITOR") == "0")
    args = parser.parse_args()
    try:
        run(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Deployment stopped: {exc}\n")


if __name__ == "__main__":
    main()
