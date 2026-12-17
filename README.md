# Yahtzee tournaments

This project starts from the installed `yahtzee-solve` 0.0.1 package by David
Merrell. Its [upstream repository](https://github.com/dpmerrell/yahtzee) and
original license are credited in this project.

The source is split into three packages:

- `src/engine`: shared dice operations, state iterators, and scoring rules.
- `src/agents`: `agents.py` defines the random and solver agents. The solver,
  player policy, value-generation tool, and precomputed game state values
  live here too.
- `src/tournament`: match execution, observations, action validation,
  scheduling, standings, array workers, and result merging.

Interactive play is out of scope. Agents use the shared engine rules, and
the tournament runs games between those agents.

## Run from source

Use Python 3.12. Create a virtual environment on the machine where you will
run the project. On a Linux cluster, load the site's Python 3.12 module first
if required.

```bash
python3.12 -m venv .venv
.venv/bin/python scripts/tournament.py --help
```

On Windows, use `python -m venv .venv` with Python 3.12 on PATH and run the
corresponding commands using `.venv\Scripts\python.exe`.

The scripts load code and precomputed game state values directly from this
checkout. No package installation or third-party runtime dependencies are
needed. An older installed copy of Yahtzee will not override the checkout.
Package installation remains optional; `requirements.txt` supplies setuptools
for that build workflow.

## Play an automated match

Run a match or a series from the repository directory.

On Linux or macOS:

```bash
.venv/bin/python scripts/tournament.py --agents random solver --games 3 --seed 42
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts/tournament.py --agents random solver --games 3 --seed 42
```

The command prints each seat's final score and the winner or tied seats.
Omit `--games` to play one game. For multiple games, the command also prints
wins and total points by seat, plus the number of tied games. Agent names
are in seat order. Repeat the command with the same seed to reproduce the series.

Add `--print-rounds` to see each completed round in the terminal. Add
`--round-log rounds.jsonl` to save one JSON record per round. Use either option
or both. Use a new filename for each run.

```powershell
.\.venv\Scripts\python.exe scripts/tournament.py --agents random solver --games 3 --seed 42 --print-rounds --round-log rounds.jsonl
```

Each record includes the game and round numbers, plus the category, points,
and running total for each seat. Logs appear after all agents finish the round.

## Run a round-robin tournament

Add `run` to play `--games` games per pair. The scheduler alternates seats
within each pair. Each position in `--agents` is a separate entrant, so
`--agents random random solver` with `--games 4` plays 12 games across three
pairings.

```powershell
.\.venv\Scripts\python.exe scripts/tournament.py run --agents random solver --games 4 --seed 42 --output-dir results/smoke
```

On Linux or macOS, use `.venv/bin/python` in the same command. Choose a new
output directory for each run. The default is `results/tournament`.

- `matches.jsonl` is written as games finish and includes match IDs, seat
  assignments, seeds, scores, and winners or ties.
- `standings.csv` contains each entrant's games, wins, ties, losses, and average
  score, sorted by wins and then average score.

The tournament prints its seed. Repeat the roster, game count, and seed with
a new output directory to reproduce the run. Use `--print-rounds` to see
rounds in the terminal or `--round-log results/smoke/rounds.jsonl` to save
round details with match IDs.

### Python API

```python
from agents import RandomLegalAgent, SolverAgent
from tournament import play_match

result = play_match([RandomLegalAgent(seed=1), SolverAgent()], seed=42)
print([card.total for card in result.scorecards])
print(result.winners)  # Zero-based seat indices, including any ties.
```

For direct API imports, put the checkout's `src` directory on `PYTHONPATH`
or install the optional package. The scripts configure their own import path.

The match runner plays one round per scoring category. Each agent rolls five dice,
can reroll up to twice, and fills one unused category per round. To add an
agent, implement `choose_action(observation)` and return an entry from
`observation.legal_actions`. A scoring action is an index into `CATEGORIES`.
A reroll action is a tuple of six counts, one for each die face.

For each opponent, `observation.opponents` gives their zero-based seat number
and a read-only `scorecard`. The card's `scores` tuple follows `CATEGORIES`
and `total` gives the running score. An unfilled category is `None`, and a
category filled for zero points is `0`. All rolls in a round use the same
scorecards from the end of the previous round. Current-round scores become
visible after every player finishes the round.

## Run games on a remote Slurm cluster

Run these commands after signing in to the cluster's login node. Use a
checkout that contains both the `run` command and `scripts/tournament.sh`.
You can clone the branch after pushing it to GitHub or transfer the source
to the cluster directly. Compute nodes have no internet access. Prepare
the Conda environment on the login node before submitting. Keep the checkout
and environment on a filesystem shared with the compute nodes. The batch
script runs the prepared environment's Python by its absolute path.

### 1. Prepare Conda on the login node

From the repository root, load your site's Conda module if required. Use a
shared Conda installation. Run this once from the cluster checkout to save
the absolute paths in your cluster account's `~/.bashrc`:

```bash
if conda_base="$(conda info --base)"; then
    printf '\n# Yahtzee Slurm environment\nexport YAHTZEE_CONDA_SH=%q\nexport YAHTZEE_CONDA_PREFIX=%q\n' \
        "$conda_base/etc/profile.d/conda.sh" "$PWD/.conda-env" >> "$HOME/.bashrc"
    source "$HOME/.bashrc"
fi
```

Then create the Python environment on the login node:

```bash
source "$YAHTZEE_CONDA_SH"
conda create --yes --prefix "$YAHTZEE_CONDA_PREFIX" python=3.12
conda activate "$YAHTZEE_CONDA_PREFIX"
python scripts/tournament.py run --help
conda deactivate
```

Slurm passes these exported values from your submission shell to the script.
If your login shell doesn't load `~/.bashrc`, source it before submitting or
configure your login profile to load it. The environment prefix must be
readable from the compute node. Jobs only require `YAHTZEE_CONDA_PREFIX`;
they do not source the Conda shell script or activate Conda.
Source changes take effect on the next run; no reinstall is needed. Keep the
checkout unchanged while jobs from that checkout are running.

### Submit from an existing tmux pane

Use a tmux pane on the cluster's login node where `sbatch` is available.
In Bash or Zsh, set the prefix explicitly from the repository root:

```bash
export YAHTZEE_CONDA_PREFIX="$PWD/.conda-env"
command -v sbatch
command -v srun
"$YAHTZEE_CONDA_PREFIX/bin/python" --version
```

Python must report 3.12 or newer. You can then run the submission commands
below in the same pane. There is no need to activate Conda or start another
shell. If `sbatch` is missing, load your site's Slurm module or restore the
site environment in that pane before submitting. Existing tmux panes may
have environment settings from before your Conda changes.

### 2. Submit a four-game smoke test

From the repository root on the cluster:

```bash
sbatch scripts/tournament.sh --agents random solver --games 4 --seed 42 --print-rounds
```

If required by your site, place `--account=YOUR_ACCOUNT` and
`--partition=YOUR_PARTITION` before the script filename. The script uses one
node, one task, 1024 MB per CPU, and a one-hour time limit. Arguments after the
script filename go to the tournament command. Omit `--print-rounds` to keep
only match summaries in the Slurm log. Round data is saved to
`results/slurm-<job-id>/rounds.jsonl` either way.

### 3. Monitor and check results

Replace `12345` with the job ID printed by `sbatch`:

```bash
squeue -j 12345
tail -f slurm-12345.out
sacct -j 12345 --format=JobID,State,ExitCode,Elapsed,MaxRSS
wc -l results/slurm-12345/matches.jsonl
wc -l results/slurm-12345/rounds.jsonl
cat results/slurm-12345/standings.csv
```

Check the result files once the job finishes. Expect four match records,
52 round records, and two entrants with four games each. For a larger single-job run, increase
`--games` after checking elapsed time and memory on the smoke test. The
script defaults to a separate output directory for each Slurm job.

Every batch job logs its compute hostname, Python executable, and Python
version before running the tournament or merge. Jobs stop immediately if
that interpreter is older than Python 3.12. Check the top of the Slurm log
to verify the compute node is using the expected shared environment.

### Split a larger tournament across a Slurm array

Prepare the environment on the login node as above. The Python
launcher writes the plan to a new shared output directory and submits an
array plus a merge job to Slurm. This example schedules 20 games for the random-versus-solver pairing
and splits them across four array jobs:

```bash
python_path="$YAHTZEE_CONDA_PREFIX/bin/python"

"$python_path" scripts/run_tournament.py \
    --agents random solver --games 20 --seed 42 --tasks 4 \
    --max-parallel 2 --output-dir results/array-42
```

The launcher defaults to one array job. `--tasks 4` sets the array size
to four, and `--arrays 6` overrides it to six if both flags are present.
Each array job requests one Slurm task. The launcher saves the chosen size
in the manifest and uses it to build the `sbatch` range. With 20 games and
four array jobs, each job runs five games. `--max-parallel 2` allows up to
two jobs to run concurrently. Choose at most one array job per match.

Omit `--output-dir` to create a timestamped directory under `results/`.
Use `--dry-run` to save the manifest and preview both submissions without
calling Slurm. To submit a saved plan, including after a failed
submission, run:

```bash
"$python_path" scripts/run_tournament.py --manifest results/array-42/manifest.json --max-parallel 2
```

Pass `--account` or `--partition` if your cluster requires them. Both jobs
use those settings. The launcher prints the array and merge job IDs and
returns immediately; you can disconnect while Slurm runs them.

Each task saves its results and round data in `results/array-42/shards/`.
Use `--print-rounds` to send rounds to the Slurm console logs as well.

The merge job runs automatically after every array task succeeds, using a
Slurm `afterok` dependency on the whole array. Its log is
`slurm-merge-<job-id>.out`. If a task fails, Slurm cancels the dependent merge
job. If only merge submission fails, the launcher prints a command to retry
that submission without resubmitting the array.

The merge checks that every match ID occurs exactly once, belongs to its
assigned task, and has the expected seeds and seat assignments. It writes
`matches.jsonl`, `standings.csv`, and a combined `rounds.jsonl` in the
manifest directory. The round file is grouped by task and includes the match
ID, round number, category, points, and running total for each seat. If
a task fails, rerun the launcher with `--manifest` as above to submit a new
array and merge job. Completed tasks with round logs are skipped.

To check the process without Slurm, generate a small plan with `--dry-run`,
use `python scripts/tournament.py array-worker MANIFEST --task-id N --log-rounds`
for each task ID, then run `python scripts/tournament.py array-merge MANIFEST`.
