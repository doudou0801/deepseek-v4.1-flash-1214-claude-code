# DeepSeek-V4.1-Flash-1214 (`deepseek-4.1-flash-1214`) — Claude Code, OpenCode & Cline Config + Parallel Tool-Calling Probe

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

Drop-in configuration templates, a zero-dependency **parallel tool-calling verification probe** (`verify_parallel_tools.py`), and an **OpenCode `2.5.1` compatibility shim** (`scripts/opencode-v2-compat-shim.mjs`) for running **`deepseek-ai/DeepSeek-V4.1-Flash-1214`** (`deepseek-4.1-flash-1214` / official API alias `deepseek-flash`) inside **Claude Code**, **OpenCode**, and **Cline CLI**.

---

## 1. Benchmark Overview (`DeepSeek-V4.1-Flash-1214`)

Released under the **MIT License** on December 14, 2026 (`deepseek-ai/DeepSeek-V4.1-Flash-1214`, with the official `deepseek-flash` endpoint upgraded in-place at unchanged pricing), the `1214` checkpoint delivers major gains on **Claude Code harness** agentic benchmarks and multimodal UI grounding:

| Benchmark | `V4.1-Flash-1017` (Prev) | **`V4.1-Flash-1214` (New)** | `GPT-6.2-Sol` | `Claude Opus 5.5` | Notes |
| --- | --- | --- | --- | --- | --- |
| **SWE-sweep** | `4.9` | **`13.1`** | `11.6` | `10.1` | Evaluated in Claude Code harness |
| **Terminal-Bench 4.1** | `39.2` | **`61.1`** | `61.5` | — | Near-parity with frontier reasoning tier |
| **Terminal-Bench Science 0.1** | `11.3` | **`46.5`** | — | — | `+35.2` pt jump over `1017` |
| **THU-ResearchMath** | `42.7` | **`65.7`** | — | — | `+23.0` pt jump |
| **OSWorld V2.1** (Computer Use) | — | **`83.3`** | `75.5` | — | Native `image-text-to-text` UI grounding |

### Key Implementation Notes
1. **Parallel Tool Calling**: `1214` routinely emits **5–8 parallel read/search tool calls in Turn 1**, reducing multi-file inspection latency by ~40%.
2. **Self-Hosted Gateway Protocol Adapter**: If you self-host `DeepSeek-V4.1-Flash-1214` behind an Anthropic `Messages API` or OpenAI `Responses API` translation proxy, do not rely solely on `chat_template.jinja` for multi-turn vision + thinking + mid-turn system messages; use official `encoding/encoding.py` or `deepseek-ai/deepseek-recipe`.

---

## 2. Quick Start

### A. Route Claude Code to `DeepSeek-V4.1-Flash-1214` (`deepseek-flash`)

```bash
export DEEPSEEK_API_KEY="sk-your-deepseek-key"
source configs/claude-code-env.sh
claude
```

### B. Configure OpenCode (`opencode.json`)

```bash
cp configs/opencode.json ./opencode.json
export DEEPSEEK_API_KEY="sk-your-deepseek-key"
opencode
```

### C. Verify Parallel Tool-Calling Fan-Out (`verify_parallel_tools.py`)

```bash
# Offline payload check (no API key needed)
python3 verify_parallel_tools.py --dry-run

# Live probe against official API
export DEEPSEEK_API_KEY="sk-..."
python3 verify_parallel_tools.py
```

---

## 3. Fix Cline CLI `3.0.76` + OpenCode `2.5.1` (`10000ms` Startup Timeout & `401`)

Use [`scripts/opencode-v2-compat-shim.mjs`](./scripts/opencode-v2-compat-shim.mjs) to bridge the renamed `server listening on ...` banner and mandatory HTTP Basic Auth (`opencode:<password>`) without downgrading OpenCode or modifying `node_modules`:

```bash
mkdir -p ~/.local/opencode-shim
cp scripts/opencode-v2-compat-shim.mjs ~/.local/opencode-shim/opencode
chmod +x ~/.local/opencode-shim/opencode

PATH="$HOME/.local/opencode-shim:$PATH" \
  cline --auto-approve --provider=opencode --model=deepseek-v4.1-flash "hi"
```

## License

MIT © 2026
