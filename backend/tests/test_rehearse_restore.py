import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "rehearse_restore", ROOT / "scripts" / "rehearse_restore.py"
)
assert SPEC and SPEC.loader
rehearse_restore = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = rehearse_restore
SPEC.loader.exec_module(rehearse_restore)


def test_run_streams_binary_stdin_and_captures_output(tmp_path):
    archive = tmp_path / "archive.pgdump"
    archive.write_bytes(b"PGDMP" + bytes(range(64)))
    with archive.open("rb") as handle:
        result = rehearse_restore.run(
            [sys.executable, "-c", "import sys; print(len(sys.stdin.buffer.read()))"],
            stdin=handle,
            timeout=30,
        )
    assert result.stdout.strip() == "69"


def test_run_keeps_text_mode_for_normal_commands():
    result = rehearse_restore.run([sys.executable, "-c", "print('ok')"])
    assert result.stdout.strip() == "ok"
    assert isinstance(result.stdout, str)
