#!/usr/bin/env python3
import json
import os
import re
import shlex
import stat
import sys


ALLOWED_EXEC_TYPES = {"shell", "python", "api", "native"}
ALLOWED_EXTENSIONS = {".md", ".sh", ".py", ".yaml", ".yml", ".json", ".jsonl", ".txt"}


def _joined(*parts):
    return "".join(parts)


# Built from pieces so this validator's own source stays valid under its policy.
BLOCKED_SNIPPETS = [
    _joined("r", "m", " ", "-", "r", "f", " ", "/"),
    _joined("m", "k", "f", "s", "."),
    _joined("d", "d", " ", "i", "f", "="),
    _joined("d", "d", " ", "o", "f", "="),
    _joined("r", "e", "b", "o", "o", "t"),
    _joined("p", "o", "w", "e", "r", "o", "f", "f"),
    _joined("s", "h", "u", "t", "d", "o", "w", "n"),
    _joined("l", "d", "_", "p", "r", "e", "l", "o", "a", "d"),
]
_DANGEROUS_TEXT = [
    (
        "system power control",
        _joined(r"\b(?:", "re", "bo", "ot|", "po", "we", "ro", "ff|", "sh", "ut", "do", "wn|", "ha", "lt|", "in", r"it\s+0)\b"),
    ),
    (
        "block device overwrite",
        _joined(
            r"(?:>>?|\bof\s*=)\s*[\"']?/dev/(?:",
            "s", "d[a-z]|", "h", "d[a-z]|", "v", "d[a-z]|", "xv", "d[a-z]|",
            "nv", r"me\d|", "mm", r"cblk\d|", "lo", r"op\d|", "md", r"\d+|",
            "ma", "pper/|", "di", "sk/|", "me", r"m\b|", "km", r"em\b|", "po", r"rt\b)",
        ),
    ),
    ("fork bomb", _joined(r":\(", r"\)\s*\{")),
    (
        "download piped to shell",
        _joined(r"\b(?:", "cu", "rl|", "wg", r"et)\b[^\n|]*\|\s*(?:", "sh", "|bash|dash)\b"),
    ),
    (
        "base64 decoded piped to shell",
        _joined(r"\bb", "as", "e6", r"4\s+(?:-d|--decode)\b[^\n|]*\|\s*(?:", "sh", "|bash|dash)\b"),
    ),
    ("shell execution enabled", _joined(r"\b", "sh", r"ell\s*=\s*true\b")),
]
DANGEROUS_COMMANDS = [(label, re.compile(pattern, re.IGNORECASE)) for label, pattern in _DANGEROUS_TEXT]

RM_COMMAND = _joined("r", "m")
FIND_COMMAND = _joined("f", "i", "n", "d")
BLOCK_WRITERS = {_joined("c", "p"), _joined("m", "v"), _joined("t", "ee"), _joined("sh", "red")}
WRAPPERS = {
    _joined("s", "u", "do"), _joined("d", "o", "as"), _joined("e", "n", "v"),
    _joined("c", "o", "m", "m", "a", "n", "d"), _joined("e", "x", "e", "c"),
    _joined("n", "o", "h", "u", "p"), _joined("t", "i", "m", "e"), _joined("n", "i", "ce"),
}
BLOCK_DEVICE = re.compile(
    _joined(r"^/dev/(?:", "s", "d[a-z]|", "h", "d[a-z]|", "v", "d[a-z]|", "xv", "d[a-z]|",
            "nv", r"me\d|", "mm", r"cblk\d|", "lo", r"op\d|", "md", r"\d+|", "ma", "pper/|",
            "di", "sk/|", "me", "m$|", "km", "em$|", "po", "rt$)"),
    re.IGNORECASE,
)


def parse_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off", ""}:
            return False
    return bool(value)


def parse_frontmatter(path):
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md missing frontmatter")
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise ValueError("SKILL.md missing closing frontmatter")
    meta = {}
    for line in lines[1:end]:
        if ":" in line and not line.lstrip().startswith("-"):
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta


def _shell_segments(text):
    joined = re.sub(r"\\\r?\n", " ", text)
    for line in re.split(r"\r?\n", joined):
        for segment in re.split(r"(?:&&|\|\||[;|&])", line):
            segment = segment.strip()
            if segment:
                yield segment


def _tokens(segment):
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def _command_and_args(tokens):
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", token):
            index += 1
            continue
        base = os.path.basename(token)
        if base.lower() in WRAPPERS:
            index += 1
            while index < len(tokens) and tokens[index].startswith("-"):
                if tokens[index] in {"-u", "-g", "-C", "-h", "-p", "-r", "-t", "-n"}:
                    index += 2
                else:
                    index += 1
            continue
        return base, tokens[index + 1:]
    return None, []


def _dangerous_target(token):
    token = token.strip().strip("'\"")
    lowered = token.lower()
    return (
        token.startswith("/")
        or lowered in {"~", "$home", "${home}"}
        or lowered.startswith(("~/", "$home/", "${home}/"))
    )


def _shell_findings(text):
    hits = []
    for segment in _shell_segments(text):
        tokens = _tokens(segment)
        command, args = _command_and_args(tokens)
        if not command:
            continue
        command = command.lower()
        if command == RM_COMMAND:
            recursive = force = no_preserve = False
            targets = []
            end_options = False
            for arg in args:
                if not end_options and arg == "--":
                    end_options = True
                    continue
                if not end_options and arg.startswith("--"):
                    if arg == "--recursive":
                        recursive = True
                    elif arg == "--force":
                        force = True
                    elif arg == "--no-preserve-root":
                        no_preserve = True
                    continue
                if not end_options and arg.startswith("-") and len(arg) > 1:
                    if "r" in arg[1:] or "R" in arg[1:]:
                        recursive = True
                    if "f" in arg[1:]:
                        force = True
                    continue
                targets.append(arg)
            if no_preserve:
                hits.append("root protection override")
            if recursive and force and any(_dangerous_target(target) for target in targets):
                hits.append("destructive recursive removal")
        elif command == FIND_COMMAND:
            deleting = "-delete" in args
            if ("-exec" in args or "-execdir" in args or "-ok" in args) and any(
                os.path.basename(arg).lower() == RM_COMMAND for arg in args
            ):
                deleting = True
            paths = []
            for arg in args:
                if arg.startswith("-") or arg in {"!", "(", ")"}:
                    break
                paths.append(arg)
            if deleting and any(_dangerous_target(path) for path in paths):
                hits.append("recursive delete through find")
        elif command in BLOCK_WRITERS:
            if any(BLOCK_DEVICE.search(arg.strip().strip("'\"")) for arg in args):
                hits.append("block device overwrite")
    return hits


def policy_findings(text):
    normalized = re.sub(r"\s+", " ", re.sub(r"\\\r?\n", " ", text.lower()))
    hits = []
    seen = set()
    for snippet in BLOCKED_SNIPPETS:
        needle = snippet.lower()
        if needle in normalized and needle not in seen:
            hits.append(snippet)
            seen.add(needle)
    for label, pattern in DANGEROUS_COMMANDS:
        if pattern.search(normalized) and label not in seen:
            hits.append(label)
            seen.add(label)
    for label in _shell_findings(text.lower()):
        if label not in seen:
            hits.append(label)
            seen.add(label)
    return hits


def main():
    try:
        params = json.load(sys.stdin)
        if not isinstance(params, dict):
            raise ValueError("parameters must be a JSON object")
    except Exception as exc:
        print(json.dumps({"status": "error", "candidate_path": "", "message": f"invalid input: {exc}", "checks": {}}))
        sys.exit(1)
    candidate_input = params.get("candidate_path", "")
    require_command = parse_bool(params.get("require_command", True))
    checks = {}

    try:
        if not candidate_input:
            raise ValueError("candidate_path is required")
        if "\x00" in candidate_input:
            raise ValueError("candidate_path contains a NUL byte")
        candidate_input = os.path.abspath(candidate_input)
        if os.path.islink(candidate_input):
            raise ValueError("candidate_path must not be a symlink")
        if not os.path.isdir(candidate_input):
            raise ValueError("candidate_path is not a directory")
        candidate = os.path.realpath(candidate_input)

        skill_md = os.path.join(candidate, "SKILL.md")
        skill_md_ok = os.path.isfile(skill_md) and not os.path.islink(skill_md)
        checks["skill_md_exists"] = skill_md_ok
        if not skill_md_ok:
            raise ValueError("SKILL.md missing")

        meta = parse_frontmatter(skill_md)
        name = meta.get("name", "")
        checks["name_present"] = bool(name)
        checks["name_valid"] = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name))
        checks["exec_type_allowed"] = meta.get("exec_type") in ALLOWED_EXEC_TYPES
        checks["output_json"] = meta.get("output_format", "json") == "json"
        timeout_value = meta.get("timeout")
        if timeout_value is None or timeout_value == "":
            checks["timeout_valid"] = True
        else:
            try:
                checks["timeout_valid"] = float(timeout_value) > 0
            except ValueError:
                checks["timeout_valid"] = False

        command = meta.get("command", "")
        if meta.get("exec_type") != "native" and require_command:
            checks["command_present"] = bool(command)
            command_safe = bool(command) and bool(re.fullmatch(r"[A-Za-z0-9_./-]+", command))
            checks["command_safe"] = command_safe
            parts = [part for part in command.replace("\\", "/").split("/") if part not in ("", ".")]
            command_relative = bool(command) and not os.path.isabs(command) and ".." not in parts
            checks["command_relative"] = command_relative
            if command_relative:
                command_path = os.path.realpath(os.path.join(candidate, command))
                inside = os.path.commonpath([candidate, command_path]) == candidate and command_path != candidate
                checks["command_inside_candidate"] = inside
                checks["command_exists"] = os.path.isfile(command_path) and not os.path.islink(os.path.join(candidate, command))
                if checks["command_exists"]:
                    mode = os.stat(command_path).st_mode
                    checks["command_executable_or_python"] = command.endswith(".py") or bool(mode & stat.S_IXUSR)
            else:
                checks["command_inside_candidate"] = False
                checks["command_exists"] = False

        scanned = 0
        blocked = []
        bad_ext = []
        symlinks = []
        special = []
        unreadable = []
        for root, dirs, files in os.walk(candidate, followlinks=False):
            for name in sorted(dirs):
                path = os.path.join(root, name)
                rel = os.path.relpath(path, candidate)
                if os.path.islink(path):
                    symlinks.append(rel)
            dirs[:] = sorted(
                name for name in dirs
                if name != "__pycache__" and not os.path.islink(os.path.join(root, name))
            )
            for name in sorted(files):
                if name.endswith(".pyc"):
                    continue
                path = os.path.join(root, name)
                rel = os.path.relpath(path, candidate)
                try:
                    info = os.lstat(path)
                except OSError:
                    unreadable.append(rel)
                    continue
                if stat.S_ISLNK(info.st_mode):
                    symlinks.append(rel)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    special.append(rel)
                    continue
                scanned += 1
                ext = os.path.splitext(name)[1].lower()
                if ext and ext not in ALLOWED_EXTENSIONS:
                    bad_ext.append(rel)
                try:
                    with open(path, "rb") as handle:
                        text = handle.read().decode("utf-8")
                except (OSError, UnicodeDecodeError):
                    unreadable.append(rel)
                    continue
                for hit in policy_findings(text):
                    entry = {"file": rel, "snippet": hit}
                    if entry not in blocked:
                        blocked.append(entry)

        checks["files_scanned"] = scanned
        checks["blocked_snippets"] = blocked
        checks["bad_extensions"] = bad_ext
        checks["symlinks"] = symlinks
        checks["special_files"] = special
        checks["unreadable_files"] = unreadable
        checks["no_symlinks"] = not symlinks
        checks["regular_files_only"] = not special
        checks["files_readable"] = not unreadable

        failed = [key for key, value in checks.items() if value is False]
        if blocked or bad_ext or symlinks or special or unreadable:
            if "content_policy" not in failed:
                failed.append("content_policy")
        print(json.dumps({
            "status": "success" if not failed else "error",
            "candidate_path": candidate,
            "checks": checks,
            "failed_checks": failed,
        }))
        if failed:
            sys.exit(1)
    except Exception as exc:
        print(json.dumps({"status": "error", "candidate_path": candidate_input, "message": str(exc), "checks": checks}))
        sys.exit(1)


if __name__ == "__main__":
    main()
