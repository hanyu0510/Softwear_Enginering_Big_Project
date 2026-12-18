#!/usr/bin/env bash
# Ubuntu 22.04+ host deployment. Does not run app code with root privileges.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
exec /usr/bin/python3 -I deploy/setup_wardrobe.py "$@"
