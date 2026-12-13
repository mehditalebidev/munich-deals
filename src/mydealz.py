"""Deals from mydealz.de, the largest German deal community.

The list pages hold each deal as JSON in a `data-vue3` attribute (ThreadMainListItemNormalizer). Two lists:
- /hot: deals in the order they became "hot" (newest first), 30 per page. We read pages until the deals
  became hot before the start of the window (the last run).
- /search?q=münchen: the newest deals that name Munich (local offers in Munich shops), 30 per page.
"""

import html
import json
import re
import urllib.parse
from datetime import datetime

from deal import MUNICH, Client, Deal

BASE = "https://www.mydealz.de"
SITE = "mydealz"
_VUE = re.compile(r"data-vue3='([^']*)'")


def _ts(x) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(x)) if x else None
    except (TypeError, ValueError):
        return None


def _num(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if x > 0 else None


def _image(img: dict | None) -> str:
    if not img or not img.get("path") or not img.get("name"):
        return ""
    return f"https://static.mydealz.de/{img['path']}/{img['name']}/re/150x150/qt/55/{img['name']}.jpg"


def parse(page: str) -> list[Deal]:
    deals = []
    for raw in _VUE.findall(page):
        text = html.unescape(raw)
        if '"ThreadMainListItemNormalizer"' not in text:
            continue
        t = json.loads(text)["props"]["thread"]
        if t.get("isPinned") or t.get("type") not in ("Deal", "Voucher"):
            continue
        if t.get("isExpired") or t.get("isGone") or t.get("deletedAt"):
            continue
        title = t.get("title") or ""
        desc = re.sub(r"\s+", " ", t.get("listCardDescription") or "").strip()
        local = bool(t.get("isLocal")) and not (t.get("selectedLocations") or {}).get("isNational")
        munich_text = bool(MUNICH.search(f"{title} {desc[:300]}"))
        merchant = (t.get("merchant") or {}).get("merchantName") or t.get("linkHost") or ""
        deals.append(Deal(
            id=str(t["threadId"]),  # no "mydealz:" prefix: the ids in data/state.json are without it
            site=SITE,
            title=title,
            link=f"{BASE}/deals/{t.get('titleSlug', 'deal')}-{t['threadId']}",
            merchant=merchant,
            category=(t.get("mainGroup") or {}).get("threadGroupName") or "",
            price=_num(t.get("price")),
            usual=_num(t.get("nextBestPrice")),
            temperature=float(t.get("temperature") or 0),
            comments=int(t.get("commentCount") or 0),
            published=_ts(t.get("publishedAt")) or datetime.now(),
            hot_since=_ts(t.get("hotDate")),
            ends=_ts(t["endDate"].get("timestamp") if isinstance(t.get("endDate"), dict) else t.get("endDate")),
            local=local,
            munich=munich_text and (local or "lokal" in title.lower() or "local" in title.lower()),
            voucher="" if t.get("isVoucherCodeHidden") else t.get("voucherCode") or "",
            description=desc[:600],
            image=_image(t.get("mainImage")),
            kind=t["type"],
        ))
    return deals


def hot(client: Client, since: datetime, max_pages: int) -> tuple[list[Deal], bool]:
    """Deals that became hot after `since`. The bool is True if the window was read to its start."""
    deals: list[Deal] = []
    for page in range(1, max_pages + 1):
        found = parse(client.get(f"{BASE}/hot?page={page}"))
        if not found:
            return deals, True
        deals += [d for d in found if (d.hot_since or d.published) >= since]
        oldest = min((d.hot_since or d.published) for d in found)
        if oldest < since:
            return deals, True
    return deals, False


def munich(client: Client, since: datetime, pages: int = 3) -> list[Deal]:
    """Local Munich deals published after `since` (the search also finds national deals that name Munich,
    for example flights from MUC: those stay in if they are hot enough)."""
    deals: list[Deal] = []
    q = urllib.parse.quote("münchen")
    for page in range(1, pages + 1):
        found = parse(client.get(f"{BASE}/search?q={q}&page={page}"))
        deals += [d for d in found if d.published >= since]
        if not found or min(d.published for d in found) < since:
            break
    return deals
