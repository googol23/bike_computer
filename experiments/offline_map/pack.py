#!/usr/bin/env python3
"""Build a route-specific RGB565 frame pack from the existing offline tiles."""
import argparse
import math
import struct
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from sim import decode, project, route, rgb565, tilepath

HEADER = "<4sHHHHIIII"
SAMPLE = "<IHH"
TILE = 256
BLOCK = 512
RADIUS = 5


def distance(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 2*6371000*math.asin(min(1, math.sqrt(h)))


def replay(points, step, limit=0):
    """Sample a single continuous GPX track at fixed ground-distance intervals."""
    total = 0.0
    target = step
    yield 0.0, points[0]
    for a, b in zip(points, points[1:]):
        length = distance(a, b)
        if length == 0:
            continue
        while target <= total + length and (not limit or target <= limit):
            k = (target-total)/length
            yield target, (a[0]+k*(b[0]-a[0]), a[1]+k*(b[1]-a[1]))
            target += step
        total += length
        if limit and target > limit:
            break


def build(args):
    segments = route(args.route)
    if len(segments) != 1:
        raise ValueError("Benchmark expects a GPX with one continuous track segment")
    if len(segments[0]) < 2:
        raise ValueError("Track requires at least two points")
    if args.speed <= 0 or args.period <= 0 or args.anchor <= 0 or args.distance < 0:
        raise ValueError("Invalid replay parameters")
    if not 0 <= args.zoom <= 22:
        raise ValueError("Invalid zoom")
    points = segments[0]
    w, h = args.width, 208
    root = Path(args.tiles)
    projected = [project(*p, args.zoom) for p in points]

    @lru_cache(maxsize=12)
    def load_tile(x, y):
        p = tilepath(root, args.zoom, x, y)
        if not p.is_file():
            raise FileNotFoundError("Required offline tile missing: " + str(p))
        return decode(p.read_bytes())

    def draw_frame(left, top, lat):
        image = Image.new("RGB", (w, h))
        for x in range(left//TILE, (left+w-1)//TILE+1):
            for y in range(top//TILE, (top+h-1)//TILE+1):
                image.paste(load_tile(x, y), (x*TILE-left, y*TILE-top))
        d = ImageDraw.Draw(image)
        # GPX geometry and tiles are in the same global Mercator pixels.
        xy = [(x-left, y-top) for x, y in projected]
        d.line(xy, fill="white", width=5)
        d.line(xy, fill="#1475df", width=3)
        mpp = math.cos(math.radians(lat))*2*math.pi*6378137/(TILE*2**args.zoom)
        line = min(w-16, max(1, round(50/mpp)))
        d.rectangle((3, h-33, line+10, h-4), fill="#ffffff")
        d.line((6,h-10,6+line,h-10), fill="black", width=2)
        d.text((6,h-30), str(round(line*mpp))+" m", fill="black")
        return rgb565(image)

    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix+".tmp")
    frame_bytes = w*h*2
    stride = ((frame_bytes+BLOCK-1)//BLOCK)*BLOCK
    padding = bytes(stride-frame_bytes)
    samples = bytearray()
    frames = 0
    left = top = None
    anchor_distance = 0.0
    step = args.speed/3.6*args.period/1000
    covered = 0.0
    try:
        with tmp.open("wb") as file:
            file.write(bytes(BLOCK))
            for covered, point in replay(points, step, args.distance):
                px, py = project(*point, args.zoom)
                x = round(px-left) if left is not None else -1
                y = round(py-top) if top is not None else -1
                if (left is None or covered-anchor_distance+step > args.anchor
                        or not (RADIUS <= x < w-RADIUS and RADIUS <= y < h-RADIUS-34)):
                    left, top = round(px-w/2), round(py-h/2)
                    anchor_distance = covered
                    file.write(draw_frame(left, top, point[0]))
                    file.write(padding)
                    frames += 1
                    x, y = round(px-left), round(py-top)
                samples.extend(struct.pack(SAMPLE, frames-1, x, y))
            count = len(samples)//struct.calcsize(SAMPLE)
            if count < 2:
                raise ValueError("Track or benchmark distance too short")
            file.write(samples)
            file.seek(0)
            file.write(struct.pack(HEADER, b"OMAP", 1, w, h, args.zoom,
                                   args.period, frames, count, args.anchor))
        tmp.replace(dest)
    finally:
        if tmp.exists():
            tmp.unlink()
    print("Pack:", dest, "frames:", frames, "samples:", count,
          "distance_m:", round(covered), "bytes:", dest.stat().st_size)
    print("Duration per mode: %.1f s; aligned frame buffer: %d bytes" %
          (count*args.period/1000, stride))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", required=True)
    parser.add_argument("--tiles", default="tiles")
    parser.add_argument("--output", default="offline_map.omap")
    parser.add_argument("--zoom", type=int, default=16)
    parser.add_argument("--width", type=int, choices=(155,310), default=155)
    parser.add_argument("--speed", type=float, default=25.0, help="km/h")
    parser.add_argument("--period", type=int, default=1000, help="replay period in ms")
    parser.add_argument("--anchor", type=int, default=70, help="maximum distance between anchors in metres")
    parser.add_argument("--distance", type=float, default=500,
                        help="benchmark route distance in metres; 0 = full track")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
