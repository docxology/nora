from __future__ import annotations

import importlib.util
import json
import sqlite3
import stat
import sys
import time
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "telegram_outbox_sender.py"


def load_sender():
    spec = importlib.util.spec_from_file_location("telegram_outbox_sender_unit", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def make_proposal_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE proposals ("
            "id INTEGER PRIMARY KEY, status TEXT, outbox_path TEXT, delivery_status TEXT, "
            "delivered_at TEXT, notified_at TEXT, requires_confirmation INTEGER DEFAULT 0, "
            "updated_at TEXT)"
        )


def test_sender_rejects_media_outside_trusted_root_and_symlinks(tmp_path: Path, monkeypatch) -> None:
    sender = load_sender()
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    secret = tmp_path / "secret.env"
    secret.write_text("TELEGRAM_BOT_TOKEN=supersecret\n", encoding="utf-8")
    real_image = outbox / "plot.png"
    real_image.write_bytes(b"png")
    symlink = outbox / "plot-link.png"
    symlink.symlink_to(real_image)
    directory = outbox / "not-a-file.png"
    directory.mkdir()
    oversized = outbox / "large.png"
    oversized.write_bytes(b"12345")

    calls = []

    def fake_call(token, method, fields, files=None, timeout=30):
        calls.append((method, files))
        return {"ok": True, "result": {"message_id": 1}}

    monkeypatch.setattr(sender, "call_telegram", fake_call)
    bad_paths = [
        str(secret),
        str(symlink),
        str(directory),
    ]
    for index, bad_path in enumerate(bad_paths):
        payload_path = outbox / f"bad-{index}.json"
        write_json(payload_path, {
            "status": "pending",
            "message": "hi",
            "photo_path": bad_path,
            "telegram": {"method": "sendPhoto", "photo": bad_path, "caption": "hi"},
        })
        with pytest.raises(RuntimeError):
            sender.send_payload(str(payload_path), token="tok", chat_id="1", save_status=False)
    assert calls == []

    monkeypatch.setattr(sender, "MAX_ATTACHMENT_BYTES", 4)
    payload_path = outbox / "too-big.json"
    write_json(payload_path, {
        "status": "pending",
        "message": "hi",
        "telegram": {"method": "sendPhoto", "photo": str(oversized), "caption": "hi"},
    })
    with pytest.raises(RuntimeError):
        sender.send_payload(str(payload_path), token="tok", chat_id="1", save_status=False)
    with pytest.raises(RuntimeError):
        sender.encode_multipart({"chat_id": "1"}, {"photo": str(symlink)})
    assert calls == []


def test_media_groups_over_ten_are_split_not_dropped(tmp_path: Path, monkeypatch) -> None:
    sender = load_sender()
    outbox = (tmp_path / "outbox").resolve()
    outbox.mkdir()
    media = []
    for index in range(12):
        image = outbox / f"plot-{index}.png"
        image.write_bytes(f"image-{index}".encode())
        media.append({"type": "photo", "path": str(image), "caption": f"plot {index}"})
    path = outbox / "group.json"
    write_json(path, {
        "status": "pending",
        "message": "report",
        "telegram": {
            "method": "sendMediaGroup",
            "caption": "report",
            "media": media,
        },
    })
    calls = []

    def fake_call(token, method, fields, files=None, timeout=30):
        group = json.loads(fields["media"])
        calls.append((method, len(group), sorted((files or {}).keys())))
        return {"ok": True, "result": {"message_id": len(calls)}}

    monkeypatch.setattr(sender, "call_telegram", fake_call)
    result = sender.send_payload_to_recipients(str(path), "tok", ["1"])

    assert result["status"] == "sent"
    assert [call[0] for call in calls] == ["sendMediaGroup", "sendMediaGroup"]
    assert [call[1] for call in calls] == [10, 2]
    assert all(len(call[2]) == call[1] for call in calls)
    saved = json.loads(path.read_text(encoding="utf-8"))
    receipts = saved["telegram_parts_by_chat"]["1"]
    assert receipts["media"]["status"] == "acknowledged"
    assert receipts["media_2"]["status"] == "acknowledged"
    assert saved["recipient_chat_ids"] == ["1"]


def test_ordinary_payload_marks_ambiguous_failure_uncertain_without_duplicate(
    tmp_path: Path, monkeypatch,
) -> None:
    sender = load_sender()
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    path = outbox / "message.json"
    write_json(path, {
        "status": "pending",
        "message": "hello",
        "telegram": {"method": "sendMessage", "text": "hello"},
    })
    calls = []

    def fake_call(token, method, fields, files=None, timeout=30):
        calls.append(fields.get("text"))
        if len(calls) == 1:
            raise TimeoutError("timed out after Telegram accepted")
        return {"ok": True, "result": {"message_id": 2}}

    monkeypatch.setattr(sender, "call_telegram", fake_call)
    with pytest.raises(RuntimeError):
        sender.send_payload_to_recipients(str(path), "tok", ["1"])

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["status"] == "delivery_uncertain"
    assert saved["telegram_parts_by_chat"]["1"]["text"]["status"] == "uncertain"
    assert saved["recipient_chat_ids"] == ["1"]
    assert saved["send_attempts"] == 1

    second = sender.send_payload_to_recipients(str(path), "tok", ["1"])
    assert second["status"] == "delivery_uncertain"
    assert calls == ["hello"]


def test_ordinary_payload_retries_after_failure_before_send(tmp_path: Path, monkeypatch) -> None:
    sender = load_sender()
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    path = outbox / "message.json"
    write_json(path, {
        "status": "pending",
        "message": "hello",
        "telegram": {"method": "sendMessage", "text": "hello"},
    })
    calls = []

    def fake_call(token, method, fields, files=None, timeout=30):
        calls.append(fields.get("text"))
        if len(calls) == 1:
            raise ConnectionRefusedError("connection refused")
        return {"ok": True, "result": {"message_id": 3}}

    monkeypatch.setattr(sender, "call_telegram", fake_call)
    with pytest.raises(RuntimeError):
        sender.send_payload_to_recipients(str(path), "tok", ["1"])
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["status"] == "pending"
    assert saved["telegram_parts_by_chat"]["1"]["text"]["status"] == "not_sent"

    saved["next_attempt_at"] = 0
    path.write_text(json.dumps(saved), encoding="utf-8")
    result = sender.send_payload_to_recipients(str(path), "tok", ["1"])
    assert result["status"] == "sent"
    assert calls == ["hello", "hello"]


def test_delivery_paths_are_confined_and_lock_stays_in_trusted_root(
    tmp_path: Path, monkeypatch,
) -> None:
    sender = load_sender()
    outbox = (tmp_path / "outbox").resolve()
    state = (tmp_path / "state").resolve()
    victim_dir = (tmp_path / "victim").resolve()
    outbox.mkdir()
    victim_dir.mkdir()
    make_proposal_db(state / "proactive_field.db")
    monkeypatch.setenv("NORA_STATE_DIR", str(state))

    victim = victim_dir / "config.json"
    victim.write_text('{"original": true}', encoding="utf-8")
    bad = outbox / "bad.json"
    write_json(bad, {
        "status": "pending",
        "message": "PWNED",
        "delivery": {
            "durable_path": str(victim_dir / "durable.json"),
            "proposal_db": str(state / "proactive_field.db"),
            "proposal_id": 1,
            "expires_at": 9999999999,
        },
    })
    with pytest.raises(RuntimeError):
        sender.mark_skipped_by_gateway(str(bad), None, "stale")
    assert victim.read_text(encoding="utf-8") == '{"original": true}'
    assert not (victim_dir / "durable.json").exists()
    assert not (victim_dir / "durable.json.lock").exists()

    traversal = outbox / "traversal.json"
    write_json(traversal, {
        "status": "pending",
        "message": "x",
        "delivery": {
            "durable_path": str(state / "delivery" / ".." / ".." / "victim" / "durable.json"),
            "proposal_db": str(state / "proactive_field.db"),
            "proposal_id": 1,
            "expires_at": 9999999999,
        },
    })
    with pytest.raises(RuntimeError):
        sender.load_payload(str(traversal))

    dispatch = outbox / "dispatch.json"
    durable = state / "delivery" / "proposal_1_0" / "outbox.json"
    package = {
        "status": "pending",
        "message": "valid",
        "telegram": {"method": "sendMessage", "text": "valid"},
        "delivery": {
            "version": 1,
            "durable_path": str(durable),
            "dispatch_path": str(dispatch),
            "proposal_db": str(state / "proactive_field.db"),
            "proposal_id": 1,
            "expires_at": time.time() + 3600,
        },
    }
    durable.parent.mkdir(parents=True)
    write_json(durable, package)
    write_json(dispatch, package)
    with sqlite3.connect(state / "proactive_field.db") as connection:
        connection.execute(
            "INSERT INTO proposals(id, status, outbox_path) VALUES(1, 'pending', ?)",
            (str(durable),),
        )
    assert sender.load_payload(str(dispatch))["message"] == "valid"
    with sender.delivery_lock(str(dispatch)):
        pass
    assert (durable.parent / "outbox.json.lock").is_file()
    assert not (outbox / "dispatch.json.lock").exists()


def test_load_payload_rejects_symlinked_outbox_entry(tmp_path: Path) -> None:
    sender = load_sender()
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    outside = tmp_path / "outside.json"
    write_json(outside, {"status": "pending", "message": "outside"})
    link = outbox / "entry.json"
    link.symlink_to(outside)
    with pytest.raises(RuntimeError):
        sender.load_payload(str(link))


def test_save_payload_and_lock_use_private_permissions(tmp_path: Path) -> None:
    sender = load_sender()
    outbox = tmp_path / "outbox"
    outbox.mkdir(mode=0o755)
    target = outbox / "nested" / "payload.json"
    payload = {"status": "pending", "message": "hi"}
    sender.save_payload(str(target), payload)
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700
    with sender.delivery_lock(str(target)):
        pass
    lock = Path(str(target) + ".lock")
    assert lock.is_file()
    assert stat.S_IMODE(lock.stat().st_mode) == 0o600


def test_payload_proposal_db_does_not_escalate_trusted_roots(tmp_path: Path, monkeypatch) -> None:
    sender = load_sender()
    outbox = (tmp_path / "outbox").resolve()
    state = (tmp_path / "state").resolve()
    outside = (tmp_path / "outside").resolve()
    outbox.mkdir()
    state.mkdir()
    outside.mkdir()
    # A valid-looking database outside the configured roots used to make its
    # whole parent directory trusted merely because the payload named it.
    make_proposal_db(outside / "proactive_field.db")
    make_proposal_db(state / "proactive_field.db")
    monkeypatch.setenv("PICOCLAW_OUTBOX", str(outbox))
    monkeypatch.setenv("NORA_STATE_DIR", str(state))
    victim = outside / "victim.json"
    victim.write_text('{"original": true}', encoding="utf-8")
    durable = outside / "durable.json"
    durable.write_text('{"original": true}', encoding="utf-8")
    payload_path = outbox / "escalation.json"
    write_json(payload_path, {
        "status": "pending",
        "message": "PWNED",
        "delivery": {
            "durable_path": str(durable),
            "dispatch_path": str(outbox / "dispatch.json"),
            "proposal_db": str(outside / "proactive_field.db"),
            "proposal_id": 1,
            "expires_at": 9999999999,
        },
    })
    with pytest.raises(RuntimeError):
        sender.load_payload(str(payload_path))
    with pytest.raises(RuntimeError):
        sender.mark_skipped_by_gateway(str(payload_path), None, "stale")
    assert victim.read_text(encoding="utf-8") == '{"original": true}'
    assert durable.read_text(encoding="utf-8") == '{"original": true}'
    assert not (outside / "durable.json.lock").exists()

    state_db = state / "proactive_field.db"
    durable_link = state / "durable-link.json"
    durable_link.symlink_to(durable)
    db_link = state / "db-link.db"
    db_link.symlink_to(outside / "proactive_field.db")
    alias_state = state / "alias"
    alias_state.symlink_to(outside)
    crafted_links = [
        {"durable_path": str(durable_link), "proposal_db": str(state_db)},
        {"durable_path": str(alias_state / "durable.json"), "proposal_db": str(state_db)},
        {"durable_path": str(state / "delivery" / "proposal_2.json"), "proposal_db": str(db_link)},
    ]
    for index, fields in enumerate(crafted_links):
        link_payload = outbox / f"link-{index}.json"
        write_json(link_payload, {
            "status": "pending",
            "message": "x",
            "delivery": {
                **fields,
                "dispatch_path": str(outbox / "dispatch.json"),
                "proposal_id": 1,
                "expires_at": 9999999999,
            },
        })
        with pytest.raises(RuntimeError):
            sender.load_payload(str(link_payload))


def test_delivery_dispatch_path_is_confined_to_trusted_roots(
    tmp_path: Path, monkeypatch,
) -> None:
    sender = load_sender()
    outbox = (tmp_path / "outbox").resolve()
    state = (tmp_path / "state").resolve()
    outside = (tmp_path / "outside").resolve()
    outbox.mkdir()
    state.mkdir()
    outside.mkdir()
    make_proposal_db(state / "proactive_field.db")
    monkeypatch.setenv("PICOCLAW_OUTBOX", str(outbox))
    monkeypatch.setenv("NORA_STATE_DIR", str(state))
    victim = outside / "dispatch.json"
    victim.write_text('{"original": true}', encoding="utf-8")
    symlink = outbox / "dispatch-link.json"
    symlink.symlink_to(victim)
    real_state = state / "real"
    real_state.mkdir()
    alias = state / "alias"
    alias.symlink_to(real_state)
    durable = state / "delivery" / "proposal_1" / "outbox.json"
    durable.parent.mkdir(parents=True)
    write_json(durable, {"status": "pending", "message": "valid"})
    crafted_dispatch_paths = [
        str(victim),
        str(outside / "missing-dispatch.json"),
        str(outbox / ".." / "outside" / "dispatch.json"),
        str(symlink),
        str(alias / "dispatch.json"),
    ]
    for index, dispatch_path in enumerate(crafted_dispatch_paths):
        payload_path = outbox / f"dispatch-{index}.json"
        write_json(payload_path, {
            "status": "pending",
            "message": "valid",
            "delivery": {
                "durable_path": str(durable),
                "dispatch_path": dispatch_path,
                "proposal_db": str(state / "proactive_field.db"),
                "proposal_id": 1,
                "expires_at": time.time() + 3600,
            },
        })
        with pytest.raises(RuntimeError):
            sender.load_payload(str(payload_path))
    assert victim.read_text(encoding="utf-8") == '{"original": true}'

    valid_path = outbox / "valid-dispatch-package.json"
    write_json(valid_path, {
        "status": "pending",
        "message": "valid",
        "delivery": {
            "durable_path": str(durable),
            "dispatch_path": str(outbox / "not-yet-written-dispatch.json"),
            "proposal_db": str(state / "proactive_field.db"),
            "proposal_id": 1,
            "expires_at": time.time() + 3600,
        },
    })
    assert sender.load_payload(str(valid_path))["message"] == "valid"


@pytest.mark.parametrize("retryable_status", ["not_sent", "rejected"])
def test_held_recipient_is_never_resent_while_retryable_recipient_retries(
    tmp_path: Path, monkeypatch, retryable_status: str,
) -> None:
    sender = load_sender()
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    path = outbox / "multi-recipient.json"
    write_json(path, {
        "status": "pending",
        "message": "hello",
        "send_attempts": 1,
        "recipient_chat_ids": ["1", "2"],
        "telegram_parts_by_chat": {
            "1": {"text": {"status": "uncertain", "method": "sendMessage"}},
            "2": {"text": {"status": retryable_status, "method": "sendMessage"}},
        },
        "telegram": {"method": "sendMessage", "text": "hello"},
    })
    assert sender.delivery_retry_status(json.loads(path.read_text(encoding="utf-8"))) == "pending"

    calls = []
    attempted = []
    original_send_payload = sender.send_payload

    def fake_call(token, method, fields, files=None, timeout=30):
        calls.append(str(fields.get("chat_id")))
        return {"ok": True, "result": {"message_id": 5}}

    def spy_send_payload(payload_path, token, chat_id, **kwargs):
        attempted.append(str(chat_id))
        return original_send_payload(payload_path, token, chat_id, **kwargs)

    monkeypatch.setattr(sender, "call_telegram", fake_call)
    monkeypatch.setattr(sender, "send_payload", spy_send_payload)
    with pytest.raises(RuntimeError):
        sender.send_payload_to_recipients(str(path), "tok", ["1", "2"])

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert attempted == ["2"]
    assert calls == ["2"]
    assert saved["status"] == "delivery_uncertain"
    assert saved["delivered_chat_ids"] == ["2"]
    assert saved["telegram_parts_by_chat"]["1"]["text"]["status"] == "uncertain"
    assert saved["telegram_parts_by_chat"]["2"]["text"]["status"] == "acknowledged"
    assert sender.delivery_retry_status(saved) == "delivery_uncertain"

    second = sender.send_payload_to_recipients(str(path), "tok", ["1", "2"])
    assert second["status"] == "delivery_uncertain"
    assert calls == ["2"]
