#!/usr/bin/env bash
# `make pull` on the HPC: download every vLLM model named in models.yaml into $HF_HOME.
#
# Needs internet, so run it on the login node, after `source scripts/hpc/env.sh`.
# If models.lock.json pins a revision, that exact commit is downloaded (D-037).
# Sizes: Qwen/Qwen3-8B about 16 GB, openai/gpt-oss-120b about 65 GB.
set -euo pipefail

: "${HF_HOME:?run 'source scripts/hpc/env.sh' first}"
: "${VLLM_ENV:?run 'source scripts/hpc/env.sh' first}"
cd "$(dirname "$0")/../.."

# One line per distinct vLLM model: "<repo id> <pinned revision or empty>"
models=$(uv run python - <<'PY'
from harness.config import load_lock, load_models

lock = load_lock()
for name in dict.fromkeys(c.model for c in load_models().values() if c.provider == "vllm"):
    print(name, lock.get(name, {}).get("revision", ""))
PY
)

while read -r repo rev; do
  [ -z "$repo" ] && continue
  echo "Downloading ${repo}${rev:+ at ${rev:0:12}}"
  # gpt-oss also ships original/ and metal/ copies of its weights; vLLM uses neither.
  "${VLLM_ENV}/bin/hf" download "$repo" ${rev:+--revision "$rev"} \
    --exclude "original/*" --exclude "metal/*"
done <<<"$models"

echo
echo "Models are in ${HF_HOME}/hub"
du -sh "${HF_HOME}/hub"/models--* 2>/dev/null || true
