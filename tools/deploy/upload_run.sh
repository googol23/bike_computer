#!/usr/bin/env bash
set -euo pipefail
case $0 in
  */*) script_dir=${0%/*} ;;
  *) script_dir=. ;;
esac
exec python3 -B "$script_dir/deploy.py" "$@"
