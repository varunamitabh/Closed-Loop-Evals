#!/usr/bin/env bash
# Install Ollama into your home folder on the HPC. No admin rights needed (D-030).
#
# Run it once, on a node that can reach the internet (usually the login node):
#     bash scripts/hpc/install_ollama.sh
#
# Settings (optional, as environment variables):
#     OLLAMA_PREFIX   where to install          default: $HOME/.local/ollama
#     OLLAMA_VERSION  which release to install  default: 0.40.16, the version the laptop ran
set -euo pipefail

PREFIX="${OLLAMA_PREFIX:-$HOME/.local/ollama}"
VERSION="${OLLAMA_VERSION:-0.40.16}"

case "$(uname -m)" in
  x86_64) ARCH=amd64 ;;
  aarch64 | arm64) ARCH=arm64 ;;
  *) echo "Unsupported CPU type: $(uname -m)" >&2; exit 1 ;;
esac

if ! command -v zstd >/dev/null 2>&1; then
  echo "zstd is needed to unpack Ollama. Try 'module load zstd', or ask your admins." >&2
  exit 1
fi

URL="https://ollama.com/download/ollama-linux-${ARCH}.tar.zst?version=${VERSION}"
echo "Installing Ollama ${VERSION} (${ARCH}) into ${PREFIX}"
mkdir -p "${PREFIX}"
curl -fsSL "${URL}" | zstd -d | tar -xf - -C "${PREFIX}"

echo
echo "Installed: ${PREFIX}/bin/ollama"
echo "Add this line to your ~/.bashrc so the 'ollama' command is found:"
echo "    export PATH=\"${PREFIX}/bin:\$PATH\""
