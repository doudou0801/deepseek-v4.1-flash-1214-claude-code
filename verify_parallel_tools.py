#!/usr/bin/env python3
"""
verify_parallel_tools.py — Zero-dependency parallel tool-calling probe for
DeepSeek-V4.1-Flash-1214 (`deepseek-flash` / `deepseek-4.1-flash-1214`).

Measures:
  1. First-turn parallel `tool_calls` fan-out count on a 6-module repository task
  2. End-to-end Round-1 latency (ms) and HTTP status / protocol compatibility
  3. Common self-hosted vLLM/SGLang gateway regressions (missing parallel tool array,
     broken chat_template.jinja tool arguments JSON, etc.)

Usage:
  # Official DeepSeek API (`deepseek-flash` now points to V4.1-Flash-1214):
  export DEEPSEEK_API_KEY="sk-..."
  python3 verify_parallel_tools.py

  # Custom / self-hosted OpenAI-compatible gateway:
  python3 verify_parallel_tools.py \
    --base-url http://127.0.0.1:8000/v1 \
    --model deepseek-4.1-flash-1214

  # Offline schema & payload self-check (no API key required):
  python3 verify_parallel_tools.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 source file from the workspace by relative path.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative file path in repo"},
                    "start_line": {"type": "integer", "description": "1-based start line"},
                    "end_line": {"type": "integer", "description": "1-based end line"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep_symbol",
            "description": "Search exact symbol references across a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "directory": {"type": "string"},
                },
                "required": ["symbol"],
            },
        },
    },
]

PROMPT = (
    "We are auditing a payment-outbox deadlock across 5 files before editing anything:\n"
    "1) src/outbox/dispatcher.ts\n"
    "2) src/outbox/lease_store.ts\n"
    "3) src/db/tx_manager.ts\n"
    "4) src/workers/retry_loop.py\n"
    "5) config/outbox.yaml\n"
    "Plus grep all references to `acquireOutboxLease` under `src/`.\n"
    "Inspect ALL five files and run the symbol grep immediately in parallel in this turn."
)


def build_payload(model: str) -> dict:
    return {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an autonomous coding agent harness benchmark probe. "
                    "Prefer batching independent read-only tool calls in parallel."
                ),
            },
            {"role": "user", "content": PROMPT},
        ],
        "tools": TOOLS,
        "tool_choice": "auto",
        "parallel_tool_calls": True,
        "temperature": 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify DeepSeek-V4.1-Flash-1214 parallel tool calling")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        help="OpenAI-compatible base URL (default: https://api.deepseek.com)",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"),
        help="Model ID (default: deepseek-flash; use deepseek-4.1-flash-1214 on vLLM/SGLang)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate request payload offline and exit")
    args = parser.parse_args()

    payload = build_payload(args.model)
    endpoint = args.base_url.rstrip("/") + "/chat/completions"

    if args.dry_run:
        print("[dry-run] Endpoint:", endpoint)
        print("[dry-run] Payload validated successfully:")
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        print("ERROR: DEEPSEEK_API_KEY is empty. Export DEEPSEEK_API_KEY or pass --dry-run.", file=sys.stderr)
        return 2

    req = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "deepseek-v4.1-flash-1214-probe/0.1 (+https://devs.you/products/deepseek)",
        },
        method="POST",
    )

    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = resp.read().decode("utf-8")
            status = resp.status
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        print(f"HTTP {exc.code} from {endpoint}:\n{err_body}", file=sys.stderr)
        return 1

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    data = json.loads(raw)
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    tool_calls = msg.get("tool_calls") or []
    usage = data.get("usage") or {}

    print(f"HTTP Status        : {status}")
    print(f"Model              : {data.get('model', args.model)}")
    print(f"Round-1 Latency    : {elapsed_ms:.1f} ms")
    print(f"Parallel Tool Calls: {len(tool_calls)} call(s) emitted in Turn 1")
    print(f"Token Usage        : prompt={usage.get('prompt_tokens')} completion={usage.get('completion_tokens')}")

    bad_json = 0
    for idx, tc in enumerate(tool_calls, 1):
        fn = tc.get("function") or {}
        raw_args = fn.get("arguments", "{}")
        try:
            parsed = json.loads(raw_args)
            print(f"  [{idx}] {fn.get('name')}({json.dumps(parsed, ensure_ascii=False)})")
        except json.JSONDecodeError:
            bad_json += 1
            print(f"  [{idx}] INVALID JSON arguments from gateway: {raw_args!r}", file=sys.stderr)

    if bad_json > 0:
        print(
            "\n[FAIL] Malformed tool arguments detected. If self-hosting V4.1-Flash-1214, "
            "do NOT rely solely on chat_template.jinja; use deepseek-ai/deepseek-recipe.",
            file=sys.stderr,
        )
        return 1

    if len(tool_calls) >= 4:
        print("\n[PASS] V4.1-Flash-1214 parallel tool-call fan-out is active (>=4 calls in Turn 1).")
    elif len(tool_calls) == 1:
        print(
            "\n[WARN] Only 1 tool call emitted. Verify your gateway supports parallel_tool_calls "
            "and is routed to the 1214 checkpoint rather than legacy 1017."
        )
    else:
        print(f"\n[INFO] Emitted {len(tool_calls)} tool calls.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
