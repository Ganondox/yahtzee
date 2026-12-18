#!/bin/bash

#SBATCH --time=01:00:00
#SBATCH --ntasks=1
#SBATCH --nodes=1
#SBATCH --mem-per-cpu=1024M
#SBATCH -J "yahtzee-tournament"
#SBATCH --output=results/slurm/slurm-%j.out
#SBATCH --error=results/slurm/slurm-%j.out

set -eo pipefail

cd "${SLURM_SUBMIT_DIR:?Submit this script with sbatch from the repository root.}"
output_dir="results/slurm-${SLURM_JOB_ID:?Slurm job ID is missing.}"

# CONDA_EXE is set by Conda itself in an initialized submission shell.
conda_base="$("${CONDA_EXE:-conda}" info --base)"
source "$conda_base/etc/profile.d/conda.sh"
conda activate yahtzee
set -u

python -u -c '
import socket
import sys

print("Host:", socket.gethostname(), flush=True)
print("Python executable:", sys.executable, flush=True)
print("Python version:", sys.version.split()[0], flush=True)
if sys.version_info < (3, 12):
    sys.exit("Python 3.12+ is required in the yahtzee Conda environment.")
'

if [[ ${1:-} == --merge ]]; then
    shift
    manifest="${1:?Pass the array-plan manifest path after --merge.}"
    shift
    exec srun python -u scripts/tournament.py array-merge "$manifest" "$@"
fi

if [[ -n ${SLURM_ARRAY_TASK_ID:-} ]]; then
    manifest="${1:?Pass the array-plan manifest path after the script filename.}"
    shift
    exec srun python -u scripts/tournament.py array-worker "$manifest" --log-rounds "$@" \
        --task-id "$SLURM_ARRAY_TASK_ID"
fi

exec srun python -u scripts/tournament.py run --output-dir "$output_dir" --log-rounds "$@"
