"""Build deployment caches on the host without writing into the tracked cache tree."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "firmware/esp32/src"))

from gpx.route_cache import RouteEntry, prepare_route_steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routes", type=Path, default=ROOT / "routes/samples")
    parser.add_argument("--output", type=Path, default=ROOT / "build/route-cache")
    options = parser.parse_args()
    if not options.routes.is_dir():
        parser.error(f"not a routes directory: {options.routes}")
    options.output.mkdir(parents=True, exist_ok=True)
    for path in sorted(options.routes.glob("*.gpx")):
        if path.name.casefold() == "ride.gpx":
            continue
        route = RouteEntry(
            path.stem,
            path.as_posix(),
            (options.output / (path.stem + ".bin")).as_posix(),
        )
        for _ in prepare_route_steps(route):
            pass
        if not route.metadata:
            parser.error(f"cache metadata unavailable for {path.name}")
        print(f"Prepared {path.name} ({route.metadata['point_count']} points)")


if __name__ == "__main__":
    main()
