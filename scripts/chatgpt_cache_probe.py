"""Send the same long prefix several times to the ChatGPT subscription backend and print the token usage.

Usage (from the repo root, with the app's data/config environment, signed in):
    uv run python scripts/chatgpt_cache_probe.py --user <user_id> [--models a,b,c] [--long] [--sleep 5] [--no-key]
Per request it prints the RAW `usage` object of response.completed (only keys and numbers, no text) and the
cached_tokens RECALL reads from it, so a cache count under another field name shows up. `--no-key` drops
prompt_cache_key and the session headers (old behavior); `--long` uses a prefix of about 40k tokens instead of 4k.
Never prints credentials.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from src.providers.chatgpt_subscription import ChatGPTSubscriptionProvider
from src.providers.chatgpt_subscription import provider as provider_module
from src.providers.chatgpt_subscription.credentials import credentials_source


def numbers_only(value):
    """The structure of a usage object with every non-number leaf dropped."""
    if isinstance(value, dict):
        return {k: numbers_only(v) for k, v in value.items() if isinstance(v, (dict, int, float)) and not isinstance(v, bool)}
    return value


def find_cached(value, path=""):
    """Every numeric field whose name mentions 'cache', as `path=value`."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}.{key}" if path else key
            if "cache" in key.lower() and isinstance(item, (int, float)):
                found.append(f"{where}={item}")
            found.extend(find_cached(item, where))
    return found


def run_model(provider, model, args, raw_seen) -> None:
    lines = 1000 if args.long else 100
    filler = "\n".join(f"Record {i}: alpha beta gamma delta epsilon, value {i * 7919 % 10007}." for i in range(lines * 4))
    history = [{"role": "system", "content": "You are a terse assistant. Reference notes:\n" + filler},
               {"role": "user", "content": "Reply with the single word: ok"}]
    print(f"== {model} ({'long' if args.long else 'short'} prefix, {len(filler)} characters)")
    for n in range(1, args.repeat + 1):
        raw_seen.clear()
        try:
            events = list(provider.invoke(history, model, stream=True, reasoning=True, reasoning_effort="low"))
        except Exception as exc:  # report and go on with the next model
            print(f"request {n}: failed: {type(exc).__name__}: {str(exc)[:200]}")
            return
        final = events[-1]
        usage = final.get("usage") or {}
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        raw = raw_seen[-1] if raw_seen else None
        print(f"request {n}: input_tokens={usage.get('prompt_tokens')} cached_tokens(read)={cached}")
        print(f"   raw usage: {json.dumps(numbers_only(raw), sort_keys=True) if raw is not None else 'NONE (no usage in response.completed)'}")
        print(f"   cache-like fields: {find_cached(raw) or 'none'}")
        history = [*history,
                   {"role": "assistant", "content": final.get("response") or "ok",
                    **({provider_module.REASONING_KEY: final[provider_module.REASONING_KEY]} if provider_module.REASONING_KEY in final else {})},
                   {"role": "user", "content": f"Again, one word (round {n + 1})."}]
        if n < args.repeat:
            time.sleep(args.sleep)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--models", default="gpt-5.5", help="comma separated model names")
    ap.add_argument("--no-key", action="store_true")
    ap.add_argument("--long", action="store_true", help="prefix of about 40k tokens")
    ap.add_argument("--sleep", type=float, default=5.0, help="seconds between requests")
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args()
    creds = credentials_source(args.user)
    if creds is None:
        print("no sign-in storage / not signed in", file=sys.stderr)
        return 2
    provider = ChatGPTSubscriptionProvider(credentials=creds)
    raw_seen: list = []
    original_usage = provider_module._usage
    provider_module._usage = lambda response, model: (raw_seen.append(response.get("usage")), original_usage(response, model))[1]
    if args.no_key:
        original_payload = provider._payload
        provider._payload = lambda *a, **k: {key: v for key, v in original_payload(*a, **k).items() if key != "prompt_cache_key"}
        original_request = provider_module.stream_chat
        provider_module.stream_chat = lambda url, payload, headers=None, **kw: original_request(
            url, payload, headers={k: v for k, v in (headers or {}).items() if k.lower() not in ("session-id", "x-client-request-id")}, **kw)
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        run_model(provider, model, args, raw_seen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
