import asyncio
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("picoclaw_instruction_loading", ROOT / "pico/picoclaw.py")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules.setdefault("websockets", types.SimpleNamespace())
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


@contextmanager
def instruction_config(**settings):
    previous = {name: getattr(MODULE, name) for name in settings}
    try:
        for name, value in settings.items():
            setattr(MODULE, name, value)
        yield
    finally:
        for name, value in previous.items():
            setattr(MODULE, name, value)


class InstructionLoadingTest(unittest.TestCase):
    def test_complete_local_skill_catalogue(self):
        with instruction_config(SKILL_DIRS=[ROOT / "skills"]):
            skills = MODULE._list_local_skills()["skills"]
            index = MODULE._load_skill_index()
        self.assertGreater(len(index), 12000)
        for skill in skills:
            with self.subTest(skill=skill["name"]):
                self.assertIn(f'- {skill["name"]}:', index)
                self.assertIn(f'path={skill["path"]}', index)
        self.assertNotIn("[skills truncated]", index)

    def test_long_frontmatter_does_not_hide_body_or_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "long"
            skill.mkdir()
            (skill / "SKILL.md").write_text(
                "---\nname: long-metadata\n" + "# parameter detail\n" * 750
                + "command: ./native-helper\ninput_format: stdin\n---\nFull capability description.\n",
                encoding="utf-8",
            )
            with instruction_config(SKILL_DIRS=[root]):
                index = MODULE._load_skill_index()
                item = MODULE._list_local_skills()["skills"][0]
                self.assertEqual(MODULE._find_skill_dir("long-metadata"), skill)
            self.assertIn("Full capability description.", index)
            self.assertEqual(item["command"], "./native-helper")
            self.assertEqual(item["input_format"], "stdin")

    def test_full_runtime_contracts_and_catalogue_survive_outer_budget(self):
        names = ["AGENTS.md", "PICOCLAW_ORCHESTRATOR_PROMPT.md", "AGENT.md", "USER.md", "SOUL.md"]
        paths = [ROOT / name for name in names]
        with instruction_config(CONTRACT_PATHS=paths, SKILL_DIRS=[ROOT / "skills"],
                                _contract_candidates=lambda path: [path],
                                CONTEXT_MAX_CHARS=MODULE.CONTEXT_HARD_MAX_CHARS):
            context = MODULE._load_contract_context()
            index = MODULE._load_skill_index()
        self.assertGreater(len(context), 22000)
        self.assertLessEqual(len(context), MODULE.CONTEXT_HARD_MAX_CHARS)
        for path in paths:
            self.assertIn(path.read_text(encoding="utf-8"), context)
        self.assertIn(index, context)
        self.assertNotIn("[context truncated]", context)

    def test_small_explicit_budget_fails_instead_of_sending_partial_context(self):
        with instruction_config(SKILL_DIRS=[ROOT / "skills"]):
            with self.assertRaisesRegex(ValueError, "No partial context"):
                MODULE._load_skill_index(limit=100)
        with instruction_config(CONTRACT_PATHS=[ROOT / "AGENTS.md"], SKILL_DIRS=[],
                                _contract_candidates=lambda path: [path], CONTEXT_MAX_CHARS=100):
            with self.assertRaisesRegex(ValueError, "No partial context"):
                MODULE._load_contract_context()

    def test_oversized_file_is_rejected_without_unbounded_read(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "SKILL.md"
            path.write_text("x" * (MODULE.INSTRUCTION_MAX_CHARS + 1), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no partial instructions"):
                MODULE._read_instruction(path)
            self.assertEqual(MODULE._read_instruction(path.parent / "missing"), "")

    def test_skill_index_and_context_fit_exactly_or_fail_without_partial_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contract = root / "contract.md"
            contract.write_text("A complete sample contract.", encoding="utf-8")
            (root / "SKILL.md").write_text("---\nname: sample\n---\nA sample skill.\n", encoding="utf-8")
            with instruction_config(CONTRACT_PATHS=[contract], SKILL_DIRS=[root],
                                    CONTEXT_MAX_CHARS=MODULE.CONTEXT_HARD_MAX_CHARS):
                index = MODULE._load_skill_index()
                self.assertEqual(MODULE._load_skill_index(limit=len(index)), index)
                with self.assertRaises(MODULE.InstructionBudgetError) as index_error:
                    MODULE._load_skill_index(limit=len(index) - 1)
                with self.assertRaises(ValueError) as invalid_limit:
                    MODULE._load_skill_index(limit=0)
                self.assertNotIsInstance(invalid_limit.exception, MODULE.InstructionBudgetError)

                context = MODULE._load_contract_context()
                with instruction_config(CONTEXT_MAX_CHARS=len(context)):
                    self.assertEqual(MODULE._load_contract_context(), context)
                with instruction_config(CONTEXT_MAX_CHARS=len(context) - 1):
                    with self.assertRaises(MODULE.InstructionBudgetError) as context_error:
                        MODULE._load_contract_context()

            for label, error in (("skill index", index_error.exception),
                                 ("runtime context", context_error.exception)):
                with self.subTest(label=label):
                    self.assertIsInstance(error, ValueError)
                    response = MODULE._instruction_budget_response(error)
                    self.assertIn(label, response.text)
                    self.assertIn("No partial context", response.text)
                    self.assertIn("retry", response.text)
                    self.assertNotIn(directory, response.text)
                    self.assertIsNone(response.payload)

    def test_instruction_file_character_limit_rejects_only_overflow(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "SKILL.md"
            content = "é" * (MODULE.INSTRUCTION_MAX_CHARS - 1) + "!"
            path.write_text(content, encoding="utf-8")
            self.assertEqual(MODULE._read_instruction(path), content)
            path.write_text(content + "x", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "no partial instructions") as error:
                MODULE._read_instruction(path)
            self.assertIsInstance(error.exception, MODULE.InstructionBudgetError)
            self.assertEqual(MODULE._read_instruction(path.parent / "missing"), "")

    def test_ordinary_ask_reports_oversized_contract_before_gateway_access(self):
        with tempfile.TemporaryDirectory() as directory:
            contract = Path(directory) / "oversized-contract.md"
            contract.write_text("x" * (MODULE.INSTRUCTION_MAX_CHARS + 1), encoding="utf-8")
            # Audit hooks are permanent, so isolate the network guard in a child interpreter.
            result = subprocess.run(
                [sys.executable, "-c", """
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import runpy
import sys

def block_gateway_access(event, args):
    if event in ("socket.getaddrinfo", "socket.connect", "subprocess.Popen"):
        raise SystemExit(f"Unexpected gateway access: {event}")

sys.addaudithook(block_gateway_access)
fixture = runpy.run_path(sys.argv[1])
contract = Path(sys.argv[2])
with fixture["instruction_config"](
    CONTRACT_PATHS=[contract], SKILL_DIRS=[], GOIDANICH_REPO_PATH=contract.parent,
    DEBUG_CONTEXT_PATH=contract.parent / "prompt.md",
):
    response = asyncio.run(fixture["MODULE"].PicoclawAgent(token="").ask("Hello"))
print(json.dumps(asdict(response)))
""", __file__, str(contract)],
                capture_output=True, text=True, timeout=5, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            response = json.loads(result.stdout)
            self.assertIn("Instruction file exceeds", response["text"])
            self.assertIn("no partial instructions", response["text"])
            self.assertNotIn(directory, response["text"])
            self.assertNotIn(contract.name, response["text"])
            self.assertEqual(response["tool_calls"], [])
            self.assertIsNone(response["payload"])

    def test_direct_asks_return_the_same_path_free_instruction_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            responses = []
            with instruction_config(SKILL_DIRS=[root], GOIDANICH_REPO_PATH=root):
                for skill, question in (
                    ("vineyard-model-explainer", "Què és la podridura negra?"),
                    ("daily-vineyard-briefing", "Show vineyard plots"),
                ):
                    with self.subTest(skill=skill):
                        location = root / skill
                        location.mkdir()
                        (location / "SKILL.md").write_text(
                            "x" * (MODULE.INSTRUCTION_MAX_CHARS + 1), encoding="utf-8",
                        )
                        response = asyncio.run(MODULE.PicoclawAgent().ask(question))
                        self.assertIn(str(MODULE.INSTRUCTION_MAX_CHARS), response.text)
                        self.assertIn("Split", response.text)
                        self.assertIn("no partial instructions", response.text)
                        self.assertNotIn(directory, response.text)
                        self.assertNotIn("SKILL.md", response.text)
                        self.assertEqual(response.tool_calls, [])
                        self.assertIsNone(response.payload)
                        responses.append(response.text)
            self.assertEqual(responses[0], responses[1])

    def test_at_limit_direct_ask_retains_ordinary_missing_command_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "daily-vineyard-briefing"
            skill.mkdir()
            header = "---\ncommand: ./nonexistent\n---\n"
            (skill / "SKILL.md").write_text(
                header.ljust(MODULE.INSTRUCTION_MAX_CHARS, "x"), encoding="utf-8",
            )
            with instruction_config(SKILL_DIRS=[root], GOIDANICH_REPO_PATH=root):
                response = asyncio.run(MODULE.PicoclawAgent().ask("Show vineyard plots"))
        self.assertIn("skill command missing", response.text)
        self.assertEqual(response.payload["error"], "skill command missing")
        self.assertEqual([call.name for call in response.tool_calls], ["daily-vineyard-briefing"])

    def test_catalogue_includes_root_skill_and_duplicate_names_at_distinct_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            child = root / "nested"
            child.mkdir()
            for location in (root, child):
                (location / "SKILL.md").write_text("---\nname: shared\n---\nCapability.\n", encoding="utf-8")
            with instruction_config(SKILL_DIRS=[root, root]):
                index = MODULE._load_skill_index()
            self.assertEqual(index.count("- shared:"), 2)
            self.assertIn(f"path={root}", index)
            self.assertIn(f"path={child}", index)

    def test_symlinked_discovery_roots_do_not_repeat_the_same_skill(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "skills"
            skill = root / "one"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("---\nname: one\n---\nCapability.\n", encoding="utf-8")
            alias = Path(directory) / "alias"
            alias.symlink_to(root, target_is_directory=True)
            with instruction_config(SKILL_DIRS=[root, alias]):
                self.assertEqual(MODULE._load_skill_index().count("- one:"), 1)
                self.assertEqual(len(MODULE._list_local_skills()["skills"]), 1)


class InstructionChatTest(unittest.TestCase):
    def test_retry_rechecks_instruction_budget_before_reconnecting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contract = root / "private-contract.md"
            contract.write_text("Initial contract.", encoding="utf-8")
            attempts = []
            sent = []

            class Session:
                async def send(self, raw):
                    sent.append(json.loads(raw)["payload"]["content"])
                    contract.write_text("x" * (MODULE.INSTRUCTION_MAX_CHARS + 1), encoding="utf-8")
                    raise ConnectionResetError("disconnected")

            class Agent(MODULE.PicoclawAgent):
                async def _ensure_connected(self):
                    attempts.append("connect")
                    self._ws = Session()

            errors = types.SimpleNamespace(ConnectionClosed=ConnectionError, ConnectionClosedError=ConnectionError)
            with instruction_config(CONTRACT_PATHS=[contract], SKILL_DIRS=[], GOIDANICH_REPO_PATH=root,
                                    DEBUG_CONTEXT_PATH=root / "prompt.md",
                                    websockets=types.SimpleNamespace(exceptions=errors)):
                response = asyncio.run(Agent(token="").ask("Hello"))
            self.assertEqual(attempts, ["connect"])
            self.assertEqual(len(sent), 1)
            self.assertIn("Initial contract.", sent[0])
            self.assertIn("no partial instructions", response.text)
            self.assertNotIn(contract.name, response.text)
            self.assertNotIn(directory, response.text)
            self.assertEqual(response.tool_calls, [])
            self.assertIsNone(response.payload)

    def test_late_instruction_failure_closes_interrupted_chat_without_sending_tool_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "SKILL.md"
            skill.write_text("---\nname: sample\n---\nSample.", encoding="utf-8")
            sent = []

            class Session:
                closed = False

                async def send(self, raw):
                    sent.append(raw)
                    skill.write_text("x" * (MODULE.INSTRUCTION_MAX_CHARS + 1), encoding="utf-8")

                async def __aiter__(self):
                    yield json.dumps({"type": "message.create", "payload": {
                        "content": "🔧 `list_skills`\n```\n{}\n```",
                    }})

                async def close(self):
                    self.closed = True

            agent = MODULE.PicoclawAgent(token="")
            agent._ws = session = Session()
            with instruction_config(CONTRACT_PATHS=[], SKILL_DIRS=[root], GOIDANICH_REPO_PATH=root,
                                    DEBUG_CONTEXT_PATH=root / "prompt.md"):
                response = asyncio.run(agent.ask("Hello"))
            self.assertTrue(session.closed)
            self.assertIsNone(agent._ws)
            self.assertEqual(len(sent), 1)
            self.assertIn("no partial instructions", response.text)
            self.assertNotIn(skill.name, response.text)
            self.assertNotIn(directory, response.text)
            self.assertEqual(response.tool_calls, [])
            self.assertIsNone(response.payload)


if __name__ == "__main__":
    unittest.main()
