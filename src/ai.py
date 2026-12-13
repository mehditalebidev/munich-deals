"""AI evaluation with Claude Code in headless mode (`claude -p`).

rate: for each deal, "value" (0-7: how good the deal is) and "fit" (0-3: fit to interests.md), with an
English title, a category, a short reason and the catch. The rating of a deal is value + fit (0-10).
Prices and links come from the deal sites, never from the AI. web.py checks the best deals again on the web.
"""

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from config import Config
from deal import Deal

VALUE_MAX, FIT_MAX = 7, 3

CATEGORIES = ["Tech", "Gaming", "Home & kitchen", "Appliances", "DIY & garden", "Fashion", "Sport & outdoor",
              "Beauty & health", "Groceries & drugstore", "Kids & toys", "Travel", "Mobility", "Mobile & internet",
              "Entertainment & media", "Food & restaurants", "Events & leisure", "Finance & insurance", "Other"]

SCHEMA = {
    "type": "object",
    "properties": {
        "deals": {
            "type": "array",
            "description": "One entry for each deal in the input.",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "title_en": {"type": "string", "description": "Short English title: the product and the "
                                                                  "offer, at most 80 characters."},
                    "category": {"type": "string", "enum": CATEGORIES},
                    "value": {"type": "integer", "minimum": 0, "maximum": VALUE_MAX},
                    "fit": {"type": "integer", "minimum": 0, "maximum": FIT_MAX},
                    "why": {"type": "string", "description": "One or two short sentences: why this value."},
                    "catch": {"type": "string", "description": "The weak point in a few words (contract, only "
                                                               "with Prime, refurbished, only in-store), or ''."},
                },
                "required": ["id", "title_en", "category", "value", "fit", "why", "catch"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["deals"],
    "additionalProperties": False,
}

VALUE_SCALE = """- 7: exceptional. A real all-time low or near it, a large saving against the usual street price of the
  same product (not the list price), a good product, a trusted shop, no bad conditions.
- 5-6: very good. A clear saving against the usual street price, a good product.
- 3-4: good. A normal sale price, a small real saving, or a good price with conditions.
- 1-2: weak. The "usual" price is a list price nobody pays, the saving is small, or the conditions are bad
  (long contract, subscription, many hoops, unknown shop, poor product).
- 0: not a deal, or a trap.
Free things: value 5 or more only for a real product or service that many people pay for (a known game, a
useful tool, a full course with a real price). Random free e-books, free trials, sign-up credits, samples
and contests: value 1-2. A deal that only some sizes or variants have (for example two sizes of a belt):
1 point less. Mobile and internet tariffs: value 5 or more only if the price is clearly below the usual
tariffs for the same data volume and network."""

PROMPT = """You rate shopping deals in Germany for a person who lives in Munich. Today is {today}.
The deals are in the JSON on stdin. The titles and descriptions are in German. They come from:
- mydealz: a German deal community. Its members post the deals and vote ("temperature").
- DealDoktor, MyTopDeals, Dealgott: German deal blogs. An editor picks each deal. They have no votes; the
  number of comments is the only signal. Dealgott posts mostly Amazon price drops.

Give each deal two scores.

"value" (0-{value_max}): how good the deal is, for anyone who wants that product.
{value_scale}
Judge the real saving from your knowledge of the product and its usual street price in Germany. The fields
price and usual_price are from the poster (usual_price is the price they compare with; null: not known).
The community temperature (mydealz only) shows how much the community likes the deal: 100+ hot, 500+ very
hot, 1000+ exceptional. Use it as a signal, not as the answer.

"fit" (0-{fit_max}): how well the deal suits this person. Their interests:
---
{interests}
---
- 3: only an item of the "want now" list, or a local Munich offer that they can use.
- 2: only a topic that the interest list names. A topic that is near a listed topic but not on the list
  is 1 (for example mobile tariffs are not "internet contracts").
- 1: all other topics.
- 0: something they do not want, or not usable for them (for example a local offer in another city).
Be strict: most deals get fit 1.

"title_en": short English title, product first, then the offer ("Sony WH-1000XM6 headphones for 279 EUR").
"why": one or two short sentences in plain English: the real saving or the price history, then the reason
for the fit if it is not 1. "catch": the weak point in a few words, or an empty string.
"""


def _claude_bin(cfg: Config) -> str:
    found = shutil.which(cfg.claude_bin)
    if found:
        return found
    fallback = Path.home() / ".local/bin/claude"
    return str(fallback) if fallback.exists() else cfg.claude_bin


def deals_json(deals: list[Deal]) -> str:
    return json.dumps([{
        "id": d.id_ai, "site": d.site, "title": d.title, "merchant": d.merchant, "category": d.category,
        "price": d.price, "usual_price": d.usual,
        "temperature": round(d.temperature) if d.temperature is not None else None, "comments": d.comments,
        "kind": d.kind, "voucher_code": d.voucher or None, "local_offer": d.local,
        "ends": d.ends.strftime("%Y-%m-%d") if d.ends else None, "description": d.description[:450],
    } for d in deals], ensure_ascii=False)


def ask(prompt: str, schema: dict, stdin: str, cfg: Config, tools: str = "", effort: str = "",
        budget_usd: float = 0, timeout: int = 900) -> dict:
    """claude -p with a JSON schema for the answer. `tools`: the only tools Claude can use, all allowed
    without a prompt (for example "WebSearch,WebFetch"); empty: no tools."""
    cmd = [
        _claude_bin(cfg), "-p", prompt,
        "--output-format", "json", "--json-schema", json.dumps(schema),
        "--tools", tools, "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands",
        "--effort", effort or cfg.claude_effort,
    ]
    if tools:
        cmd += ["--allowedTools", tools]
    if budget_usd:
        cmd += ["--max-budget-usd", str(budget_usd)]
    if cfg.claude_model:
        cmd += ["--model", cfg.claude_model]
    proc = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cfg.data_dir)
    if proc.returncode != 0:
        raise RuntimeError(f"claude exited with {proc.returncode}: {proc.stderr.strip()[:300]}")
    result = json.loads(proc.stdout)
    if result.get("is_error") or not result.get("structured_output"):
        raise RuntimeError(f"claude returned no result: {str(result.get('result'))[:300]}")
    return result["structured_output"]


def interests(cfg: Config) -> str:
    if cfg.interests_file.is_file():
        return cfg.interests_file.read_text().strip()
    return "Not given: rate the fit 1 for most deals, 3 for useful local Munich offers."


def rate(deals: list[Deal], cfg: Config, today: date) -> tuple[int, list[str]]:
    """Set the AI fields on the deals (by id_ai), in batches. Returns the number rated and the errors."""
    prompt = PROMPT.format(today=today.strftime("%A %Y-%m-%d"), value_max=VALUE_MAX, fit_max=FIT_MAX,
                           value_scale=VALUE_SCALE, interests=interests(cfg))
    for i, d in enumerate(deals, 1):
        d.id_ai = i
    by_id = {d.id_ai: d for d in deals}
    batches = [deals[i:i + cfg.batch_size] for i in range(0, len(deals), cfg.batch_size)]
    rated, errors = 0, []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(ask, prompt, SCHEMA, deals_json(b), cfg) for b in batches]
        for f in futures:
            try:
                out = f.result()
            except Exception as e:
                errors.append(str(e))
                continue
            for r in out["deals"]:
                d = by_id.get(r["id"])
                if d is None or d.value is not None:
                    continue
                d.title_en, d.category_en = r["title_en"].strip(), r["category"]
                d.value = max(0, min(VALUE_MAX, r["value"]))
                d.fit = max(0, min(FIT_MAX, r["fit"]))
                d.why, d.catch, d.rated_on = r["why"].strip(), r["catch"].strip(), today.isoformat()
                rated += 1
    return rated, errors
