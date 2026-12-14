#!/usr/bin/env bash
# Ready-to-source environment helper for running Claude Code against
# DeepSeek-V4.1-Flash-1214 (`deepseek-flash` on official Anthropic-compatible endpoint).
#
# Usage:
#   export DEEPSEEK_API_KEY="sk-..."
#   source configs/claude-code-env.sh
#   claude

if [ -z "${DEEPSEEK_API_KEY:-}" ]; then
  echo "[warn] DEEPSEEK_API_KEY is not set. Export it before launching claude." >&2
fi

export ANTHROPIC_BASE_URL="https://api.deepseek.com/anthropic"
export ANTHROPIC_AUTH_TOKEN="${DEEPSEEK_API_KEY:-}"
export ANTHROPIC_MODEL="deepseek-flash"
export ANTHROPIC_SMALL_FAST_MODEL="deepseek-flash"
export API_TIMEOUT_MS="600000"
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1"

echo "[ok] Claude Code routed to DeepSeek-V4.1-Flash-1214 (model=${ANTHROPIC_MODEL}, endpoint=${ANTHROPIC_BASE_URL})"
