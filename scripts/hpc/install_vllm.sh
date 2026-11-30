#!/usr/bin/env bash
# Install vLLM into its own Python environment under /orange (D-033). Free and open source.
#
# Run once, on a node with internet access (usually the login node), after
# `source scripts/hpc/env.sh`:
#     bash scripts/hpc/install_vllm.sh
#
# vLLM lives apart from the project's .venv because it brings PyTorch and CUDA libraries
# (about 10 GB); the harness itself only talks to it over HTTP.
#
# Optional: VLLM_VERSION (default 0.34.0, released 2026-11-16).
set -euo pipefail

: "${HARNESS_VLLM_ENV:?run 'source scripts/hpc/env.sh' first}"
VERSION="${VLLM_VERSION:-0.34.0}"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. Run: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  exit 1
fi

echo "Installing vLLM ${VERSION} into ${HARNESS_VLLM_ENV}"
uv venv --python 3.12 "${HARNESS_VLLM_ENV}"
uv pip install --python "${HARNESS_VLLM_ENV}/bin/python" "vllm==${VERSION}"

echo
"${HARNESS_VLLM_ENV}/bin/python" -c "import vllm, torch; print('vllm', vllm.__version__, '| torch', torch.__version__, '| CUDA build', torch.version.cuda)"
