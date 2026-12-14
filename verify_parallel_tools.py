#!/usr/bin/env python3
"""
verify_parallel_tools.py — Zero-dependency parallel tool-calling probe for
DeepSeek-V4.1-Flash-1214 (`deepseek-flash` / `deepseek-4.1-flash-1214`).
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

    if args.dry-run if hasattr(args, "dry-run") else args.dry_run:
        print("[dry-run] Endpoint:", endpoint)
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
            "User-Agent": "deepseek-v4.1-flash-1214-probe/0.1",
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

    for idx, tc in enumerate(tool_calls, 1):
        fn = tc.get("function") or {}
        print(f"  [{idx}] {fn.get('name')}({fn.get('arguments', '{}')})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
