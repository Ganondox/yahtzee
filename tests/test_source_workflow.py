"""Exercise the source packages and CLI without installed dependencies."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPOSITORY = Path(__file__).resolve().parent.parent
CLI = REPOSITORY / "scripts/tournament.py"


class SourceWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)

    def run_cli(self, *args):
        result = subprocess.run(
            [sys.executable, "-S", str(CLI), *map(str, args)],
            cwd=self.work, check=True, capture_output=True, text=True,
        )
        return result.stdout

    def test_engine_and_agent_imports_do_not_load_tournament_or_solver_data(self):
        environment = {**os.environ, "PYTHONPATH": str(REPOSITORY / "src")}
        subprocess.run(
            [sys.executable, "-S", "-c", "\n".join([
                "import sys",
                "import engine.dice, engine.iterators, engine.payoffs",
                "assert 'agents' not in sys.modules",
                "assert 'tournament' not in sys.modules",
                "from agents import AGENT_NAMES, DEFAULT_AGENT_NAMES, RandomGreedyAgent, RandomLegalAgent, SolverAgent",
                "assert AGENT_NAMES == ('random', 'solver', 'random-greedy')",
                "assert DEFAULT_AGENT_NAMES == ('random', 'solver')",
                "assert 'agents.game_player' not in sys.modules",
                "assert 'tournament' not in sys.modules",
                "from tournament import play_match",
                "assert callable(play_match)",
            ])],
            cwd=self.work, env=environment, check=True,
        )

    def test_solver_match_preserves_results_from_before_package_split(self):
        output = self.run_cli("--agents", "random", "solver", "--games", "1", "--seed", "42")
        self.assertIn("seat 0 (random): 21", output)
        self.assertIn("seat 1 (solver): 208", output)
        self.assertIn("Winner: seat 1 (solver)", output)

    def test_array_workers_and_merge_match_single_process_results(self):
        single = self.work / "single"
        array = self.work / "array"
        roster = ("--agents", "random", "random-greedy", "--games", "4", "--seed", "42")
        self.run_cli("run", *roster, "--log-rounds", "--output-dir", single)
        self.run_cli("array-plan", *roster, "--tasks", "2", "--output-dir", array)
        manifest = array / "manifest.json"
        for task in range(2):
            self.run_cli("array-worker", manifest, "--task-id", task, "--log-rounds")
        self.run_cli("array-merge", manifest)

        def records(directory, name):
            return [json.loads(line) for line in (directory / name).read_text().splitlines()]

        self.assertEqual(records(single, "matches.jsonl"), records(array, "matches.jsonl"))
        self.assertEqual((single / "standings.csv").read_text(), (array / "standings.csv").read_text())
        single_rounds = records(single, "rounds.jsonl")
        array_rounds = records(array, "rounds.jsonl")
        self.assertEqual(len(array_rounds), 52)
        key = lambda record: (record["match_id"], record["round"])
        self.assertEqual(sorted(single_rounds, key=key), sorted(array_rounds, key=key))

    def test_random_greedy_series_is_reproducible_and_uses_the_new_policy(self):
        args = ("--agents", "random-greedy", "random", "--games", "2", "--seed", "42")
        self.assertEqual(self.run_cli(*args), self.run_cli(*args))

        # A solver fallback must never handle the new name in series mode.
        environment = {**os.environ, "PYTHONPATH": str(REPOSITORY / "src")}
        subprocess.run(
            [sys.executable, "-S", "-c", "\n".join([
                "import sys",
                "from unittest.mock import patch",
                "from tournament.__main__ import main",
                "sys.argv = ['tournament.py', '--agents', 'random-greedy', 'random', '--seed', '42']",
                "with patch('tournament.__main__.SolverAgent', side_effect=AssertionError('unexpected solver')):",
                "    main()",
            ])],
            cwd=self.work, env=environment, check=True, capture_output=True, text=True,
        )


if __name__ == "__main__":
    unittest.main()
