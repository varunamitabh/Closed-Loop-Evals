# Start an Ollama server on this HPC node's GPU and point the harness at it (D-030, D-031).
#
# SOURCE it from the repo root, in the shell you will run `make` from:
#     source scripts/hpc/ollama_up.sh
# It must be sourced, not run with bash, so the exports below reach your shell.
#
# What it does:
#   1. picks a free port (on a shared node, someone else may already use 11434)
#   2. starts `ollama serve` in the background, bound to 127.0.0.1 only
#   3. waits until the server answers
#   4. exports HARNESS_OLLAMA_URL (read by the harness) and OLLAMA_HOST (read by the
#      `ollama` command, so `make pull` talks to this server)
#
# Settings (optional, set before sourcing):
#     OLLAMA_MODELS        where model files live   default: $HOME/.ollama/models
#                          (point it at scratch or project space if your home quota is small)
#     HARNESS_OLLAMA_PORT  force a port             default: first free port from 11434
#     OLLAMA_NUM_PARALLEL  requests served at once  default: 1 (the harness is sequential)
#
# Stop the server with:  kill "$HARNESS_OLLAMA_PID"

if [ -n "${BASH_SOURCE[0]:-}" ] && [ "${BASH_SOURCE[0]}" = "$0" ]; then
  echo "Source this script instead: source scripts/hpc/ollama_up.sh" >&2
  exit 1
fi

_ollama_up() {
  if ! command -v ollama >/dev/null 2>&1; then
    echo "ollama is not on PATH. Run scripts/hpc/install_ollama.sh and add it to PATH." >&2
    return 1
  fi
  if ! command -v nvidia-smi >/dev/null 2>&1 || ! nvidia-smi -L >/dev/null 2>&1; then
    echo "No GPU visible on $(hostname). Start this on the GPU node, not the login node." >&2
    echo "(Pulling a model is fine without a GPU; running experiments is not.)" >&2
  fi

  export OLLAMA_MODELS="${OLLAMA_MODELS:-$HOME/.ollama/models}"
  export OLLAMA_NUM_PARALLEL="${OLLAMA_NUM_PARALLEL:-1}"
  mkdir -p "$OLLAMA_MODELS" runs

  local port="${HARNESS_OLLAMA_PORT:-}"
  if [ -z "$port" ]; then
    port=$(python3 - <<'PY'
import socket
for p in range(11434, 11534):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", p))
        except OSError:
            continue
        print(p)
        break
PY
)
  fi
  if [ -z "$port" ]; then
    echo "No free port found between 11434 and 11533." >&2
    return 1
  fi

  export OLLAMA_HOST="127.0.0.1:${port}"
  export HARNESS_OLLAMA_URL="http://127.0.0.1:${port}"
  local log="runs/ollama_server_$(hostname)_${port}.log"

  nohup ollama serve >"$log" 2>&1 &
  export HARNESS_OLLAMA_PID=$!

  local i
  for i in $(seq 1 60); do
    if curl -fs "${HARNESS_OLLAMA_URL}/api/version" >/dev/null 2>&1; then
      echo "Ollama $(ollama --version 2>/dev/null | awk '{print $NF}') is up on $(hostname)"
      echo "  HARNESS_OLLAMA_URL=${HARNESS_OLLAMA_URL}"
      echo "  OLLAMA_MODELS=${OLLAMA_MODELS}"
      echo "  pid ${HARNESS_OLLAMA_PID}, log ${log}"
      sleep 2  # GPU discovery is logged just after the server starts answering
      echo "  GPU Ollama found (should say NVIDIA B200 and library=CUDA):"
      if grep -q "inference compute" "$log"; then
        grep "inference compute" "$log" | sed -E 's/.*(library=[^ ]+).*(description="[^"]+").*(total="[^"]+").*/    \1 \2 \3/'
      else
        echo "    none logged yet; check ${log}. If it never appears, Ollama is on the CPU."
      fi
      return 0
    fi
    sleep 1
  done
  echo "Ollama did not answer within 60 s. Last lines of ${log}:" >&2
  tail -n 20 "$log" >&2
  return 1
}

_ollama_up
