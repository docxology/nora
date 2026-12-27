"""nora must run where the experiment is, not only on one board.

The executor is a static Go binary and the research engine is standard-library
Python, so the same tree belongs on a board, a laptop, and a cloud VM. These
tests pin the contract that makes that true: hardware skills declare
themselves, off-board hosts skip them with a reason, and the deployment files
describe what actually exists.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
DEPLOY = ROOT / "deploy"

HARDWARE_MARKERS = (
    "/dev/video", "/dev/i2c", "/dev/gpiochip", "maix", "cvitek",
    "arecord", "v4l2", "smbus", "i2cdetect", "gpioset",
)


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    return text[3:end] if end != -1 else ""


def systemd_environment_entries(unit):
    entries = []
    for line in unit.splitlines():
        stripped = line.strip()
        if not stripped.startswith("Environment="):
            continue
        for token in shlex.split(stripped[len("Environment="):]):
            name, separator, value = token.partition("=")
            if not separator or not name:
                raise ValueError(f"malformed systemd Environment= token: {token!r}")
            entries.append((name, value))
    return entries


def env_example_assignments(text):
    assignments = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        assignments[name.strip()] = value.strip()
    return assignments


class SkillHardwareDeclarationTest(unittest.TestCase):
    def test_every_skill_touching_a_device_declares_it(self):
        undeclared = []
        for skill in sorted(SKILLS.iterdir()):
            manifest = skill / "SKILL.md"
            if not skill.is_dir() or not manifest.is_file():
                continue
            if "requires_hardware: true" in frontmatter(manifest):
                continue
            for source in skill.glob("run.*"):
                try:
                    body = source.read_text(encoding="utf-8", errors="replace").lower()
                except OSError:
                    continue
                if any(marker in body for marker in HARDWARE_MARKERS):
                    undeclared.append(f"{skill.name} ({source.name})")
                    break
        self.assertEqual(
            undeclared, [],
            "these skills reach for a device but do not declare requires_hardware",
        )

    def test_the_research_engine_declares_no_hardware(self):
        manifest = SKILLS / "research_agent" / "SKILL.md"
        self.assertNotIn("requires_hardware", frontmatter(manifest))

    def test_the_hardware_flag_is_configured_by_the_deploy_files(self):
        # The executor's behavior is covered by the Go tests; deployment files
        # must keep the off-board default and let /opt/nora/nora.env control it.
        example = (DEPLOY / "cloud.env.example").read_text(encoding="utf-8")
        self.assertEqual(env_example_assignments(example).get("NORA_HARDWARE"), "0")
        containerfile = (DEPLOY / "Containerfile").read_text(encoding="utf-8")
        self.assertRegex(
            containerfile,
            r"(?m)^(?:ENV[ \t]+)?[ \t]*NORA_HARDWARE=0[ \t]*\\?[ \t]*$",
        )
        for name in ("nora.service", "nora-research.service"):
            unit_env = dict(
                systemd_environment_entries((DEPLOY / name).read_text(encoding="utf-8"))
            )
            self.assertNotIn(
                "NORA_HARDWARE", unit_env,
                f"deploy/{name} should let /opt/nora/nora.env control NORA_HARDWARE",
            )


class ResearchEngineRunsAnywhereTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "monitors").mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def run_skill(self, payload, env=None):
        environment = os.environ.copy()
        environment.update(env or {})
        proc = subprocess.run(
            [str(SKILLS / "research_agent" / "run.sh")],
            input=json.dumps(payload).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=environment, timeout=60, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return json.loads(proc.stdout.decode("utf-8"))

    def test_it_runs_with_no_board_paths_present(self):
        result = self.run_skill({
            "mode": "self_test",
            "state_dir": str(self.root / "state"),
            "journal_dirs": str(self.root / "monitors"),
            "pack_dirs": str(self.root / "no-packs"),
        })
        self.assertTrue(result["installed"])
        self.assertIn("level_shift", result["checks"]["analyses"])

    def test_host_environment_supplies_the_defaults(self):
        environment = {
            "NORA_STATE_DIR": str(self.root / "env-state"),
            "NORA_JOURNAL_DIRS": str(self.root / "monitors"),
            "NORA_EVIDENCE_JOURNAL": str(self.root / "experiments.jsonl"),
        }
        result = self.run_skill(
            {"mode": "self_test", "pack_dirs": str(self.root / "none")},
            env=environment,
        )
        self.assertTrue(result["installed"])
        self.assertEqual(result["checks"]["journal_dirs"], [str(self.root / "monitors")])
        self.assertTrue((self.root / "env-state" / "research.db").exists())

        investigated = self.run_skill({
            "mode": "investigate",
            "subject": "board",
            "analysis": "coverage_gaps",
            "pack_dirs": [],
        }, env=environment)
        self.assertEqual(investigated["status"], "success", investigated)
        journal = self.root / "experiments.jsonl"
        self.assertTrue(journal.is_file())
        entries = [
            json.loads(line)
            for line in journal.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertTrue(entries)
        self.assertEqual(entries[0]["task_id"], "autonomous_research")
        self.assertIn("verdict", entries[0])

    def test_an_explicit_parameter_beats_the_environment(self):
        result = self.run_skill({
            "mode": "self_test",
            "state_dir": str(self.root / "explicit"),
            "journal_dirs": str(self.root / "monitors"),
            "pack_dirs": str(self.root / "none"),
        }, env={"NORA_STATE_DIR": str(self.root / "from-env")})
        self.assertTrue(result["installed"])
        self.assertTrue((self.root / "explicit" / "research.db").exists())
        self.assertFalse((self.root / "from-env").exists())

    def test_the_research_service_cli_state_dir_beats_the_env_file(self):
        env_state = self.root / "env-state"
        cli_state = self.root / "cli-state"
        environment = os.environ.copy()
        environment["NORA_STATE_DIR"] = str(env_state)
        proc = subprocess.run(
            [
                sys.executable,
                str(SKILLS / "research_agent" / "run.py"),
                "--mode=self_test",
                f"--state-dir={cli_state}",
                "--pack-dirs=",
            ],
            input=b"", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=environment, timeout=60, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        result = json.loads(proc.stdout.decode("utf-8"))
        self.assertTrue(result["installed"])
        self.assertTrue((cli_state / "research.db").exists())
        self.assertFalse(env_state.exists())


class DeploymentFilesTest(unittest.TestCase):
    def test_the_deployment_set_is_present(self):
        for name in ("README.md", "nora.service", "Containerfile", "cloud.env.example"):
            self.assertTrue((DEPLOY / name).is_file(), f"deploy/{name} is missing")

    def test_the_systemd_unit_runs_unprivileged(self):
        unit = (DEPLOY / "nora.service").read_text(encoding="utf-8")
        self.assertIn("User=nora", unit)
        self.assertIn("NoNewPrivileges=true", unit)
        self.assertIn("ProtectSystem=strict", unit)
        self.assertNotIn("User=root", unit)

    def test_the_container_carries_an_interpreter_for_the_skills(self):
        containerfile = (DEPLOY / "Containerfile").read_text(encoding="utf-8")
        # The executor is static, but the skills it runs are Python: a scratch
        # image would build and then fail on the first skill.
        self.assertNotIn("FROM scratch", containerfile)
        self.assertIn("python", containerfile.lower())
        self.assertIn("skills/research_agent", containerfile)

    def test_the_container_ships_program_yaml_and_supported_pinned_bases(self):
        containerfile = (DEPLOY / "Containerfile").read_text(encoding="utf-8")
        self.assertIn("COPY program.yaml /opt/nora/program.yaml", containerfile)
        self.assertRegex(
            containerfile,
            r"(?m)^[ \t]*NORA_STATE_DIR=/opt/nora/state[ \t]*\\?[ \t]*$",
        )
        self.assertNotIn("golang:1.21", containerfile)
        for line in containerfile.splitlines():
            if line.startswith("FROM "):
                self.assertIn("@sha256:", line, f"base image is not digest-pinned: {line}")

    def test_systemd_units_load_the_documented_env_file_and_writable_paths(self):
        example = env_example_assignments(
            (DEPLOY / "cloud.env.example").read_text(encoding="utf-8")
        )
        shared_env = {
            "NORA_STATE_DIR": example["NORA_STATE_DIR"],
            "NORA_JOURNAL_DIRS": example["NORA_JOURNAL_DIRS"],
            "NORA_EVIDENCE_JOURNAL": example["NORA_EVIDENCE_JOURNAL"],
        }
        self.assertEqual(shared_env, {
            "NORA_STATE_DIR": "/opt/nora/state",
            "NORA_JOURNAL_DIRS": "/opt/nora/monitors",
            "NORA_EVIDENCE_JOURNAL": "/opt/nora/state/experiments.jsonl",
        })
        for name in ("nora.service", "nora-research.service"):
            unit = (DEPLOY / name).read_text(encoding="utf-8")
            with self.subTest(unit=name):
                environment_files = [
                    line.split("=", 1)[1].strip()
                    for line in unit.splitlines()
                    if line.strip().startswith("EnvironmentFile=")
                ]
                self.assertEqual(environment_files, ["-/opt/nora/nora.env"])
                entries = systemd_environment_entries(unit)
                names = [key for key, _ in entries]
                self.assertEqual(
                    len(names), len(set(names)),
                    "duplicate Environment= assignment in unit",
                )
                self.assertEqual(dict(entries), shared_env)
                writable = []
                for line in unit.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("ReadWritePaths="):
                        writable.extend(stripped.split("=", 1)[1].split())
                self.assertIn("/opt/nora/state", writable)
                self.assertIn("/opt/nora/monitors", writable)
                self.assertNotIn("MemoryDenyWriteExecute=false", unit)
                self.assertIn("MemoryDenyWriteExecute=true", unit)
                self.assertIn("CapabilityBoundingSet=", unit)
                self.assertIn("SystemCallFilter=@system-service", unit)

        research = (DEPLOY / "nora-research.service").read_text(encoding="utf-8")
        exec_lines = [
            line.split("=", 1)[1].strip()
            for line in research.splitlines()
            if line.strip().startswith("ExecStart=")
        ]
        self.assertEqual(len(exec_lines), 1)
        tokens = shlex.split(exec_lines[0])
        state_args = [token for token in tokens if token.startswith("--state-dir=")]
        self.assertEqual(state_args, ["--state-dir=${NORA_STATE_DIR}/research"])
        state_template = state_args[0].split("=", 1)[1]
        expanded = state_template.replace("${NORA_STATE_DIR}", shared_env["NORA_STATE_DIR"])
        self.assertEqual(expanded, "/opt/nora/state/research")
        self.assertTrue(expanded.startswith(shared_env["NORA_STATE_DIR"].rstrip("/") + "/"))

    def test_the_executor_restarts_and_the_timer_replays_missed_runs(self):
        service = (DEPLOY / "nora.service").read_text(encoding="utf-8")
        timer = (DEPLOY / "nora-research.timer").read_text(encoding="utf-8")
        self.assertIn("Restart=always", service)
        self.assertIn("Persistent=true", timer)
        self.assertIn("RandomizedDelaySec=", timer)

    def test_documented_environment_variables_match_the_deploy_contract(self):
        # Executor behavior for these variables lives in the Go tests; this
        # test pins the deployment values and documentation instead of
        # matching Go source syntax.
        example = (DEPLOY / "cloud.env.example").read_text(encoding="utf-8")
        documented = env_example_assignments(example)
        self.assertEqual(documented, {
            "NORA_HARDWARE": "0",
            "NORA_STATE_DIR": "/opt/nora/state",
            "NORA_JOURNAL_DIRS": "/opt/nora/monitors",
            "NORA_EVIDENCE_JOURNAL": "/opt/nora/state/experiments.jsonl",
            "NORA_MCP_LISTEN": "127.0.0.1:9600",
            "NORA_FEDERATED_LISTEN": "127.0.0.1:9601",
        })
        self.assertRegex(example, r"(?m)^#\s*NORA_API_TOKEN=\s*$")


class CiWorkflowTest(unittest.TestCase):
    WORKFLOW = re.compile(r"uses:\s*([^\s#]+)")

    def test_pages_workflow_pins_actions_and_scopes_permissions(self):
        pages = (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
        actions = self.WORKFLOW.findall(pages)
        self.assertTrue(actions)
        for action in actions:
            self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")
        self.assertIn("cancel-in-progress: false", pages)
        self.assertIn("--require-hashes", pages)
        build, deploy = pages.split("  deploy:", 1)
        self.assertNotIn("pages: write", build)
        self.assertNotIn("id-token: write", build)
        self.assertIn("pages: write", deploy)
        self.assertIn("id-token: write", deploy)

    def test_ci_runs_python_tests_and_go_gates(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        actions = self.WORKFLOW.findall(ci)
        self.assertTrue(actions)
        for action in actions:
            self.assertRegex(action, r"^[^@]+@[0-9a-f]{40}$")
        self.assertIn('python-version: "3.13"', ci)
        self.assertIn("pytest", ci)
        self.assertIn("go test ./...", ci)
        self.assertIn("go vet ./...", ci)
        self.assertIn("go build", ci)
        self.assertIn("GOCACHE", ci)


@unittest.skipUnless(shutil.which("go"), "go toolchain not available")
class ExecutorBuildsForEveryHostTest(unittest.TestCase):
    def test_it_cross_builds_for_board_cloud_and_arm(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            gocache = temp_path / "gocache"
            gocache.mkdir()
            for arch in ("riscv64", "amd64", "arm64"):
                proc = subprocess.run(
                    ["go", "build", "-o", str(temp_path / f"nora-{arch}"), "main.go"],
                    cwd=str(ROOT),
                    env={
                        **os.environ,
                        "GOOS": "linux",
                        "GOARCH": arch,
                        "CGO_ENABLED": "0",
                        "GOCACHE": str(gocache),
                    },
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300, check=False,
                )
                self.assertEqual(
                    proc.returncode, 0,
                    f"linux/{arch} build failed: {proc.stderr.decode('utf-8', 'replace')}",
                )


if __name__ == "__main__":
    unittest.main()
