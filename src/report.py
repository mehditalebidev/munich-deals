"""The daily HTML page: site/public/r/<date>/index.html, and site/public/index.html (the newest day).

All rated deals of the day, best rating first, with filter buttons (Munich, Black Friday, categories).
"""

from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from ai import FIT_MAX, VALUE_MAX
from config import ROOT, Config
from message import eur, web_line

SITE = ROOT / "site" / "public"
KEEP_DAYS = 45


def _day(d: date) -> str:
    return d.strftime("%a %-d %b")


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")


def _band(r: float) -> str:
    return "top" if r >= 8 else "good" if r >= 6 else "ok" if r >= 4 else "low"


def _value(d) -> str:
    v = d.web_value if d.web_value is not None else d.value
    return "–" if v is None else f"{v:g}"


def _card(n: int, d, cfg: Config) -> str:
    cat = d.category_en or "Other"
    filters = [f"c-{_slug(cat)}"] + (["munich"] if d.munich else []) + (["bf"] if d.black_friday else []) + \
              (["pick"] if d.rating >= cfg.min_rating and d.fit != 0 else [])
    tags = []
    if d.munich:
        tags.append(("📍 Munich", "munich"))
    if d.black_friday:
        tags.append(("Black Friday", "bf"))
    if d.temperature is not None:
        tags.append((f"🔥 {d.temperature:.0f}°", "heat"))
    if d.checked:
        tags.append(("🔎 Price checked", "checked"))
    tags.append((escape(cat), ""))
    if d.ends:
        tags.append((f"Ends {_day(d.ends)}", "warn"))
    tag_html = "".join(f'<li class="tag {c}">{t}</li>' for t, c in tags)
    price = ""
    if d.price is not None:
        old = f'<s>{eur(d.usual)}</s>' if d.discount >= 0.05 else ""
        off = f'<em>−{d.discount * 100:.0f}%</em>' if d.discount >= 0.05 else ""
        price = f'<div class="price"><b>{eur(d.price)}</b>{old}{off}</div>'
    img = f'<img src="{escape(d.image)}" alt="" loading="lazy" width="72" height="72">' if d.image else \
        '<div class="noimg"></div>'
    catch = f'<p class="catch">⚠️ {escape(d.catch)}</p>' if d.catch else ""
    voucher = f' · code <code>{escape(d.voucher)}</code>' if d.voucher else ""
    sites = [f'<a href="{escape(d.link)}" target="_blank" rel="noopener">{escape(d.site)}</a>']
    sites += [f'<a href="{escape(u)}" target="_blank" rel="noopener">{escape(s)}</a>' for s, u in d.also_on.items()]
    check = ""
    if d.checked:
        src = f' <a href="{escape(d.web_url)}" target="_blank" rel="noopener">Source</a>' if d.web_url else ""
        first = f" First rating {d.value:g}/{VALUE_MAX}, after the check {d.web_value:g}." \
            if d.value is not None and d.web_value != d.value else ""
        check = f'<p class="check">🔎 {web_line(d)}{escape(first)}{src}</p>'
    original = f'<p class="orig" lang="de">{escape(d.title)}</p>' if d.title_en else ""
    return f'''
    <article class="deal {_band(d.rating)}" data-f="{' '.join(filters)}">
      <div class="rank">{n}</div>
      {img}
      <div class="body">
        <h2><a href="{escape(d.link)}" target="_blank" rel="noopener">{escape(d.title_en or d.title)}</a></h2>
        {original}
        <ul class="tags">{tag_html}</ul>
        <p class="why">{escape(d.why)}</p>
        {catch}
        {check}
        <p class="shop">{escape(d.merchant)}{voucher} · on {" · ".join(sites)}</p>
      </div>
      <div class="side">
        <div class="rating">{d.rating:g}<small>/10</small></div>
        <div class="split">value {_value(d)}/{VALUE_MAX} · fit {d.fit if d.fit is not None else "–"}/{FIT_MAX}</div>
        {price}
        <a class="btn" href="{escape(d.link)}" target="_blank" rel="noopener">Open deal</a>
      </div>
    </article>'''


def _filters(deals, cfg: Config) -> str:
    counts: dict[str, int] = {}
    for d in deals:
        counts[d.category_en or "Other"] = counts.get(d.category_en or "Other", 0) + 1
    buttons = [("all", f"All {len(deals)}"),
               ("pick", f"Rated {cfg.min_rating:g}+ · {sum(d.rating >= cfg.min_rating and d.fit != 0 for d in deals)}")]
    if any(d.munich for d in deals):
        buttons.append(("munich", f"📍 Munich {sum(d.munich for d in deals)}"))
    if any(d.black_friday for d in deals):
        buttons.append(("bf", f"Black Friday {sum(d.black_friday for d in deals)}"))
    buttons += [(f"c-{_slug(c)}", f"{escape(c)} {n}") for c, n in sorted(counts.items(), key=lambda x: -x[1])]
    return '<nav class="filters">' + "".join(
        f'<button type="button" data-f="{f}"{" class=on" if f == "all" else ""}>{label}</button>'
        for f, label in buttons) + "</nav>"


SCRIPT = """<script>
const buttons = document.querySelectorAll('.filters button');
buttons.forEach(b => b.addEventListener('click', () => {
  buttons.forEach(x => x.classList.toggle('on', x === b));
  const f = b.dataset.f;
  document.querySelectorAll('.deal').forEach(d => {
    d.hidden = f !== 'all' && !d.dataset.f.split(' ').includes(f);
  });
}));
</script>"""


def build(today: date, deals, n_seen: int, notes: list[str], cfg: Config, archive: list[str]) -> str:
    cards = "".join(_card(i, d, cfg) for i, d in enumerate(deals, 1))
    warn = f'<div class="warn-box">⚠️ {escape("; ".join(notes))}</div>' if notes else ""
    days = "".join(f'<li><a href="/r/{d}/"{" class=current" if d == today.isoformat() else ""}>'
                   f'{_day(datetime.strptime(d, "%Y-%m-%d"))}</a></li>' for d in archive)
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <title>Deals · {_day(today)}</title>
  <meta name="description" content="Daily deals in Germany and Munich, rated by Claude.">
  <meta name="robots" content="noindex">
  <meta name="theme-color" content="#f4efe6">
  <link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%23c8402a'/%3E%3Ccircle cx='11' cy='11' r='3' fill='%23fff4e6'/%3E%3Cpath d='M8 23 24 8M21 18a3 3 0 1 0 .01 0' stroke='%23fff4e6' stroke-width='2.5' fill='none' stroke-linecap='round'/%3E%3C/svg%3E">
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <main class="page">
    <header class="intro">
      <div class="micro">Daily deals · {today.strftime("%A %-d %B %Y")}</div>
      <h1>Deals in Germany &amp; Munich</h1>
      <p class="lede"><b>{len(deals)} deals rated</b> from {n_seen:,} new deals since the last run on mydealz.de and
        the deal blogs DealDoktor, MyTopDeals and Dealgott. Claude gives each deal up to <b>{VALUE_MAX} points for
        the value</b> (the real saving against the usual street price, the product, the shop, the conditions) and
        up to <b>{FIT_MAX} for the fit</b> to your interests. For the best deals, Claude then <b>checks the price at
        other shops on the web</b> (🔎) and gives the value again. 🔥 is the mydealz community temperature.
        Prices are from the deal sites and can change.</p>
      <p class="checked"><span class="dot" aria-hidden="true"></span>Checked {datetime.now().strftime("%-d %b %Y, %H:%M")}</p>
      {warn}
    </header>
    {_filters(deals, cfg)}
    <section class="list">{cards or '<p class="lede">No deals today.</p>'}</section>
    <section class="block"><h2>Daily pages</h2><ul class="archive">{days}</ul></section>
    <footer class="sources">Sources: mydealz.de (hot deals and the newest deals that name München), dealdoktor.de,
      mytopdeals.net and dealgott.de. The same deal on two sites is shown once. The ratings, English titles and
      reasons are by Claude. The first rating uses Claude's own knowledge of the usual prices; the 🔎 price check
      uses web search results (geizhals.de, idealo.de and shops) and can be wrong.</footer>
  </main>
  {SCRIPT}
</body>
</html>
'''


def write(today: date, page: str) -> Path:
    """Save the day's page, make it the home page, and remove pages older than KEEP_DAYS."""
    day_dir = SITE / "r" / today.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "index.html").write_text(page)
    (SITE / "index.html").write_text(page)
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    for old in (SITE / "r").iterdir():
        if old.is_dir() and old.name < cutoff:
            for f in old.iterdir():
                f.unlink()
            old.rmdir()
    return day_dir / "index.html"


def archive_days(today: date) -> list[str]:
    days = {p.name for p in (SITE / "r").glob("*") if p.is_dir()} if (SITE / "r").is_dir() else set()
    return sorted(days | {today.isoformat()}, reverse=True)[:30]
