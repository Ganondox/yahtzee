#!/bin/bash
# Exercise batch activation and dispatch without a cluster or Conda install.
set -euo pipefail

repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
temporary_root="${TMPDIR:-/tmp}"
work="$(mktemp -d "$temporary_root/yahtzee-conda-test.XXXXXX")"
cleanup() {
    case "$work" in
        "$temporary_root"/yahtzee-conda-test.*) rm -rf -- "$work" ;;
        *) printf 'Unexpected test directory: %s\n' "$work" >&2; return 1 ;;
    esac
}
trap cleanup EXIT

export TEST_CONDA_BASE="$work/conda base"
export TEST_TRACE="$work/trace"
mkdir -p "$work/bin" "$TEST_CONDA_BASE/etc/profile.d" "$TEST_CONDA_BASE/envs/yahtzee/bin"

cat > "$work/bin/conda" <<'EOF'
#!/bin/bash
set -eu
[[ "$*" == 'info --base' ]]
printf '%s\n' "$TEST_CONDA_BASE"
EOF

cat > "$TEST_CONDA_BASE/etc/profile.d/conda.sh" <<'EOF'
conda() {
    [[ "$*" == 'activate yahtzee' ]] || return 1
    [[ ${TEST_ACTIVATE_FAIL:-0} == 0 ]] || return 19
    export PATH="$TEST_CONDA_BASE/envs/yahtzee/bin:$PATH"
    printf 'activated:yahtzee\n' >> "$TEST_TRACE"
}
EOF

cat > "$TEST_CONDA_BASE/envs/yahtzee/bin/python" <<'EOF'
#!/bin/bash
printf 'python:%s\n' "$*" >> "$TEST_TRACE"
EOF

cat > "$work/bin/python" <<'EOF'
#!/bin/bash
printf 'Wrong Python selected before activation\n' >&2
exit 99
EOF

cat > "$work/bin/srun" <<'EOF'
#!/bin/bash
printf 'srun:%s\n' "$*" >> "$TEST_TRACE"
"$@"
EOF
chmod +x "$work/bin/conda" "$work/bin/python" "$work/bin/srun" \
    "$TEST_CONDA_BASE/envs/yahtzee/bin/python"

export PATH="$work/bin:$PATH"
export SLURM_SUBMIT_DIR="$repository"
export SLURM_JOB_ID=123
export BASH_ENV=/dev/null
unset SLURM_ARRAY_TASK_ID CONDA_EXE

check_dispatch() {
    local expected="$1"
    shift
    : > "$TEST_TRACE"
    bash "$repository/scripts/tournament.sh" "$@"
    local trace
    trace="$(< "$TEST_TRACE")"
    [[ "$trace" == activated:yahtzee* ]]
    [[ "$trace" == *"srun:python -u scripts/tournament.py $expected"* ]]
    [[ "$trace" == *"python:-u scripts/tournament.py $expected"* ]]
}

# A shell with no CONDA_EXE can discover Conda on PATH.
check_dispatch 'run --output-dir results/slurm-123 --log-rounds --games 4' --games 4

# An initialized submission shell supplies CONDA_EXE automatically.
export CONDA_EXE="$work/bin/conda"
export SLURM_ARRAY_TASK_ID=2
check_dispatch 'array-worker manifest.json --log-rounds --task-id 2' manifest.json
unset SLURM_ARRAY_TASK_ID
check_dispatch 'array-merge manifest.json' --merge manifest.json

# A failed activation must never fall through to system Python or srun.
: > "$TEST_TRACE"
if TEST_ACTIVATE_FAIL=1 bash "$repository/scripts/tournament.sh" --games 4; then
    printf 'Batch script continued after failed activation\n' >&2
    exit 1
fi
[[ ! -s "$TEST_TRACE" ]]
printf 'PASS: named Conda activation, all three job modes, and activation failure\n'
