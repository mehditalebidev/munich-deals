"""The Deal record of all sources, and the HTTP client that the sources share."""

import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/rss+xml,application/xml;q=0.9",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
}
MUNICH = re.compile(r"m(ü|ue|u)nchen|munich|brunnthal|pasing|schwabing|unterhaching|garching|freising|"
                    r"\b(lokal|local)\s*[\[(:]?\s*(bayern|by)\b", re.I)
BLACK_FRIDAY = re.compile(r"black\s*(friday|week|weekend|deals?)|cyber\s*(monday|week)|singles\s*day", re.I)


@dataclass
class Deal:
    id: str                       # "<site>:<id on that site>"
    site: str                     # mydealz, DealDoktor, MyTopDeals, Dealgott
    title: str
    link: str
    merchant: str
    category: str
    price: float | None           # deal price in euro (None: not given, for example a voucher)
    usual: float | None           # the comparison price of the poster ("statt", "VG", next best price)
    temperature: float | None     # mydealz community votes (100+ hot, 500+ very hot, 1000+ exceptional)
    comments: int
    published: datetime
    ends: datetime | None = None
    local: bool = False           # only in shops of one region
    munich: bool = False          # a local deal in or near Munich
    voucher: str = ""
    description: str = ""
    image: str = ""
    kind: str = "Deal"            # Deal or Voucher
    monthly: float | None = None  # the monthly price of a tariff or contract (then price is None)
    hot_since: datetime | None = None
    also_on: dict[str, str] = field(default_factory=dict)  # the same deal on other sites: site -> link
    # AI evaluation (ai.py)
    id_ai: int = 0
    title_en: str = ""
    category_en: str = ""
    value: float | None = None    # 0-7: real saving against the usual street price, the shop, the conditions
    fit: float | None = None      # 0-3: fit to interests.md
    why: str = ""
    catch: str = ""
    rated_on: str = ""
    # Web price check (web.py): the value again, with the prices of other shops found on the web
    web_value: float | None = None
    web_price: float | None = None  # the lowest price of the same product at another shop today
    web_usual: float | None = None  # its usual price in the last months
    web_note: str = ""
    web_url: str = ""
    web_on: str = ""

    @property
    def discount(self) -> float:
        if self.price is None or not self.usual or self.usual <= self.price:
            return 0.0
        return 1 - self.price / self.usual

    @property
    def black_friday(self) -> bool:
        return bool(BLACK_FRIDAY.search(f"{self.title} {self.description}"))

    @property
    def checked(self) -> bool:
        return self.web_value is not None

    @property
    def rating(self) -> float:
        value = self.web_value if self.web_value is not None else self.value
        if value is None:
            return fallback_rating(self)
        return value + (self.fit or 0)

    @property
    def heat(self) -> float:
        """For sorting: the mydealz temperature, or a guess from the comments for the blogs."""
        return self.temperature if self.temperature is not None else 100 + 5 * self.comments

    AI_FIELDS = ("title_en", "category_en", "value", "fit", "why", "catch", "rated_on")
    WEB_FIELDS = ("web_value", "web_price", "web_usual", "web_note", "web_url", "web_on")

    def to_state(self) -> dict:
        return {k: getattr(self, k) for k in self.AI_FIELDS + self.WEB_FIELDS if getattr(self, k) not in (None, "")}

    def from_state(self, d: dict) -> None:
        for k, v in d.items():
            if k in self.AI_FIELDS + self.WEB_FIELDS:
                setattr(self, k, v)


def fallback_rating(d: Deal) -> float:
    """Without the AI: the community temperature and the discount only (at most 6 of 10)."""
    t = d.heat
    heat = 0 if t < 100 else 1 if t < 250 else 2 if t < 500 else 3 if t < 1000 else 4
    return min(6.0, heat + round(d.discount * 4, 1))


class Client:
    """HTTP GET with a pause between requests to the same host, and retries."""

    def __init__(self, delay: float):
        self.delay, self.requests, self.failed = delay, 0, 0
        self._last: dict[str, float] = {}

    def get(self, url: str) -> str:
        host = url.split("/")[2]
        wait = self._last.get(host, 0) + self.delay - time.time()
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers=HEADERS)
        for attempt in range(3):
            self._last[host] = time.time()
            self.requests += 1
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return resp.read().decode("utf-8", "replace")
            except (urllib.error.URLError, TimeoutError) as e:
                self.failed += 1
                if attempt == 2 or (isinstance(e, urllib.error.HTTPError) and e.code == 404):
                    raise
                time.sleep(10 * (attempt + 1))
        raise RuntimeError("unreachable")
