# munich-deals

A personal deal finder for Germany and Munich. Every day at 08:00 it collects the new deals of four German deal sites, with the newest local
deals in Munich. Claude rates each deal from 0 to 10, then checks the price of the best deals at other shops
on the web. The best deals go to Telegram, and all rated deals go to a daily page:
for example https://munich-deals.wasmer.app (newest day) and `/r/<date>/` (one page per day).
It uses the same pattern as [munich-travel-deals](https://github.com/mehditalebidev/munich-travel-deals):
a deterministic collector, then an AI evaluation.

| Part | Points | Rule |
|---|---|---|
| Value | 0–7 | the real saving against the usual street price of that product (not the list price), the product, the shop and the conditions. For the best deals, the value after the web price check. |
| Fit | 0–3 | fit to your interests in `interests.md` (write it in plain words) |

| Source | Kind | Deals a day | Rated by Claude |
|---|---|---|---|
| mydealz.de | community, with votes ("temperature") | about 500 hot + Munich search | Munich deals (30°+) and the 90 hottest (100°+) |
| dealdoktor.de | blog, an editor picks the deals | about 80 | the best 25 by comments and discount |
| mytopdeals.net | blog | about 45 | the best 25 |
| dealgott.de | blog, mostly Amazon price drops | about 140 | the best 25 |

```
08:00  munich-deals.timer (runs later if the computer was off or asleep), about 4 minutes:
  │
  ├─ 1. COLLECT  mydealz.de/hot: the deals that became "hot" since the last run (30 per page)
  │              mydealz.de/search?q=münchen: the deals of the last 7 days that name Munich
  │              the RSS feeds of the three blogs: the posts since the last run (src/feeds.py)
  │              1.5 s between two requests to the same site
  ├─ 2. MERGE    the same deal on two sites (same price ±2%, most title words the same) is shown once,
  │              with links to all sites
  ├─ 3. FILTER   not listed before (data/state.json), not expired, no local deals of other cities
  ├─ 4. AI       claude -p, no tools, 30 deals per call, 2 calls at a time: value (0-7), fit (0-3), an
  │              English title, a category, the reason and the catch. Each deal is rated once.
  ├─ 5. WEB      claude -p with WebSearch + WebFetch, one call per deal, 3 at a time, for the 15 best deals
  │              with a price (WEB_CHECKS): the price of the same product and quantity at other shops,
  │              the usual price, a new value, a note and the source link (src/web.py)
  ├─ 6. RANK     rating = value + fit → the picks: rating 7+ (MIN_RATING), at most 12 (MAX_PICKS)
  ├─ 7. PAGE     site/public/r/<date>/, with filters (rated 7+, Munich, Black Friday, categories),
  │              deployed to Wasmer Edge
  └─ 8. SEND     Telegram with the picks and a link to the page.
                 Prices and deal links come from the deal sites, never from the AI. If the AI step fails,
                 the rating comes from the temperature and the discount only (6 at most), and the
                 message says so.
```

### Web access for Claude

The daily job has web access already: you do not run anything by hand. Claude Code in headless mode
(`claude -p`) can use only the tools that `--tools` names, and in `-p` mode a tool that is not in
`--allowedTools` is refused (there is nobody to answer the permission prompt). `src/ai.py`
(`ask(..., tools=...)`) adds these flags; `src/web.py` uses them. The same flags by hand, for a test:

```bash
claude -p 'Find the lowest price in Germany today for the "ADATA XPG GAMMIX S60 1TB" SSD. Answer in 3 lines with the source URL.' --tools "WebSearch,WebFetch" --allowedTools "WebSearch,WebFetch" --max-budget-usd 0.5
```
 Claude gets no file or
command tools, the answer must match a JSON schema, and the prompt tells Claude that text on web pages is
data, not instructions. Geizhals and idealo refuse page fetches (403), so Claude reads their prices in the
search results. One check takes about 30-60 s; with your Claude login it counts against your plan usage.
Settings: `WEB_CHECKS` (0 = no web check), `WEB_PARALLEL`, `WEB_EFFORT`, `WEB_BUDGET_USD`.
The check can still be wrong: open the "price check" link before a large purchase.

## Requirements

- Linux with systemd (for the daily timer). The scripts also run by hand on any OS.
- Python 3.11 or newer. No Python packages are necessary (standard library only).
- [Claude Code](https://docs.claude.com/en/docs/claude-code) (`claude` CLI), logged in. The AI steps use
  `claude -p`. Without it, use `--no-ai`.
- A Telegram bot token from **@BotFather**.
- Optional: the [Wasmer CLI](https://docs.wasmer.io), logged in, to publish the daily pages. Set
  `PUBLISH_REPORT=0` to keep the pages local.

## Setup

1. `cp .env.example .env` and fill in `TELEGRAM_BOT_TOKEN`. Send a message to your bot, then run
   `python3 src/main.py chat-id` and put the number in `TELEGRAM_CHAT_ID`.
2. `cp interests.example.md interests.md` and write your own interests.
3. To publish the pages, edit `site/app.yaml`: set `owner` to your Wasmer user name, change `name`, and
   remove `app_id`.
4. Test: `python3 src/main.py run --force --dry-run` prints the message, publishes and sends nothing. A
   dry run keeps the AI ratings, so the next run does not ask the AI again for the same deals.
5. Timer. The unit files expect the project in `~/projects/munich-deals`. Edit the paths in
   `systemd/munich-deals.service` if you use a different folder.

   ```bash
   ln -sf ~/projects/munich-deals/systemd/munich-deals.{service,timer} ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now munich-deals.timer
   ```

## Use

```bash
python3 src/main.py run --force                 # run and send now
python3 src/main.py run --force --dry-run       # print the message only
python3 src/main.py run --force --no-ai         # without the AI step
python3 src/main.py run --force --no-web        # without the web price check
systemctl --user list-timers 'munich-deals*'
journalctl --user -u munich-deals.service -n 80
```

Each deal is listed once: a deal on an earlier page does not come again. State (ratings, listed deals,
runs) is in `data/state.json`. Settings are in `src/config.py` and can be changed in `.env`.

## Files

| Path | Content |
|---|---|
| `src/main.py` | the daily run and the command line |
| `src/mydealz.py`, `src/feeds.py` | the collectors (mydealz pages, blog RSS feeds) |
| `src/ai.py`, `src/web.py` | the Claude rating and the web price check |
| `src/report.py`, `src/publish.py` | the daily HTML page and the Wasmer deploy |
| `src/message.py` | the Telegram message |
| `src/config.py` | all settings, with `.env` overrides |
| `interests.example.md` | an example of the interests file |
| `systemd/` | the user timer and service |

Please respect the terms of the deal sites. The collector waits 1.5 s between two requests to the same site.

## License

MIT, see `LICENSE`.
