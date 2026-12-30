#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

# WPPConnect Server 2.x requires Node 22.22.2.
# Adjust this path if Node is installed elsewhere.
export PATH="${HOME}/.nvm/versions/node/v22.22.2/bin:${PATH}"

exec node node_modules/@wppconnect/server-cli/bin/wppserver.js \
  --host 127.0.0.1 \
  --port 21465