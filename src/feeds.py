"""Deals from German deal blogs with a WordPress RSS feed. An editor picks each deal, so the blogs have no
community votes: the comments count is the only signal. The feed has 10 or 100 posts per page; `?paged=N`
gives older pages. We read pages until the posts are older than the start of the window.

The price and the comparison price come from the title ("für 18,82€ (statt 30€)", "für 31,99€ (VG: 45,29€)").
"""

import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from deal import MUNICH, Client, Deal

FEEDS = {  # site -> feed URL
    "DealDoktor": "https://www.dealdoktor.de/feed/",
    "MyTopDeals": "https://www.mytopdeals.net/feed/",
    "Dealgott": "https://www.dealgott.de/feed/",
}
NS = {"slash": "http://purl.org/rss/1.0/modules/slash/", "content": "http://purl.org/rss/1.0/modules/content/",
      "media": "http://search.yahoo.com/mrss/"}
_EUR = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s*(?:€|EUR\b|Euro\b)"
PRICE = re.compile(r"(?:für|nur|jetzt)\s+(?:je\s+)?" + _EUR, re.I)
FROM = re.compile(r"\bab\s+" + _EUR, re.I)
USUAL = re.compile(r"(?:statt|VG:?|PVG:?|UVP:?|Vergleichspreis:?|sonst)\s*(?:ca\.\s*)?" + _EUR, re.I)
ANY = re.compile(_EUR, re.I)
MONTHLY = re.compile(r"^\s*(?:/\s*)?(mtl|monatl|im monat|pro monat|/\s*monat|p\.\s*m\.)", re.I)
MERCHANT = re.compile(r"(?:\bbei|@)\s+([A-ZÄÖÜ0-9][\w.\-&]*(?:\s(?:Markt|Store|Shop|Outlet|\.de))?)")
_TAG = re.compile(r"<[^>]+>")
_IMG = re.compile(r'<img[^>]+src="([^"]+)"')
NOT_DEALS = ("gewinnspiel", "in eigener sache", "deal-doktor-nachrichten", "dealdoktor-nachrichten")


def _eur(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def prices(title: str) -> tuple[float | None, float | None, bool]:
    """(price, usual price, monthly) from a German deal title."""
    m = PRICE.search(title) or FROM.search(title) or ANY.search(title)
    price = _eur(m.group(1)) if m else None
    monthly = bool(m and MONTHLY.match(title[m.end():]))
    u = USUAL.search(title)
    usual = _eur(u.group(1)) if u else None
    if u and m and u.start() == m.start():  # the only amount is the "statt" price
        price = None
    return price, usual, monthly


def _text(raw: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", raw or ""))).strip()


def parse(site: str, xml: str) -> list[Deal]:
    deals = []
    for item in ET.fromstring(xml).iter("item"):
        title = html.unescape(item.findtext("title") or "").strip()
        link = item.findtext("link") or ""
        if not title or not link or any(x in title.lower() for x in NOT_DEALS):
            continue
        desc = _text(item.findtext("description"))
        content = item.findtext("content:encoded", namespaces=NS) or ""
        price, usual, monthly = prices(title)
        media = item.find("media:content", NS)
        image = media.get("url") if media is not None else (_IMG.search(content).group(1) if _IMG.search(content)
                                                            else "")
        merchant = MERCHANT.search(f"{title} {desc[:300]}")
        guid = item.findtext("guid") or link
        post_id = re.search(r"[?&]p=(\d+)", guid)
        try:
            published = parsedate_to_datetime(item.findtext("pubDate")).astimezone().replace(tzinfo=None)
        except (TypeError, ValueError):
            published = datetime.now()
        local = bool(re.search(r"\blokal|\blocal|\bfiliale|vor ort\b", title, re.I))
        deals.append(Deal(
            id=f"{site}:{post_id.group(1) if post_id else link.rstrip('/').rsplit('/', 1)[-1]}",
            site=site,
            title=title,
            link=link,
            merchant=merchant.group(1).rstrip(".,") if merchant else "",
            category=", ".join(c.text or "" for c in item.findall("category")[:3]),
            price=None if monthly else price,
            usual=None if monthly else usual,
            monthly=price if monthly else None,
            temperature=None,
            comments=int(item.findtext("slash:comments", namespaces=NS) or 0),
            published=published,
            local=local,
            munich=bool(MUNICH.search(title)) and local,
            description=(f"Monthly price: {price:g} EUR. " if monthly and price else "") + desc[:600],
            image=image,
        ))
    return deals


def collect(client: Client, site: str, since: datetime, max_pages: int = 8) -> list[Deal]:
    """The posts of one blog published after `since`."""
    deals: list[Deal] = []
    for page in range(1, max_pages + 1):
        url = FEEDS[site] + (f"?paged={page}" if page > 1 else "")
        found = parse(site, client.get(url))
        deals += [d for d in found if d.published >= since]
        if not found or min(d.published for d in found) < since:
            break
    return deals
