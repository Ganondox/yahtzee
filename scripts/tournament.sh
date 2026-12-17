#!/bin/bash

#SBATCH --time=01:00:00
#SBATCH --ntasks=1
#SBATCH --nodes=1
#SBATCH --mem-per-cpu=1024M
#SBATCH -J "yahtzee-tournament"
#SBATCH --output=slurm-%j.out

set -eo pipefail

cd "${SLURM_SUBMIT_DIR:?Submit this script with sbatch from the repository root.}"
output_dir="results/slurm-${SLURM_JOB_ID:?Slurm job ID is missing.}"

conda_sh="${YAHTZEE_CONDA_SH:?Set YAHTZEE_CONDA_SH to the shared Conda shell script before submitting.}"
conda_prefix="${YAHTZEE_CONDA_PREFIX:?Set YAHTZEE_CONDA_PREFIX to the prepared Conda environment before submitting.}"
source "$conda_sh"
conda activate "$conda_prefix"

set -u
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
