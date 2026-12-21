# Offline bike computer map feasibility prototype

Independent Python desktop experiment; no firmware changes. Python 3.10+, Tkinter (Debian/Ubuntu: python3-tk), Pillow, pyosmium.

Run from experiments/offline_map. Download hessen-latest.osm.pbf from https://download.geofabrik.de/europe/germany/hessen.html into this directory. Installation and download are one-time online steps; preparation and playback use only local files.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python sim.py prepare --osm hessen-latest.osm.pbf --routes ../../routes/samples/arheilgen_to_ludwigsturm.gpx --zoom 15 16 17
python sim.py simulate --route ../../routes/samples/arheilgen_to_ludwigsturm.gpx --zoom 16
```

On Windows activate with .venv\\Scripts\\activate. Prepare multiple routes by passing all GPX paths after --routes. Choose an extract covering all routes. Large extracts can consume substantial desktop RAM. Tiles are 256x256, 131072 bytes each, little-endian RGB565, stored as z/x/y.rgb565. Missing tiles are explicitly marked. Rebuild into a clean tile directory when changing extracts.

The 320x480 display uses navigation at x=5,y=174, height=208, default map width=155; toggle to 310 for comparison. Controls select zoom, playback and point index. Playback is one GPX point per 300 ms, not real-time speed. Dashboard values and buttons are placeholders. No heading rotation, recalculation, turn instructions or live GNSS. North-up Web Mercator is shared by map and track. Simplified renderer: ways, selected land areas, roads, water and buildings; no relation-based multipolygons or street labels.

Attribution: © OpenStreetMap contributors, https://www.openstreetmap.org/copyright . OSM data is ODbL; review obligations before distributing generated assets. No public tile server is used.

## Validation

Check route alignment, map readability, missing tiles and playback with network disabled. Measure tile directory size. This is not an ESP32 SPI or SD benchmark. Real PBF processing and GUI execution remain untested.

## Hardware benchmark

See [BENCHMARK.md](BENCHMARK.md) for the standalone ESP32-S3 map replay, RAM and timing measurements, and instructions to compare idle, full-map and cached-marker updates without changing the production firmware.
