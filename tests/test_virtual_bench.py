from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "virtual_bench.py"


def load_bench():
    spec = importlib.util.spec_from_file_location("virtual_bench_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def make_script(path: Path, body: str) -> Path:
    path.mkdir()
    script = path / "run.sh"
    script.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    script.chmod(0o755)
    return script


def test_parse_skill_output_accepts_logs_before_json() -> None:
    bench = load_bench()
    assert bench.parse_skill_output('{"status": "success", "n": 1}') == {"status": "success", "n": 1}
    assert bench.parse_skill_output('warning: slow sensor\n{"status": "success", "n": 2}\n') == {
        "status": "success", "n": 2,
    }
    pretty = 'booting\n{\n  "status": "success",\n  "n": 3\n}\n'
    assert bench.parse_skill_output(pretty) == {"status": "success", "n": 3}
    with pytest.raises(ValueError):
        bench.parse_skill_output("no json here")


def test_run_skill_script_checks_returncode_stderr_and_timeout(tmp_path: Path) -> None:
    bench = load_bench()
    noisy = make_script(tmp_path / "noisy", "printf 'log line\\n'\nprintf '{\"status\":\"success\",\"value\":4}\\n'\n")
    assert bench.run_skill_script(noisy, {"target": 1}) == {"status": "success", "value": 4}

    failing = make_script(tmp_path / "failing", "echo 'boom detail' >&2\nexit 3\n")
    with pytest.raises(SystemExit) as failure:
        bench.run_skill_script(failing, {})
    assert "code 3" in str(failure.value)
    assert "boom detail" in str(failure.value)

    slow = make_script(tmp_path / "slow", "sleep 5\n")
    with pytest.raises(SystemExit) as timeout:
        bench.run_skill_script(slow, {}, timeout=0.2)
    assert "timed out" in str(timeout.value)
