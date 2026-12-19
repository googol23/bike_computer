#!/bin/bash

set -eo pipefail

device=${DEVICE:-/dev/ttyACM0}
state_file=.mpremote_hashes
force=${FORCE_UPLOAD:-0}
monitor=${MONITOR:-1}

touch "$state_file"

hash_file () {
  sha256sum "$1" | awk '{print $1}'
}

record_hash () {
  awk -F '\t' -v key="$1" '$1 != key' "$state_file" > "$state_file.tmp"
  printf '%s\t%s\n' "$1" "$2" >> "$state_file.tmp"
  mv "$state_file.tmp" "$state_file"
}

previous_hash () {
  awk -F '\t' -v key="$1" '$1 == key {print $2}' "$state_file"
}

upload () {
  local file="$1" destination="${2:-:}" key new_hash old_hash
  key="$device:$file:$destination"
  new_hash=$(hash_file "$file")
  old_hash=$(previous_hash "$key")

  if [ "$force" = 1 ] || [ "$new_hash" != "$old_hash" ]; then
    echo "Uploading $file"
    mpremote connect "$device" fs cp "$file" "$destination"
    record_hash "$key" "$new_hash"
  fi
}


upload_dir () {
  local dir="$1" key new_hash old_hash
  key="$device:$dir"
  new_hash=$(
    find "$dir" -type d -name "__pycache__" -prune -o -type f -print0 \
    | sort -z | xargs -0 sha256sum | sha256sum | awk '{print $1}'
  )
  old_hash=$(previous_hash "$key")

  if [ "$force" = 1 ] || [ "$new_hash" != "$old_hash" ]; then
    echo "Uploading directory $dir"
    mpremote connect "$device" fs cp -r "$dir" :

    record_hash "$key" "$new_hash"
  fi
}

# External libs
upload mem.py


# Controlers and drivers
upload st7796_psram.py
upload bq25185.py
upload xpt2046.py
upload dev_controler/htu21/htu21.py

# Configuration
upload config.py
upload settings.py
upload theme.py

# Fonts
upload arial16.py
upload arial24.py
upload arial30.py
upload speed_font.py


# Copy route sources individually so deployment cannot overwrite a recorded ride.
mpremote connect "$device" exec "import os; os.mkdir('routes') if 'routes' not in os.listdir() else None"
for source in routes/*.gpx; do
  [ -f "$source" ] || continue
  [ "${source##*/}" != ride.gpx ] || continue
  upload "$source" ":$source"
done

if [ "${PREPARE_ROUTES:-1}" = 1 ]; then
  if python3 -B prepare_routes.py; then
    mpremote connect "$device" exec "import os; os.mkdir('cache') if 'cache' not in os.listdir() else None; os.mkdir('cache/routes') if 'routes' not in os.listdir('cache') else None"
    for source in routes/*.gpx; do
      [ -f "$source" ] || continue
      [ "${source##*/}" != ride.gpx ] || continue
      name=${source##*/}
      for suffix in bin nav sha256; do
        filename="${name%.gpx}.$suffix"
        upload ".route-cache-upload/$filename" ":cache/routes/$filename"
      done
    done
  else
    echo 'Host cache preparation failed; the device can prepare routes on demand.' >&2
  fi
fi
upload_dir nav_icons
upload arrow_sprites.py

# Main app
upload main.py
upload app.py

# Custom libs
# Navigation
upload_dir gpx
upload gnss.py
# Interface
upload hud.py
upload touch_handler.py
upload events.py

upload_dir widgets


upload led_status_manager.py
upload ble_gps_server.py
upload alarms.py
upload route.py
upload timer.py


mpremote connect "$device" reset
sleep 1
if [ "$monitor" != 0 ]; then
  picocom -b 115200 "$device"
fi
