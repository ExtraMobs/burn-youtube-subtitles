import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from src.main import _burn_parser, _inspect_parser, _setup_pot_parser
from src.progress import ProgressReporter


class ProgressReporterTests(unittest.TestCase):
    def test_disabled_reporter_writes_nothing(self) -> None:
        buf = io.StringIO()
        reporter = ProgressReporter(enabled=False)
        with redirect_stdout(buf):
            reporter.stage("parsing", "Analisando")
            reporter.progress("rendering", 5, 10)
            reporter.done(Path("out.mp4"))
            reporter.error("boom")
        self.assertEqual(buf.getvalue(), "")

    def test_enabled_reporter_emits_valid_json_lines(self) -> None:
        buf = io.StringIO()
        reporter = ProgressReporter(enabled=True)
        with redirect_stdout(buf):
            reporter.stage("parsing", "Analisando")
            reporter.temp_file(Path("a.tmp.mp4"))
            reporter.progress("rendering", 3, 10)
            reporter.done(Path("out.mp4"), "Pronto")
            reporter.error("Falhou")

        lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
        self.assertEqual(lines[0], {"type": "stage", "stage": "parsing", "message": "Analisando"})
        self.assertEqual(lines[1], {"type": "temp_file", "path": "a.tmp.mp4"})
        self.assertEqual(
            lines[2],
            {"type": "progress", "stage": "rendering", "current": 3, "total": 10, "percent": 30.0},
        )
        self.assertEqual(
            lines[3],
            {"type": "done", "message": "Pronto", "output": "out.mp4"},
        )
        self.assertEqual(lines[4], {"type": "error", "message": "Falhou"})

    def test_cli_parsers_accept_json_progress_flag(self) -> None:
        burn_args = _burn_parser().parse_args(["--video", "in.mp4", "--captions", "c.vtt", "--json-progress"])
        self.assertTrue(burn_args.json_progress)

        inspect_args = _inspect_parser().parse_args(["https://youtu.be/abc", "--language", "pt-BR", "--json-progress"])
        self.assertTrue(inspect_args.json_progress)

        pot_args = _setup_pot_parser().parse_args(["--json-progress"])
        self.assertTrue(pot_args.json_progress)


if __name__ == "__main__":
    unittest.main()
