"""Daily deals in Germany and Munich from mydealz.de and three deal blogs, rated by Claude (value + fit to
interests.md), the best ones checked again on the web, sent to Telegram with a link to a page of all rated
deals.

  python3 src/main.py run [--force] [--dry-run [--keep-state]] [--no-ai] [--no-web] [--no-publish]
                                     daily job (once a day unless --force); --dry-run prints the message
  python3 src/main.py chat-id                               chat IDs that wrote to the bot
"""

import json
import os
import re
import sys
import time
import traceback
import urllib.request
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import feeds  # noqa: E402
import mydealz  # noqa: E402
import report  # noqa: E402
import web  # noqa: E402
from ai import rate  # noqa: E402
from config import Config  # noqa: E402
from deal import Client, Deal  # noqa: E402
from message import build_message, send_telegram  # noqa: E402
from publish import publish  # noqa: E402
from state import State  # noqa: E402

MAX_WINDOW_HOURS = 72  # after a long pause, read at most this far back
MIN_LOCAL_TEMPERATURE = 30  # Munich deals: the AI rates them from this temperature


def collect(cfg: Config, since: datetime, notes: list[str]) -> tuple[list[Deal], bool, int]:
    """All new deals of all sources, one per id. Returns the deals, complete (bool: the mydealz window was
    read to its start) and the number of requests."""
    client = Client(cfg.request_delay)
    deals: dict[str, Deal] = {}
    complete = False
    try:
        hot, complete = mydealz.hot(client, since, cfg.max_pages)
        if not complete:
            notes.append(f"more than {cfg.max_pages} pages of hot deals: the oldest ones are not read")
    except Exception as e:
        hot = []
        notes.append(f"mydealz hot deals failed ({e})")
        traceback.print_exc()
    try:
        local = mydealz.munich(client, datetime.now() - timedelta(days=cfg.local_days))
    except Exception as e:
        local = []
        notes.append(f"mydealz Munich search failed ({e})")
        traceback.print_exc()
    blogs = []
    for site in filter(None, cfg.blogs.split(",")):
        try:
            blogs += feeds.collect(client, site.strip(), since)
        except Exception as e:
            notes.append(f"{site} failed ({e})")
            traceback.print_exc()
    for d in hot + local + blogs:
        deals.setdefault(d.id, d)
    return merge_duplicates(list(deals.values())), complete, client.requests


_WORD = re.compile(r"[a-z0-9äöüß]{3,}")
_STOP = {"für", "statt", "mit", "und", "bei", "inkl", "the", "and", "for", "von", "auf", "der", "die", "das",
         "nur", "jetzt", "eur", "euro", "amazon", "prime", "deal", "gratis", "mtl", "monat", "monate"}


def _words(d: Deal) -> set[str]:
    return set(_WORD.findall(d.title.lower())) - _STOP


def merge_duplicates(deals: list[Deal]) -> list[Deal]:
    """The same deal on two sites: keep one (mydealz first: it has the votes), the other goes to also_on.
    Same deal = the same price (±2%), 3 or more title words the same, and half of all title words or more.
    For tariffs, the same monthly price and 3 or more title words the same (their titles differ more)."""
    kept: list[Deal] = []
    for d in sorted(deals, key=lambda d: d.site != mydealz.SITE):
        words = _words(d)
        for k in kept:
            if k.site == d.site:
                continue
            shared = words & _words(k)
            if d.price is not None and k.price is not None:
                same = abs(d.price - k.price) <= 0.02 * k.price and len(shared) >= 3 and \
                    len(shared) / len(words | _words(k)) >= 0.5
            elif d.monthly is not None and k.monthly is not None:
                same = abs(d.monthly - k.monthly) <= 0.02 * k.monthly and len(shared) >= 3
            else:
                same = False
            if same:
                k.also_on[d.site] = d.link
                k.comments += d.comments
                break
        else:
            kept.append(d)
    return kept


def shortlist(deals: list[Deal], cfg: Config, state: State) -> list[Deal]:
    """The deals for today's list: new to us, usable in Munich, hot enough (mydealz) or among the best of
    each blog by comments and discount."""
    new = [d for d in deals if not state.listed(d.id) and (not d.local or d.munich)]
    munich = [d for d in new if d.munich and d.heat >= MIN_LOCAL_TEMPERATURE]
    rest = [d for d in new if not d.munich]
    hot = sorted((d for d in rest if d.temperature is not None and d.temperature >= cfg.min_temperature),
                 key=lambda d: -d.heat)[: cfg.shortlist]
    blogs = []
    for site in {d.site for d in rest if d.temperature is None}:
        posts = sorted((d for d in rest if d.site == site),
                       key=lambda d: -(min(d.comments, 60) + 80 * d.discount + 10 * (d.price is not None)))
        blogs += posts[: cfg.blog_shortlist]
    return munich + hot + blogs


def run(cfg: Config, force: bool, dry_run: bool, use_ai: bool, keep_state: bool = False,
        use_publish: bool = True, use_web: bool = True) -> int:
    today, started = date.today(), datetime.now()
    state = State(cfg.data_dir / "state.json")
    if not force and state.ran_on(today):
        print(f"skip: already ran on {today}")
        return 0
    if not dry_run and not (cfg.telegram_token and cfg.telegram_chat_id):
        print("error: TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required (or use --dry-run)")
        return 1
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []

    # 1. Collect: the deals that became hot on mydealz since the last run, the newest Munich deals, and the
    #    posts of the deal blogs since the last run.
    last = state.last_run()
    since = max(last - timedelta(hours=1) if last else started - timedelta(hours=cfg.window_hours),
                started - timedelta(hours=MAX_WINDOW_HOURS))
    deals, complete, requests = collect(cfg, since, notes)
    print(f"collect: {len(deals)} deals since {since:%a %d %b %H:%M} ({requests} requests, "
          f"{(datetime.now() - started).seconds}s)")

    # 2. Shortlist.
    todays = shortlist(deals, cfg, state)
    by_site = ", ".join(f"{s} {sum(d.site == s for d in todays)}" for s in sorted({d.site for d in todays}))
    print(f"shortlist: {len(todays)} deals ({by_site}; {sum(d.munich for d in todays)} in Munich)")

    # 3. AI: value and fit. Deals rated on an earlier day keep their rating.
    for d in todays:
        if (old := state.rating(d.id)) is not None:
            d.from_state(old)
    to_rate = [d for d in todays if d.value is None]
    if use_ai and to_rate:
        started_ai = time.time()
        rated, errors = rate(to_rate, cfg, today)
        print(f"ai: {rated} of {len(to_rate)} deals rated ({time.time() - started_ai:.0f}s)")
        if errors:
            notes.append(f"the AI step failed for {len(to_rate) - rated} deals: they have a rating from the "
                         f"temperature and the discount only ({errors[0][:150]})")
        for d in to_rate:
            if d.value is not None:
                state.remember_rating(d.id, d.to_state())
    elif to_rate:
        notes.append("no AI step: the ratings are from the temperature and the discount only")

    # 4. Web check: Claude looks for the price of the same product at other shops, for the best deals.
    to_check = web.candidates(todays, cfg) if use_ai and use_web and cfg.web_checks else []
    if to_check:
        started_web = time.time()
        checked, errors = web.check(to_check, cfg, today)
        print(f"web: {checked} of {len(to_check)} deals checked ({time.time() - started_web:.0f}s)")
        if errors:
            notes.append(f"the web check failed for {len(to_check) - checked} deals ({errors[0][:150]})")
        for d in to_check:
            if d.checked:
                state.remember_rating(d.id, d.to_state())

    # 5. Rank.
    ranked = sorted(todays, key=lambda d: (-d.rating, -d.heat))
    # A deal with fit 0 (a topic in the "do not want" list of interests.md) is never a pick.
    picks = [d for d in ranked if d.rating >= cfg.min_rating and d.fit != 0][: cfg.max_picks]

    # 6. Page (site/public), published to Wasmer Edge unless this is a dry run.
    report_url = ""
    try:
        path = report.write(today, report.build(today, ranked, len(deals), notes, cfg, report.archive_days(today)))
        print(f"report: {path}")
        if not dry_run and use_publish and cfg.publish_report:
            started_pub = time.time()
            report_url = f"{publish()}/r/{today.isoformat()}/"
            print(f"report published: {report_url} ({time.time() - started_pub:.0f}s)")
    except Exception as e:
        notes.append(f"page not published ({e})")
        traceback.print_exc()

    # 7. Send.
    stats = f"{len(deals):,} new deals checked, the best {len(ranked)} rated"
    for text in build_message(today, picks, stats, notes, report_url):
        if dry_run:
            print(text, end="\n\n")
        else:
            send_telegram(cfg.telegram_token, cfg.telegram_chat_id, text)

    for d in ranked:
        if d.value is not None:
            state.mark_listed(d.id, today)
    scheduled = not force or state.ran_on(today)  # keep the record of today's scheduled run
    state.finish_run(today, started, scheduled=scheduled, complete=complete and not dry_run, deals=len(deals),
                     rated=len(ranked), picks=len(picks), notes=notes, requests=requests,
                     seconds=(datetime.now() - started).seconds)
    if not dry_run or keep_state:
        state.save()
    else:  # dry run: keep only the new ratings, so the next run does not ask the AI again
        saved_state = State(state.path)
        saved_state.data["rated"] = state.data["rated"]
        saved_state.save()
    saved = "" if not dry_run or keep_state else " (dry run: only the ratings saved)"
    print(f"done: {len(picks)} picks of {len(ranked)} rated deals in {(datetime.now() - started).seconds}s{saved}")
    return 0


def chat_id(cfg: Config) -> int:
    """Print the chat IDs of people who sent a message to the bot (setup helper)."""
    url = f"https://api.telegram.org/bot{cfg.telegram_token}/getUpdates"
    with urllib.request.urlopen(url, timeout=30) as resp:
        updates = json.load(resp).get("result", [])
    chats = {u["message"]["chat"]["id"]: u["message"]["chat"] for u in updates if "message" in u}
    if not chats:
        print("No messages yet. Send /start to the bot in Telegram, then run this again.")
    for cid, chat in chats.items():
        print(cid, chat.get("first_name") or chat.get("title") or "")
    return 0


def main(argv: list[str]) -> int:
    cfg = Config.from_env()
    cmd = argv[0] if argv else "run"
    if cmd == "run":
        return run(cfg, force="--force" in argv, dry_run="--dry-run" in argv, use_ai="--no-ai" not in argv,
                   keep_state="--keep-state" in argv, use_publish="--no-publish" not in argv,
                   use_web="--no-web" not in argv)
    if cmd == "chat-id":
        return chat_id(cfg)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
