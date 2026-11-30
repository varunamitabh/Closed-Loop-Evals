#!/usr/bin/env bash
# `make pull` on the HPC: download the vLLM models named in models.yaml into $HF_HOME.
#
# Needs internet, so run it on the login node, after `source scripts/hpc/env.sh`.
# If models.lock.json pins a revision, that exact commit is downloaded (D-037).
#
#     bash scripts/hpc/download_models.sh              # every role, about 80 GB
#     bash scripts/hpc/download_models.sh agent judge  # the agent model only, about 16 GB
#
# Phases 0 and 1 need the agent model alone; the large model is first used in Phase 2.
# Sizes: Qwen/Qwen3-8B about 16 GB, openai/gpt-oss-120b about 65 GB.
set -euo pipefail

: "${HF_HOME:?run 'source scripts/hpc/env.sh' first}"
: "${HARNESS_VLLM_ENV:?run 'source scripts/hpc/env.sh' first}"
cd "$(dirname "$0")/../.."

# One line per distinct vLLM model: "<repo id> <pinned revision or empty>"
models=$(uv run python - "$@" <<'PY'
import sys

from harness.config import load_lock, load_models

roles = load_models()
wanted = set(sys.argv[1:])
unknown = wanted - set(roles)
if unknown:
    sys.exit(f"unknown role(s): {sorted(unknown)}. models.yaml has: {sorted(roles)}")

lock = load_lock()
chosen = [c for role, c in roles.items() if c.provider == "vllm" and (not wanted or role in wanted)]
if not chosen:
    sys.exit("no vLLM models to download for those roles")
for name in dict.fromkeys(c.model for c in chosen):
    print(name, lock.get(name, {}).get("revision", ""))
PY
)

while read -r repo rev; do
  [ -z "$repo" ] && continue
  echo "Downloading ${repo}${rev:+ at ${rev:0:12}}"
  # gpt-oss also ships original/ and metal/ copies of its weights; vLLM uses neither.
  "${HARNESS_VLLM_ENV}/bin/hf" download "$repo" ${rev:+--revision "$rev"} \
    --exclude "original/*" --exclude "metal/*"
done <<<"$models"

echo
echo "Models are in ${HF_HOME}/hub"
du -sh "${HF_HOME}/hub"/models--* 2>/dev/null || true
