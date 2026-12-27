import importlib.util
import json
import os
import pathlib
import stat
import subprocess
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNNER = ROOT / "skills" / "farmer_notify" / "run.py"
SENDER_PATH = ROOT / "scripts" / "telegram_outbox_sender.py"
SENDER_SPEC = importlib.util.spec_from_file_location("telegram_outbox_sender_test", SENDER_PATH)
SENDER = importlib.util.module_from_spec(SENDER_SPEC)
SENDER_SPEC.loader.exec_module(SENDER)


class FarmerNotifyTest(unittest.TestCase):
    def run_notify(self, payload, check=True, env_updates=None):
        env = os.environ.copy()
        env.update({key: str(value) for key, value in (env_updates or {}).items()})
        return subprocess.run(
            [str(RUNNER)],
            input=json.dumps(payload),
            text=True,
            capture_output=True,
            check=check,
            env=env,
        )

    def test_notifications_with_the_same_title_in_one_second_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            outbox = pathlib.Path(tmp) / "picoclaw_outbox"
            for message in ("first message", "second message"):
                proc = self.run_notify({
                    "title": "Same Title",
                    "message": message,
                    "outbox_dir": str(outbox),
                }, env_updates={"PICOCLAW_OUTBOX": str(outbox)})
                self.assertEqual(json.loads(proc.stdout)["status"], "success")
            json_files = sorted(outbox.glob("*.json"))
            self.assertEqual(len(json_files), 2)
            self.assertEqual(
                {json.loads(path.read_text())["message"] for path in json_files},
                {"first message", "second message"},
            )
            self.assertEqual(stat.S_IMODE(outbox.stat().st_mode), 0o700)
            for path in list(outbox.glob("*.json")) + list(outbox.glob("*.md")):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_symlinked_or_untrusted_media_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = pathlib.Path(tmp) / "plot.png"
            real.write_bytes(b"png-smoke-test")
            link = pathlib.Path(tmp) / "plot-link.png"
            link.symlink_to(real)
            for media_path in (str(link), "/etc/hosts"):
                outbox = pathlib.Path(tmp) / "picoclaw_outbox"
                proc = self.run_notify({
                    "title": "Rejected",
                    "message": "Should not be packaged",
                    "media": [{"type": "photo", "path": media_path}],
                    "outbox_dir": str(outbox),
                }, check=False, env_updates={
                    "NORA_TRUSTED_ROOTS": tmp,
                    "PICOCLAW_OUTBOX": str(outbox),
                })
                self.assertNotEqual(proc.returncode, 0)
                result = json.loads(proc.stdout)
                self.assertEqual(result["status"], "error")
                self.assertFalse(outbox.exists() and any(outbox.iterdir()))

    def test_symlinked_outbox_and_traversal_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "outside"
            target.mkdir()
            link = pathlib.Path(tmp) / "outbox"
            link.symlink_to(target)
            proc = self.run_notify({
                "title": "Rejected",
                "message": "Should not be written",
                "outbox_dir": str(link),
            }, check=False)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout)["status"], "error")
            self.assertEqual(list(target.iterdir()), [])
            proc = self.run_notify({
                "title": "Rejected",
                "message": "Should not be written",
                "outbox_dir": str(pathlib.Path(tmp) / "a" / ".." / "outbox"),
            }, check=False)
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout)["status"], "error")

    def test_outbox_dir_equal_to_tempdir_or_shared_roots_is_rejected_without_chmod(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            state = root / "state"
            state.mkdir()
            home = root / "home"
            workspace = home / "workspace"
            workspace.mkdir(parents=True)
            tempdir = pathlib.Path(tempfile.gettempdir())
            before_temp = stat.S_IMODE(tempdir.stat().st_mode)
            before_workspace = stat.S_IMODE(workspace.stat().st_mode)
            env = {
                "NORA_STATE_DIR": str(state),
                "PICOCLAW_HOME": str(home),
                "NORA_TRUSTED_ROOTS": tmp,
            }
            for bad in (tempdir, pathlib.Path("/tmp"), state, workspace, root / "outbox"):
                with self.subTest(outbox_dir=str(bad)):
                    proc = self.run_notify({
                        "title": "Rejected",
                        "message": "Must not chmod a shared root",
                        "outbox_dir": str(bad),
                    }, check=False, env_updates=env)
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertEqual(json.loads(proc.stdout)["status"], "error")
            self.assertEqual(stat.S_IMODE(tempdir.stat().st_mode), before_temp)
            self.assertEqual(stat.S_IMODE(workspace.stat().st_mode), before_workspace)

    def test_state_delivery_outbox_is_allowed_and_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            state = root / "state"
            state.mkdir()
            before_state = stat.S_IMODE(state.stat().st_mode)
            outbox = state / "delivery" / "proposal_1_0"
            proc = self.run_notify({
                "title": "Delivery",
                "message": "Durable package",
                "outbox_dir": str(outbox),
            }, env_updates={"NORA_STATE_DIR": str(state)})
            self.assertEqual(json.loads(proc.stdout)["status"], "success")
            self.assertTrue(outbox.is_dir())
            self.assertEqual(stat.S_IMODE(outbox.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), before_state)

    def test_media_notification_preserves_followup_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = pathlib.Path(tmp) / "plot.png"
            image.write_bytes(b"png-smoke-test")
            message = "Evidence-based report text"
            outbox = pathlib.Path(tmp) / "picoclaw_outbox"
            payload = {
                "title": "Black-rot infection watch",
                "message": message,
                "text_after_photo": message,
                "media": [{"type": "photo", "path": str(image)}],
                "outbox_dir": str(outbox),
            }
            env = os.environ.copy()
            env.update({"NORA_TRUSTED_ROOTS": tmp, "PICOCLAW_OUTBOX": str(outbox)})
            proc = subprocess.run(
                [str(RUNNER)],
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                check=True,
                env=env,
            )
            result = json.loads(proc.stdout)
            saved = json.loads(pathlib.Path(result["outbox_json"]).read_text())
            self.assertEqual(saved["telegram"]["method"], "sendPhoto")
            self.assertEqual(saved["telegram"]["text_after_photo"], message)

    def test_three_disease_plots_are_packaged_as_one_media_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = []
            for disease in ("downy_mildew", "powdery_mildew", "black_rot"):
                image = pathlib.Path(tmp) / f"{disease}.png"
                image.write_bytes(f"{disease}-png-smoke-test".encode())
                media.append({
                    "type": "photo",
                    "path": str(image),
                    "disease": disease,
                    "caption": disease,
                })
            outbox = pathlib.Path(tmp) / "picoclaw_outbox"
            env = os.environ.copy()
            env.update({"NORA_TRUSTED_ROOTS": tmp, "PICOCLAW_OUTBOX": str(outbox)})
            proc = subprocess.run(
                [str(RUNNER)],
                input=json.dumps({
                    "title": "Three-disease report",
                    "message": "Current vineyard evidence",
                    "text_after_photo": "Current vineyard evidence",
                    "media": media,
                    "outbox_dir": str(outbox),
                }),
                text=True,
                capture_output=True,
                check=True,
                env=env,
            )
            result = json.loads(proc.stdout)
            saved = json.loads(pathlib.Path(result["outbox_json"]).read_text())
            self.assertEqual(saved["telegram"]["method"], "sendMediaGroup")
            self.assertEqual(len(saved["telegram"]["media"]), 3)
            self.assertEqual(
                {item["disease"] for item in saved["telegram"]["media"]},
                {"downy_mildew", "powdery_mildew", "black_rot"},
            )
            self.assertTrue(all(pathlib.Path(item["path"]).exists() for item in saved["telegram"]["media"]))
            dispatched = SENDER.send_payload(
                result["outbox_json"],
                token="dry-run-token",
                chat_id="1",
                dry_run=True,
                save_status=False,
            )
            self.assertEqual(dispatched["telegram_result"][0]["method"], "sendMediaGroup")
            self.assertEqual(dispatched["telegram_result"][0]["media_count"], 3)


CAPTURE_IMAGE = ROOT / "skills" / "capture_image" / "run.py"
CAPTURE_AUDIO_MAIX = ROOT / "skills" / "capture_audio_maix" / "run.py"
CAPTURE_AUDIO = ROOT / "skills" / "capture_audio" / "run.sh"
CAPTURE_VIDEO = ROOT / "skills" / "capture_video" / "run.sh"


class CapturePathPolicyTest(unittest.TestCase):
    def run_capture(self, command, payload, env_updates=None):
        env = os.environ.copy()
        env.update({key: str(value) for key, value in (env_updates or {}).items()})
        return subprocess.run(
            [str(command)],
            input=json.dumps(payload) if payload is not None else None,
            text=True,
            capture_output=True,
            env=env,
            timeout=30,
        )

    def test_capture_skills_reject_state_workspace_and_skill_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            state = root / "state"
            state.mkdir()
            workspace = root / "home" / "workspace"
            workspace.mkdir(parents=True)
            skill_file = ROOT / "skills" / "capture_audio" / "run.sh"
            cases = [
                (CAPTURE_IMAGE, {"output_path": str(state / "config.json")}, {"NORA_STATE_DIR": str(state)}),
                (CAPTURE_IMAGE, {"output_path": str(state / "frame.jpg")}, {"NORA_STATE_DIR": str(state)}),
                (CAPTURE_IMAGE, {"output_path": str(workspace / "frame.jpg")}, {"PICOCLAW_HOME": str(root / "home")}),
                (CAPTURE_IMAGE, {"output_path": str(skill_file)}, {}),
                (CAPTURE_AUDIO_MAIX, {}, {"SKILL_OUTPUT_PATH": str(state / "capture.wav"), "NORA_STATE_DIR": str(state)}),
                (CAPTURE_AUDIO, {}, {"SKILL_OUTPUT_PATH": str(state / "capture.wav"), "NORA_STATE_DIR": str(state)}),
                (CAPTURE_VIDEO, {}, {"SKILL_OUTPUT_PATH": str(state / "clip.mp4"), "NORA_STATE_DIR": str(state)}),
            ]
            for command, payload, env_updates in cases:
                with self.subTest(command=command.name, env=env_updates):
                    proc = self.run_capture(command, payload, env_updates)
                    self.assertNotEqual(proc.returncode, 0, proc.stdout)
                    self.assertEqual(json.loads(proc.stdout)["status"], "error")
            self.assertFalse((state / "config.json").exists())
            self.assertFalse((workspace / "frame.jpg").exists())

    def test_capture_image_writes_only_to_dedicated_media_and_refuses_overwrite_or_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            fake = root / "fake"
            (fake / "maix").mkdir(parents=True)
            (fake / "maix" / "__init__.py").write_text(
                "class _Image:\n"
                "    def save(self, path):\n"
                "        with open(path, 'wb') as handle: handle.write(b'jpeg')\n"
                "class _Camera:\n"
                "    def __init__(self, *args, **kwargs): pass\n"
                "    def read(self): return _Image()\n"
                "class _Cam: Camera = _Camera\n"
                "camera = _Cam()\n"
                "image = type('Image', (), {})()\n")
            state = root / "state"
            media = state / "media"
            media.mkdir(parents=True)
            env = {"NORA_STATE_DIR": str(state), "PYTHONPATH": str(fake)}
            out = media / "frame.jpg"
            proc = self.run_capture(CAPTURE_IMAGE, {"output_path": str(out)}, env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "success")
            self.assertEqual(out.read_bytes(), b"jpeg")
            self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)

            again = self.run_capture(CAPTURE_IMAGE, {"output_path": str(out)}, env)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(out.read_bytes(), b"jpeg")

            victim = root / "victim.jpg"
            victim.write_bytes(b"original")
            link = media / "link.jpg"
            link.symlink_to(victim)
            symlink = self.run_capture(CAPTURE_IMAGE, {"output_path": str(link)}, env)
            self.assertNotEqual(symlink.returncode, 0)
            self.assertEqual(victim.read_bytes(), b"original")

    def test_capture_video_uses_capture_root_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            ffmpeg = bin_dir / "ffmpeg"
            ffmpeg.write_text("#!/bin/sh\nfor last; do :; done\nprintf video > \"$last\"\nexit 0\n")
            ffmpeg.chmod(0o755)
            capture_dir = root / "capture"
            capture_dir.mkdir()
            out = capture_dir / "clip.mp4"
            env = {
                "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
                "NORA_CAPTURE_DIR": str(capture_dir),
                "SKILL_DURATION": "1",
                "SKILL_FPS": "5",
                "SKILL_OUTPUT_PATH": str(out),
            }
            proc = self.run_capture(CAPTURE_VIDEO, {}, env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], "success")
            self.assertEqual(out.read_bytes(), b"video")
            self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
            again = self.run_capture(CAPTURE_VIDEO, {}, env)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual(out.read_bytes(), b"video")


if __name__ == "__main__":
    unittest.main()
