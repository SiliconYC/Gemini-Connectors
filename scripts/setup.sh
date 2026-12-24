#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -eq 0 ]; then set -- init; fi
for py in python3 python3.14 python3.13 python3.12 python3.11 python; do
  if command -v "$py" >/dev/null && "$py" -I -c 'import sys;sys.exit(sys.version_info < (3,11))'; then
    exec "$py" -I -B -X utf8 "$root/bootstrap.py" "$@"
  fi
done
echo 'Please install Python 3.11+ with venv: https://www.python.org/downloads/' >&2
exit 1
