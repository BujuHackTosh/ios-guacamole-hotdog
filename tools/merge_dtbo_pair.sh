#!/bin/sh
# Validate and merge one base DTB + one DTBO overlay. Host-side only.
set -eu

if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
    echo "Usage: $0 BASE.dtb OVERLAY.dtbo [OUTPUT.dtb]" >&2
    exit 2
fi

BASE=$1
OVERLAY=$2
OUTPUT=${3:-hotdog-merged.dtb}
DTS=${OUTPUT%.dtb}.dts

command -v python3 >/dev/null 2>&1 || { echo "python3 is required" >&2; exit 1; }
command -v fdtoverlay >/dev/null 2>&1 || { echo "fdtoverlay is required (install device-tree-compiler)" >&2; exit 1; }
command -v dtc >/dev/null 2>&1 || { echo "dtc is required (install device-tree-compiler)" >&2; exit 1; }

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
python3 "$SCRIPT_DIR/validate_dtbo_pair.py" "$BASE" "$OVERLAY"
fdtoverlay -i "$BASE" -o "$OUTPUT" "$OVERLAY"
dtc -I dtb -O dts -o "$DTS" "$OUTPUT"
echo "Merged DTB: $OUTPUT"
echo "Readable DTS: $DTS"
