#!/bin/sh

emit_json() {
    python3 - "$@" <<'PY'
import json
import sys

payload = {"status": sys.argv[1]}
args = sys.argv[2:]
for index in range(0, len(args) - 1, 2):
    payload[args[index]] = args[index + 1]
print(json.dumps(payload))
PY
}

log() {
    printf '%s\n' "$*" >&2
}

TIMESTAMP="${SKILL_TIMESTAMP:-}"

# 1. Manual Sync (Priority)
if [ -n "$TIMESTAMP" ]; then
    case "$TIMESTAMP" in
        *[!0-9]*)
            emit_json error method manual message "timestamp must be numeric epoch seconds" timestamp "$TIMESTAMP"
            exit 1
            ;;
    esac
    log "Setting time to manual timestamp: $TIMESTAMP"
    if ! date -s "@$TIMESTAMP" >/dev/null 2>&1; then
        emit_json error method manual message "date -s failed" timestamp "$TIMESTAMP"
        exit 1
    fi
    ACTUAL=$(date +%s 2>/dev/null || true)
    case "$ACTUAL" in
        ''|*[!0-9]*)
            emit_json error method manual message "could not verify clock after date -s" timestamp "$TIMESTAMP"
            exit 1
            ;;
    esac
    DIFF=$((ACTUAL - TIMESTAMP))
    if [ "$DIFF" -lt 0 ]; then
        DIFF=$(( -DIFF ))
    fi
    if [ "$DIFF" -gt 60 ]; then
        emit_json error method manual message "clock did not reach requested timestamp" timestamp "$TIMESTAMP" actual_epoch "$ACTUAL"
        exit 1
    fi
    emit_json success method manual time "$(date)" epoch "$ACTUAL"
    exit 0
fi

# 2. Network Sync (NTP)
log "Attempting network time sync..."
SYNC_METHOD=""
if command -v ntpdate >/dev/null 2>&1; then
    if ntpdate -u pool.ntp.org >/dev/null 2>&1; then
        SYNC_METHOD="ntpdate"
    fi
fi
if [ -z "$SYNC_METHOD" ] && command -v chronyc >/dev/null 2>&1; then
    if chronyc makestep >/dev/null 2>&1; then
        SYNC_METHOD="chronyc"
    fi
fi

if [ -n "$SYNC_METHOD" ]; then
    emit_json success method network tool "$SYNC_METHOD" time "$(date)"
    exit 0
fi

emit_json failed method network message "No network time source succeeded (ntpdate/chronyc unavailable or failed)" time "$(date 2>/dev/null || true)"
exit 1
