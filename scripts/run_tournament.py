"""Plan a Yahtzee tournament and submit it from the Slurm login node."""

import argparse
import shlex
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from secrets import randbits

from yahtzee_tournament.agents import AGENT_NAMES
from yahtzee_tournament.array import ArrayPlan


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agents", nargs="+", choices=AGENT_NAMES, help="Default: random solver.")
    parser.add_argument("--games", type=int, help="Games per pairing (default: 1).")
    parser.add_argument("--seed", type=int, help="Tournament seed (default: randomly generated).")
    parser.add_argument("--tasks", type=int, help="Array size (default: 1).")
    parser.add_argument("--arrays", type=int, help="Override the array size set by --tasks.")
    parser.add_argument("--max-parallel", type=int, help="Limit how many array jobs run at once.")
    parser.add_argument("--account", help="Slurm account.")
    parser.add_argument("--partition", help="Slurm partition.")
    parser.add_argument("--print-rounds", action="store_true", help="Also print rounds to Slurm logs.")
    parser.add_argument("--dry-run", action="store_true", help="Save the plan and print sbatch without submitting.")
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument("--output-dir", type=Path, help="New results directory (default: timestamped).")
    destination.add_argument("--manifest", type=Path, help="Submit a previously saved manifest.")
    args = parser.parse_args()

    for option in ("tasks", "arrays", "max_parallel"):
        value = getattr(args, option)
        if value is not None and value < 1:
            parser.error(f"--{option.replace('_', '-')} must be at least 1")
    if args.manifest is not None and any(
        value is not None for value in (args.agents, args.games, args.seed, args.tasks, args.arrays)
    ):
        parser.error("--manifest already defines the agents, games, seed, and array size")

    repository = Path(__file__).resolve().parent.parent
    job_script = repository / "scripts" / "tournament.sh"
    if not job_script.is_file():
        parser.error(f"Missing Slurm job script: {job_script}")

    try:
        if args.manifest is None:
            names = tuple(args.agents) if args.agents is not None else AGENT_NAMES
            games = args.games if args.games is not None else 1
            seed = args.seed if args.seed is not None else randbits(64)
            tasks = args.arrays if args.arrays is not None else (args.tasks or 1)
            plan = ArrayPlan.create(names, games, seed, tasks)
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%fZ")
            output = args.output_dir or repository / "results" / f"array-{stamp}"
            manifest = plan.write(output.resolve())
        else:
            manifest = args.manifest.resolve()
            plan = ArrayPlan.read(manifest, AGENT_NAMES)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    array = f"0-{plan.tasks - 1}"
    if args.max_parallel is not None:
        array += f"%{args.max_parallel}"
    command = ["sbatch", f"--array={array}", "--output=slurm-%A_%a.out"]
    if args.account is not None:
        command.append(f"--account={args.account}")
    if args.partition is not None:
        command.append(f"--partition={args.partition}")
    command.extend(["scripts/tournament.sh", str(manifest)])
    if args.print_rounds:
        command.append("--print-rounds")

    print(f"Manifest: {manifest}", flush=True)
    print(f"Seed {plan.seed}, {len(plan.schedule)} matches, {plan.tasks} array jobs", flush=True)
    print(shlex.join(command), flush=True)
    if args.dry_run:
        return

    try:
        subprocess.run(command, cwd=repository, check=True)
    except OSError as exc:
        parser.exit(1, f"Could not run sbatch: {exc}\nRetry with --manifest {shlex.quote(str(manifest))}\n")
    except subprocess.CalledProcessError as exc:
        parser.exit(exc.returncode, f"sbatch failed. Retry with --manifest {shlex.quote(str(manifest))}\n")


if __name__ == "__main__":
    main()
