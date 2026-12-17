"""Send the same long prefix twice to the ChatGPT subscription backend and print input/cached tokens.

Usage (from the repo root, with the app's data/config environment, signed in):
    uv run python scripts/chatgpt_cache_probe.py --user <user_id> [--model gpt-5.5] [--no-key]
`--no-key` strips prompt_cache_key and the session_id header to compare with the old behavior.
Prints only token counts; never the credentials.
"""
from __future__ import annotations

import argparse
import sys

from src.providers.chatgpt_subscription import ChatGPTSubscriptionProvider
from src.providers.chatgpt_subscription.credentials import credentials_source
from src.providers.chatgpt_subscription import provider as provider_module


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", required=True)
    ap.add_argument("--model", default="gpt-5.5")
    ap.add_argument("--no-key", action="store_true")
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args()
    creds = credentials_source(args.user)
    if creds is None:
        print("no sign-in storage / not signed in", file=sys.stderr)
        return 2
    provider = ChatGPTSubscriptionProvider(credentials=creds)
    if args.no_key:
        original = provider._payload
        provider._payload = lambda *a, **k: {key: v for key, v in original(*a, **k).items() if key != "prompt_cache_key"}
    filler = " ".join(f"Fact {i}: the number {i} squared is {i * i}." for i in range(1200))  # a few thousand tokens
    history = [{"role": "system", "content": "You are a terse assistant. Reference notes:\n" + filler},
               {"role": "user", "content": "Reply with the single word: ok"}]
    for n in range(1, args.repeat + 1):
        events = list(provider.invoke(history, args.model, stream=True, reasoning=True, reasoning_effort="low"))
        final = events[-1]
        usage = final.get("usage") or {}
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        print(f"request {n}: input_tokens={usage.get('prompt_tokens')} cached_tokens={cached} reply={final.get('response')!r}")
        history = [*history, {"role": "assistant", "content": final.get("response") or "ok",
                              **({provider_module.REASONING_KEY: final[provider_module.REASONING_KEY]} if provider_module.REASONING_KEY in final else {})},
                   {"role": "user", "content": f"Again, one word (round {n + 1})."}]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
