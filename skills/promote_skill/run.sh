#!/bin/sh
# promote_skill/run.sh — validate a snapshot of a draft skill, then install it atomically.
set -eu

CANDIDATE="${SKILL_CANDIDATE_PATH:-}"
TARGET_NAME="${SKILL_TARGET_NAME:-}"
BASE_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
VALIDATOR="${BASE_DIR}/validate_skill/run.py"

fail() {
    python3 - "$1" "${2:-}" "${3:-}" <<'PY'
import json, sys
payload = {"status": "error", "message": sys.argv[1]}
if sys.argv[2]:
    payload["target_path"] = sys.argv[2]
if sys.argv[3]:
    payload["target_name"] = sys.argv[3]
print(json.dumps(payload))
PY
    exit 1
}

digest_tree() {
    python3 - "$1" <<'PY'
import hashlib, os, stat, sys
root = sys.argv[1]
digest = hashlib.sha256()
for base, dirs, files in os.walk(root, followlinks=False):
    dirs.sort()
    files.sort()
    rel_base = os.path.relpath(base, root)
    digest.update(b"D:" + rel_base.encode("utf-8", "surrogateescape") + b"\0")
    for name in dirs:
        path = os.path.join(base, name)
        if os.path.islink(path):
            raise SystemExit("symlink in tree: " + os.path.relpath(path, root))
    for name in files:
        path = os.path.join(base, name)
        rel = os.path.relpath(path, root)
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            raise SystemExit("non-regular file in tree: " + rel)
        digest.update(b"F:" + rel.encode("utf-8", "surrogateescape") + b":" + oct(stat.S_IMODE(st.st_mode)).encode() + b"\0")
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(65536), b""):
                digest.update(chunk)
print(digest.hexdigest())
PY
}

if [ -z "$CANDIDATE" ] || [ -z "$TARGET_NAME" ]; then
    fail "candidate_path and target_name are required"
fi

case "$TARGET_NAME" in
    ""|-*|.*|*[!A-Za-z0-9_-]*)
        fail "target_name must be alphanumeric/underscore/hyphen"
        ;;
esac

if [ ! -e "$CANDIDATE" ] || [ -L "$CANDIDATE" ] || [ ! -d "$CANDIDATE" ]; then
    fail "candidate skill directory or SKILL.md missing"
fi
if [ ! -f "$CANDIDATE/SKILL.md" ] || [ -L "$CANDIDATE/SKILL.md" ]; then
    fail "candidate skill directory or SKILL.md missing"
fi
CANDIDATE_REAL="$(CDPATH= cd -- "$CANDIDATE" && pwd -P)"

if [ -n "$(find "$CANDIDATE_REAL" -type l -print 2>/dev/null | head -n 1)" ]; then
    fail "candidate contains symlinks"
fi
if [ -n "$(find "$CANDIDATE_REAL" ! -type f ! -type d -print 2>/dev/null | head -n 1)" ]; then
    fail "candidate contains special files"
fi

TARGET="${BASE_DIR}/${TARGET_NAME}"
if [ -e "$TARGET" ] || [ -L "$TARGET" ]; then
    fail "target already exists" "$TARGET" "$TARGET_NAME"
fi

STAGE="$(mktemp -d "${BASE_DIR}/.${TARGET_NAME}.stage.XXXXXX")" || fail "could not create staging directory"
cleanup() {
    if [ -n "${STAGE:-}" ] && [ -d "$STAGE" ]; then
        rm -rf -- "$STAGE"
    fi
}
trap cleanup 0 HUP INT TERM

cp -R "$CANDIDATE_REAL"/. "$STAGE"/ || fail "could not copy candidate snapshot" "$TARGET" "$TARGET_NAME"
if [ -n "$(find "$STAGE" -type l -print 2>/dev/null | head -n 1)" ]; then
    fail "candidate snapshot contains symlinks" "$TARGET" "$TARGET_NAME"
fi

BEFORE="$(digest_tree "$STAGE")" || fail "could not hash candidate snapshot" "$TARGET" "$TARGET_NAME"

INPUT="$(python3 -c 'import json,sys; print(json.dumps({"candidate_path": sys.argv[1]}))' "$STAGE")"
set +e
VERDICT="$(printf '%s\n' "$INPUT" | python3 "$VALIDATOR" 2>&1)"
VALIDATE_STATUS=$?
set -e
if [ "$VALIDATE_STATUS" -ne 0 ]; then
    MSG="$(printf '%s' "$VERDICT" | python3 -c 'import json,sys
raw = sys.stdin.read()
try:
    data = json.loads(raw)
    failed = data.get("failed_checks") or data.get("message") or "validation failed"
    if isinstance(failed, list):
        failed = ", ".join(str(item) for item in failed)
    print("validation failed: " + str(failed))
except Exception:
    print("validation failed: " + raw[:500])')"
    fail "$MSG" "$TARGET" "$TARGET_NAME"
fi

AFTER="$(digest_tree "$STAGE")" || fail "could not hash candidate snapshot" "$TARGET" "$TARGET_NAME"
if [ "$BEFORE" != "$AFTER" ]; then
    fail "candidate changed during validation" "$TARGET" "$TARGET_NAME"
fi

find "$STAGE" -type f -name '*.sh' -exec chmod 755 {} + || fail "could not set shell script modes" "$TARGET" "$TARGET_NAME"
find "$STAGE" -type f -name '*.py' -exec chmod 755 {} + || fail "could not set python script modes" "$TARGET" "$TARGET_NAME"

if [ -e "$TARGET" ] || [ -L "$TARGET" ]; then
    fail "target already exists" "$TARGET" "$TARGET_NAME"
fi
mv "$STAGE" "$TARGET" || fail "could not install candidate snapshot" "$TARGET" "$TARGET_NAME"
if [ ! -f "$TARGET/SKILL.md" ] || [ -L "$TARGET" ]; then
    fail "installed target is incomplete" "$TARGET" "$TARGET_NAME"
fi
STAGE=""

python3 - "$TARGET" "$TARGET_NAME" <<'PY'
import json, sys
print(json.dumps({"status": "success", "target_path": sys.argv[1], "target_name": sys.argv[2]}))
PY
