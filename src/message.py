"""Telegram message text (HTML) and sending."""

import json
import urllib.error
import urllib.request
from datetime import date
from html import escape

from ai import FIT_MAX, VALUE_MAX
from deal import Deal

TELEGRAM_LIMIT = 4000


def fmt_day(d: date) -> str:
    return d.strftime("%a %-d %b")


def eur(x: float | None) -> str:
    if x is None:
        return ""
    return f"€{x:,.0f}" if x >= 100 or x == int(x) else f"€{x:,.2f}"


def price_line(d: Deal) -> str:
    if d.price is None:
        return escape(d.merchant)
    text = f"<b>{eur(d.price)}</b>"
    if d.discount >= 0.05:
        text += f" (−{d.discount * 100:.0f}% vs {eur(d.usual)})"
    return f"{text} · {escape(d.merchant)}"


def deal_block(n: int, d: Deal) -> str:
    tags = []
    if d.munich:
        tags.append("📍 Munich")
    if d.black_friday:
        tags.append("🖤 Black Friday")
    tags.append(f"🔥 {d.temperature:.0f}°" if d.temperature is not None else f"📰 {escape(d.site)}")
    lines = [
        f"<b>{n}. {escape(d.title_en or d.title)}</b>",
        f"⭐ <b>{d.rating:g}/10</b> · {price_line(d)}",
        " · ".join(tags),
    ]
    if d.why:
        lines.append(f"💬 {escape(d.why)}" + (f" ⚠️ {escape(d.catch)}" if d.catch else ""))
    if d.checked:
        lines.append(f"🔎 {web_line(d)}")
    links = [f'<a href="{escape(d.link)}">{escape(d.site)}</a>']
    links += [f'<a href="{escape(url)}">{escape(site)}</a>' for site, url in d.also_on.items()]
    if d.web_url:
        links.append(f'<a href="{escape(d.web_url)}">price check</a>')
    lines.append("🔗 " + " · ".join(links) + (f" · code <code>{escape(d.voucher)}</code>" if d.voucher else ""))
    return "\n".join(lines)


def web_line(d: Deal) -> str:
    """The result of the web price check in one line (escaped for HTML)."""
    # "Cheaper elsewhere" only when the check also lowered the value: a lower price for another quantity or
    # variant must not say so.
    if d.web_price is not None and d.price is not None and d.web_price <= d.price * 0.99 and \
            d.value is not None and d.web_value is not None and d.web_value < d.value:
        text = f"Cheaper elsewhere: {eur(d.web_price)}" + (f" at {d.web_on}" if d.web_on else "") + ". "
    else:
        text = "Web check: "
    return escape(text + d.web_note)


def build_message(today: date, picks: list[Deal], stats: str, notes: list[str], report_url: str = "") -> list[str]:
    blocks = [f"<b>🏷️ Deals in Germany · {fmt_day(today)}</b>"]
    if report_url:
        blocks[0] += f'\n📄 <a href="{escape(report_url)}">All rated deals of today</a>'
    if picks:
        blocks += [deal_block(i, d) for i, d in enumerate(picks, 1)]
    else:
        blocks.append("No deals with a high rating today.")
    blocks.append(f"<i>{stats}. ⭐ = value of the deal ({VALUE_MAX}) + fit to your interests ({FIT_MAX}), rated "
                  f"by Claude. 🔎 = Claude checked the price at other shops on the web. 🔥 = mydealz community "
                  f"temperature, 📰 = deal blog.</i>")
    if notes:
        blocks.append("⚠️ " + escape("; ".join(notes)))
    # Telegram allows 4096 characters per message: split between blocks.
    messages, current = [], ""
    for block in blocks:
        if current and len(current) + len(block) + 2 > TELEGRAM_LIMIT:
            messages.append(current)
            current = ""
        current = f"{current}\n\n{block}" if current else block
    messages.append(current)
    return messages


def send_telegram(token: str, chat_id: str, text: str) -> None:
    body = json.dumps({
        "chat_id": chat_id, "text": text, "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=body,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            json.load(resp)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Telegram: {json.load(e).get('description', e.code)}") from None
