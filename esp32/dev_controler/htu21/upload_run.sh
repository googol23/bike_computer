#!/bin/bash

device=/dev/ttyUSB0
state_file=.mpremote_hashes

touch "$state_file"

hash_file () {
  sha256sum "$1" | awk '{print $1}'
}

upload () {
  file="$1"
  new_hash=$(hash_file "$file")
  old_hash=$(grep "^$file " "$state_file" | awk '{print $2}')

  if [ "$new_hash" != "$old_hash" ]; then
    echo "Uploading $file"
    mpremote connect "$device" fs cp "$file" :

    grep -v "^$file " "$state_file" > "$state_file.tmp"
    echo "$file $new_hash" >> "$state_file.tmp"
    mv "$state_file.tmp" "$state_file"
  fi
}

upload_dir () {
  dir="$1"

  new_hash=$(
    find "$dir" \
      -type d -name "__pycache__" -prune -o \
      -type f -print \
    | xargs sha256sum \
    | sha256sum \
    | awk '{print $1}'
  )

  old_hash=$(grep "^$dir " "$state_file" | awk '{print $2}')

  if [ "$new_hash" != "$old_hash" ]; then
    echo "Uploading directory $dir"
    mpremote connect "$device" fs cp -r "$dir" :

    grep -v "^$dir " "$state_file" > "$state_file.tmp"
    echo "$dir $new_hash" >> "$state_file.tmp"
    mv "$state_file.tmp" "$state_file"
  fi
}


upload htu21.py
upload main.py

mpremote connect "$device" reset
sleep 1
picocom -b 115200 "$device"