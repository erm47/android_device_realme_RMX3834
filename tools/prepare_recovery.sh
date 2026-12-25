#!/usr/bin/env bash
# Wrapper for BOARD_RECOVERY_IMAGE_PREPARE.
#
# AOSP invokes:
#   BOARD_RECOVERY_IMAGE_PREPARE = $(DEVICE_PATH)/tools/prepare_recovery.sh $(TARGET_RECOVERY_ROOT_OUT)
# (recursive =, because TARGET_RECOVERY_ROOT_OUT is defined later in envsetup.mk)
# and runs it with no make arguments.  Additional arguments (e.g. --quiet) are
# forwarded to prepare_recovery.py after --root.
set -euo pipefail

if [ "$#" -lt 1 ] || [ -z "${1:-}" ]; then
    echo "usage: $0 TARGET_RECOVERY_ROOT_OUT [extra prepare_recovery.py args...]" >&2
    exit 2
fi

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$1"
shift
exec python3 "$SCRIPT_DIR/prepare_recovery.py" --root "$ROOT" "$@"
