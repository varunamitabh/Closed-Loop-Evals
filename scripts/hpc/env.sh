# Environment for a GPU node. Keeps every large file (Python, packages, model weights and
# every cache) under one large-storage folder, BIG, instead of the home folder, which on
# shared clusters is usually small (D-030). The repo itself can live anywhere.
#
# BIG comes from the environment or from scripts/hpc/site.env, a private file that git
# ignores. Create it once, from the repo root:
#     cp scripts/hpc/site.env.example scripts/hpc/site.env    # then set BIG in it
#
# Then add one line to ~/.bashrc, with your repo's location:
#     source /path/to/repo/scripts/hpc/env.sh

# site.env is gitignored, so it does not arrive with a clone: every checkout needs it once.
_harness_dir="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
_harness_site="$_harness_dir/site.env"
if [ -z "${BIG:-}" ] && [ -f "$_harness_site" ]; then
  # shellcheck disable=SC1090
  . "$_harness_site"
fi

if [ -z "${BIG:-}" ]; then
  echo "env.sh: BIG is not set, so nothing was configured: no uv, no vLLM, no model cache." >&2
  echo "env.sh: this file is gitignored, so a fresh checkout needs it once. Run:" >&2
  echo "    echo 'BIG=/your/large/storage' > $_harness_site" >&2
  echo "env.sh: then open a new shell, or run: source $_harness_dir/env.sh" >&2
  unset _harness_dir _harness_site
else
  unset _harness_dir _harness_site
  export BIG
  if [ ! -d "$BIG" ]; then
    echo "env.sh: BIG is $BIG, which does not exist, so downloads and caches would fail." >&2
    echo "env.sh: create that folder, or fix BIG in scripts/hpc/site.env." >&2
  fi

  # uv: the tool, its Python builds and its download cache
  export UV_INSTALL_DIR="$BIG/uv-bin"
  export UV_PYTHON_INSTALL_DIR="$BIG/uv-python"
  export UV_CACHE_DIR="$BIG/.cache/uv"

  # Model weights from Hugging Face (free, no account needed for these models)
  export HF_HOME="$BIG/hf"

  # vLLM: its own Python environment and its compile caches. Not named VLLM_ENV: vLLM reads
  # every VLLM_* variable as one of its own and warns about the ones it does not know.
  export HARNESS_VLLM_ENV="$BIG/vllm-env"
  export VLLM_CACHE_ROOT="$BIG/.cache/vllm"
  export TRITON_CACHE_DIR="$BIG/.cache/triton"
  export TORCHINDUCTOR_CACHE_DIR="$BIG/.cache/torchinductor"
  export FLASHINFER_WORKSPACE_BASE="$BIG/.cache"
  export XDG_CACHE_HOME="$BIG/.cache"   # anything else that follows the standard cache path

  # No usage reporting from vLLM or Hugging Face
  export VLLM_NO_USAGE_STATS=1
  export DO_NOT_TRACK=1
  export HF_HUB_DISABLE_TELEMETRY=1

  export PATH="$UV_INSTALL_DIR:$PATH"
fi
