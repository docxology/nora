import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote, urlparse
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]

INLINE_LINK = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HTML_ATTR = re.compile(r'(?:href|src|srcset)="([^"]+)"')
REFERENCE_DEF = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)", re.M)
INLINE_CODE = re.compile(r"`[^`\n]*`")


def strip_code(text):
    """Drop fenced and inline code so examples are not checked as links."""
    kept = []
    fence = None
    for line in text.splitlines():
        stripped = line.strip()
        marker = re.match(r"^(`{3,}|~{3,})", stripped)
        if marker:
            char = marker.group(1)[0]
            if fence is None:
                fence = char
                continue
            if stripped.startswith(char * 3):
                fence = None
                continue
        if fence is None:
            kept.append(INLINE_CODE.sub("", line))
    return "\n".join(kept)


def link_targets(text):
    text = strip_code(text)
    for match in INLINE_LINK.finditer(text):
        raw = match.group(1).strip()
        if raw.startswith("<"):
            end = raw.find(">")
            if end != -1:
                yield raw[1:end]
            continue
        parts = raw.split()
        if parts:
            yield parts[0]
    yield from HTML_ATTR.findall(text)
    for match in REFERENCE_DEF.finditer(text):
        yield match.group(1).strip("<>")


def local_target(document, target):
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not parsed.path:
        return None
    path = unquote(parsed.path)
    if path.startswith("/"):
        return (ROOT / path.lstrip("/")).resolve()
    return (document.parent / path).resolve()


def markdown_documents():
    documents = list(ROOT.glob("*.md"))
    docs = ROOT / "docs"
    if docs.is_dir():
        documents.extend(docs.rglob("*.md"))
    deploy_readme = ROOT / "deploy" / "README.md"
    if deploy_readme.is_file():
        documents.append(deploy_readme)
    return sorted(set(documents))


class ResearchDocumentationTest(unittest.TestCase):
    def test_readme_names_the_board_and_a_first_run(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn('src="assets/readme/licheerv-nano.jpg"', readme)
        self.assertIn("**LicheeRV Nano (SG2002, 256 MB RAM)**", readme)
        self.assertIn("python3 examples/virtual_bench.py", readme)
        self.assertTrue((ROOT / "examples/virtual_bench.py").is_file())

    def test_all_repository_markdown_links_resolve(self):
        checked = 0
        for document in markdown_documents():
            text = document.read_text(encoding="utf-8")
            for target in link_targets(text):
                candidate = local_target(document, target)
                if candidate is None:
                    continue
                checked += 1
                with self.subTest(document=str(document.relative_to(ROOT)), target=target):
                    self.assertTrue(
                        candidate.exists(),
                        f"{document.relative_to(ROOT)} has a broken link: {target}",
                    )
        self.assertGreater(checked, 20)

    def test_readme_diagram_sources_are_valid_svgs(self):
        readme = ROOT / "README.md"
        svgs = [t for t in link_targets(readme.read_text(encoding="utf-8")) if t.endswith(".svg")]
        self.assertTrue(svgs)
        for target in svgs:
            candidate = local_target(readme, target)
            with self.subTest(target=target):
                root = ET.parse(candidate).getroot()
                self.assertIn("viewBox", root.attrib)
                self.assertIsNotNone(root.find("{http://www.w3.org/2000/svg}title"))

    def test_guide_example_runs_without_an_application(self):
        guide = (ROOT / "docs/proactive-agent/index.md").read_text()
        sample = re.search(r"python3 - <<'PY'\n(.*?)\nPY", guide, re.S).group(1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "monitors").mkdir()
            subprocess.run([sys.executable, "-c", sample.replace("/tmp/nora-demo", directory)],
                           check=True, timeout=15)
            params = {"mode": "cycle", "state_dir": str(root / "state"),
                      "journal_dirs": str(root / "monitors"), "pack_dirs": [],
                      "evidence_journal": str(root / "experiments.jsonl")}
            result = subprocess.run([sys.executable, str(ROOT / "skills/research_agent/run.py")],
                                    input=json.dumps(params), text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["packs"], [])
            self.assertTrue(any(f["analysis"] == "ceiling_saturation" and f["sample_size"] == 48
                                for f in payload["investigated"]), payload)

    def test_research_service_has_independent_schedule_and_process_limit(self):
        service = (ROOT / "deploy/nora-research.service").read_text()
        timer = (ROOT / "deploy/nora-research.timer").read_text()
        self.assertIn("Type=oneshot", service)
        self.assertIn("TimeoutStartSec=120", service)
        self.assertIn("KillMode=control-group", service)
        self.assertIn("--pack-dirs=/opt/nora/packs", service)
        self.assertIn("EnvironmentFile=-/opt/nora/nora.env", service)
        self.assertIn("ReadWritePaths=/opt/nora/state /opt/nora/monitors", service)
        self.assertIn("OnUnitInactiveSec=15min", timer)
        self.assertIn("Persistent=true", timer)
        self.assertIn("RandomizedDelaySec=", timer)
        for dependency in ("goidanich", "supabase", "telegram", "vineyard"):
            self.assertNotIn(dependency, service.lower())


if __name__ == "__main__":
    unittest.main()
