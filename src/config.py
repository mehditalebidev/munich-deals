"""Settings from environment variables. The .env file in the project root fills in missing values."""

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


@dataclass
class Config:
    telegram_token: str = ""
    telegram_chat_id: str = ""
    data_dir: Path = ROOT / "data"
    interests_file: Path = ROOT / "interests.md"
    max_pages: int = 40            # mydealz "hot" pages (30 deals each) per run, at most
    window_hours: float = 26       # first run: deals that became hot in this many hours
    local_days: int = 7            # Munich search: deals published in this many days
    request_delay: float = 1.5     # seconds between two mydealz requests
    min_temperature: float = 100   # mydealz community "temperature": the AI rates deals at this or more
    shortlist: int = 90            # mydealz deals rated by the AI each day (Munich deals come in addition)
    blogs: str = "DealDoktor,MyTopDeals,Dealgott"  # deal blogs to read (feeds.py)
    blog_shortlist: int = 25       # deals of each blog rated by the AI each day
    web_checks: int = 15           # the best deals: Claude checks their price on the web (0: no web check)
    web_parallel: int = 3          # web checks at the same time
    web_effort: str = "low"
    web_budget_usd: float = 0.5    # spending limit of one web check (--max-budget-usd)
    batch_size: int = 30           # deals in one claude -p call
    max_picks: int = 12            # deals in the Telegram message
    min_rating: float = 7.0        # a pick needs this rating of 10
    publish_report: bool = True    # deploy site/ to Wasmer Edge after each run
    claude_bin: str = "claude"
    claude_model: str = ""         # empty: the default model of your Claude Code login
    claude_effort: str = "medium"

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()
        return cls(
            telegram_token=_env("TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=_env("TELEGRAM_CHAT_ID", ""),
            data_dir=Path(_env("DATA_DIR", str(ROOT / "data"))),
            interests_file=Path(_env("INTERESTS_FILE", str(ROOT / "interests.md"))),
            max_pages=int(_env("MAX_PAGES", "40")),
            window_hours=float(_env("WINDOW_HOURS", "26")),
            local_days=int(_env("LOCAL_DAYS", "7")),
            request_delay=float(_env("REQUEST_DELAY", "1.5")),
            min_temperature=float(_env("MIN_TEMPERATURE", "100")),
            shortlist=int(_env("SHORTLIST", "90")),
            blogs=_env("BLOGS", "DealDoktor,MyTopDeals,Dealgott"),
            blog_shortlist=int(_env("BLOG_SHORTLIST", "25")),
            web_checks=int(_env("WEB_CHECKS", "15")),
            web_parallel=int(_env("WEB_PARALLEL", "3")),
            web_effort=_env("WEB_EFFORT", "low"),
            web_budget_usd=float(_env("WEB_BUDGET_USD", "0.5")),
            batch_size=int(_env("BATCH_SIZE", "30")),
            max_picks=int(_env("MAX_PICKS", "12")),
            min_rating=float(_env("MIN_RATING", "7")),
            publish_report=_env("PUBLISH_REPORT", "1") == "1",
            claude_bin=_env("CLAUDE_BIN", "claude"),
            claude_model=_env("CLAUDE_MODEL", ""),
            claude_effort=_env("CLAUDE_EFFORT", "medium"),
        )
