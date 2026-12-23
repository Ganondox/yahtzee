"""Check automatic merge submission without requiring a Slurm cluster."""

import contextlib
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


REPOSITORY = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("run_tournament", REPOSITORY / "scripts/run_tournament.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name) / "tournament"
        self.repository = Path(self.temp.name) / "checkout"
        (self.repository / "scripts").mkdir(parents=True)
        (self.repository / "scripts/tournament.sh").touch()

    def invoke(self, *args, responses=("123\n", "124\n")):
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()
        effects = [
            item if isinstance(item, Exception) else subprocess.CompletedProcess([], 0, stdout=item)
            for item in responses
        ]
        responses_iter = iter(effects)

        def submit_response(*args, **kwargs):
            # Slurm opens stdout/stderr before the batch script can create directories.
            self.assertTrue((self.repository / "results/slurm").is_dir())
            self.assertFalse((self.repository / "slurm").exists())
            response = next(responses_iter)
            if isinstance(response, Exception):
                raise response
            return response

        with (
            patch.object(sys, "argv", ["run_tournament.py", *map(str, args)]),
            patch.object(launcher, "__file__", str(self.repository / "scripts/run_tournament.py")),
            patch.object(launcher.subprocess, "run", side_effect=submit_response) as self.run,
            contextlib.redirect_stdout(self.stdout),
            contextlib.redirect_stderr(self.stderr),
        ):
            launcher.main()

    def new_plan(self, *args, **kwargs):
        self.invoke(
            "--agents", "random", "solver", "--games", "20", "--seed", "42",
            "--tasks", "4", "--max-parallel", "2", "--output-dir", self.output,
            *args, **kwargs,
        )

    def test_merge_depends_on_whole_array_and_shares_site_options(self):
        self.new_plan("--account", "research", "--partition", "batch", "--print-rounds")
        array, merge = [call.args[0] for call in self.run.call_args_list]
        self.assertIn("--array=0-3%2", array)
        self.assertIn("--output=results/slurm/slurm-%A_%a.out", array)
        self.assertIn("--error=results/slurm/slurm-%A_%a.out", array)
        self.assertIn("--print-rounds", array)
        self.assertIn("--dependency=afterok:123", merge)
        self.assertIn("--kill-on-invalid-dep=yes", merge)
        self.assertIn("--output=results/slurm/slurm-merge-%j.out", merge)
        self.assertIn("--error=results/slurm/slurm-merge-%j.out", merge)
        self.assertEqual(merge[-3:], ["scripts/tournament.sh", "--merge", str(self.output / "manifest.json")])
        self.assertFalse(any(arg.startswith("--array=") for arg in merge))
        self.assertNotIn("--print-rounds", merge)
        for call in self.run.call_args_list:
            self.assertIn("--parsable", call.args[0])
            self.assertIn("--account=research", call.args[0])
            self.assertIn("--partition=batch", call.args[0])
            self.assertEqual(call.kwargs["cwd"], self.repository)
        self.assertIn("Submitted merge job 124", self.stdout.getvalue())

    def test_dry_run_previews_both_jobs_without_submitting(self):
        self.new_plan("--dry-run")
        self.run.assert_not_called()
        self.assertTrue((self.output / "manifest.json").is_file())
        self.assertIn("--dependency=afterok:<array-job-id>", self.stdout.getvalue())

    def test_failed_array_submission_does_not_submit_merge(self):
        with self.assertRaises(SystemExit) as error:
            self.new_plan(responses=(subprocess.CalledProcessError(7, ["sbatch"]),))
        self.assertEqual(error.exception.code, 7)
        self.assertEqual(self.run.call_count, 1)
        self.assertIn("Retry with --manifest", self.stderr.getvalue())

    def test_failed_merge_submission_preserves_array_and_prints_recovery(self):
        with self.assertRaises(SystemExit):
            self.new_plan(responses=("123\n", subprocess.CalledProcessError(1, ["sbatch"])))
        self.assertEqual(self.run.call_count, 2)
        message = self.stderr.getvalue()
        self.assertIn("Array job 123 was submitted", message)
        self.assertIn("--dependency=afterok:123", message)
        self.assertIn("retry only the merge submission", message)

    def test_missing_sbatch_does_not_submit_merge(self):
        with self.assertRaises(SystemExit):
            self.new_plan(responses=(FileNotFoundError("sbatch"),))
        self.assertEqual(self.run.call_count, 1)
        self.assertIn("Could not run sbatch", self.stderr.getvalue())

    def test_invalid_job_id_does_not_submit_merge(self):
        with self.assertRaises(SystemExit):
            self.new_plan(responses=("unexpected output\n",))
        self.assertEqual(self.run.call_count, 1)
        self.assertIn("Check squeue before retrying", self.stderr.getvalue())

    def test_parsable_cluster_suffix_is_not_part_of_dependency(self):
        self.new_plan(responses=("123;cluster\n", "124;cluster\n"))
        self.assertIn("--dependency=afterok:123", self.run.call_args.args[0])

    def test_saved_manifest_resubmission_also_schedules_merge(self):
        self.new_plan("--dry-run")
        self.invoke("--manifest", self.output / "manifest.json")
        self.assertEqual(self.run.call_count, 2)
        self.assertIn("--dependency=afterok:123", self.run.call_args.args[0])

    def test_new_agent_is_accepted_in_launcher_manifest(self):
        self.invoke(
            "--agents", "random-greedy", "random", "--games", "4", "--seed", "42",
            "--tasks", "2", "--dry-run", "--output-dir", self.output,
        )
        plan = launcher.ArrayPlan.read(self.output / "manifest.json", launcher.AGENT_NAMES)
        self.assertEqual(plan.names, ("random-greedy", "random"))
        self.assertEqual(plan.tasks, 2)
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
