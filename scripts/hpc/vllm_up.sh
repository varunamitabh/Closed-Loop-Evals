# Start the vLLM servers on this node's B200 and point the harness at them (D-033 to D-038).
#
# SOURCE it from the repo root on the GPU node, in the shell you will run `make` from:
#     source scripts/hpc/vllm_up.sh          # agent and large model (all phases)
#     source scripts/hpc/vllm_up.sh agent    # agent only (enough for Phase 0 and 1)
# It must be sourced, not run with bash, so the exports reach your shell.
#
# What it does, per server:
#   1. finds the model's downloaded snapshot (the pinned commit if models.lock.json has one)
#   2. starts `vllm serve` on a free port, bound to 127.0.0.1 only, logging to runs/
#   3. waits until it answers (loading takes a few minutes)
# Then it exports HARNESS_AGENT_URL and HARNESS_LARGE_URL, which models.yaml reads.
#
# GPU memory: the agent server takes 30% of the B200 and the large one 55% (D-035).
# Override with HARNESS_AGENT_GPU_FRACTION and HARNESS_LARGE_GPU_FRACTION.
#
# The agent server runs with VLLM_BATCH_INVARIANT=1, so a request's output does not depend
# on what else is in the batch (D-036). Check it with `make determinism`.
#
# Stop both servers with:  vllm_down

if [ -n "${BASH_SOURCE[0]:-}" ] && [ "${BASH_SOURCE[0]}" = "$0" ]; then
  echo "Source this script instead: source scripts/hpc/vllm_up.sh" >&2
  exit 1
fi

vllm_down() {
  local pid
  for pid in ${HARNESS_AGENT_PID:-} ${HARNESS_LARGE_PID:-}; do
    kill "$pid" 2>/dev/null && echo "stopped vLLM server $pid"
  done
  unset HARNESS_AGENT_PID HARNESS_LARGE_PID HARNESS_AGENT_URL HARNESS_LARGE_URL
}

_free_port() {
  python3 - "$1" <<'PY'
import socket, sys
for p in range(int(sys.argv[1]), int(sys.argv[1]) + 200):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", p))
        except OSError:
            continue
        print(p)
        break
PY
}

# Prints the local snapshot folder for a model, at its pinned revision if there is one.
_snapshot() {
  HF_HUB_OFFLINE=1 "$HARNESS_VLLM_ENV/bin/python" - "$1" "$2" <<'PY'
import sys
from huggingface_hub import snapshot_download
repo, rev = sys.argv[1], sys.argv[2] or None
print(snapshot_download(repo, revision=rev, local_files_only=True))
PY
}

_cfg() { uv run --quiet python -m harness.config "$1"; }

_pinned() {
  uv run --quiet python -c \
    "from harness.config import load_lock; print(load_lock().get('$1', {}).get('revision', ''))"
}

# _serve ROLE START_PORT GPU_FRACTION INVARIANT(1 or empty) EXTRA_ARGS... ; sets _URL, _PID
_serve() {
  local role="$1" start="$2" fraction="$3" invariant="$4"
  shift 4
  local model ctx seqs rev path port log
  model=$(_cfg "$role.model") || return 1
  ctx=$(_cfg "$role.num_ctx") || return 1
  seqs=$(_cfg "$role.concurrency") || return 1
  rev=$(_pinned "$model") || return 1
  if ! path=$(_snapshot "$model" "$rev" 2>/dev/null); then
    echo "$model is not downloaded${rev:+ at ${rev:0:12}}. On the login node: make pull" >&2
    return 1
  fi
  port=$(_free_port "$start")
  log="runs/vllm_${role}_$(hostname)_${port}.log"

  echo "Starting $role: $model ($(basename "$path" | cut -c1-12)) on port $port," \
    "${fraction} of GPU memory${invariant:+, batch-invariant}"
  nohup env ${invariant:+VLLM_BATCH_INVARIANT=1} "$HARNESS_VLLM_ENV/bin/vllm" serve "$path" \
    --served-model-name "$model" \
    --host 127.0.0.1 --port "$port" \
    --max-model-len "$ctx" \
    --max-num-seqs "$seqs" \
    --gpu-memory-utilization "$fraction" \
    --generation-config vllm \
    "$@" >"$log" 2>&1 &
  _PID=$!
  _URL="http://127.0.0.1:${port}/v1"

  local i
  for i in $(seq 1 240); do  # up to 20 minutes
    if curl -fs "${_URL}/models" >/dev/null 2>&1; then
      echo "  ready at ${_URL} (pid ${_PID}, log ${log})"
      return 0
    fi
    if ! kill -0 "$_PID" 2>/dev/null; then
      echo "  vLLM exited during startup. Last lines of ${log}:" >&2
      tail -n 30 "$log" >&2
      return 1
    fi
    sleep 5
  done
  echo "  not ready after 20 minutes; see ${log}" >&2
  kill "$_PID" 2>/dev/null
  return 1
}

_vllm_up() {
  local which="${1:-all}"
  if [ -z "${HARNESS_VLLM_ENV:-}" ] || [ ! -x "$HARNESS_VLLM_ENV/bin/vllm" ]; then
    echo "vLLM is not installed. Run: source scripts/hpc/env.sh; bash scripts/hpc/install_vllm.sh" >&2
    return 1
  fi
  if ! nvidia-smi -L >/dev/null 2>&1; then
    echo "No GPU visible on $(hostname). Start this on the GPU node." >&2
    return 1
  fi
  mkdir -p runs
  vllm_down >/dev/null 2>&1

  _serve agent 8000 "${HARNESS_AGENT_GPU_FRACTION:-0.30}" 1 \
    --enable-auto-tool-choice --tool-call-parser hermes || return 1
  export HARNESS_AGENT_PID=$_PID HARNESS_AGENT_URL=$_URL

  if [ "$which" = "all" ]; then
    _serve large 8100 "${HARNESS_LARGE_GPU_FRACTION:-0.55}" "" \
      --enable-auto-tool-choice --tool-call-parser openai || return 1
    export HARNESS_LARGE_PID=$_PID HARNESS_LARGE_URL=$_URL
  fi

  echo
  echo "GPU: $(nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader)"
  echo "HARNESS_AGENT_URL=${HARNESS_AGENT_URL}"
  [ -n "${HARNESS_LARGE_URL:-}" ] && echo "HARNESS_LARGE_URL=${HARNESS_LARGE_URL}"
  echo "Stop with: vllm_down"
}

_vllm_up "$@"
