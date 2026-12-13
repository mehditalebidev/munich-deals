"""Persistent state in one JSON file: the deals rated before (each deal is rated once), the deals listed
before (each deal is listed once), and the runs."""

import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

KEEP_DAYS = 45


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data = {"rated": {}, "listed": {}, "runs": {}}
        if path.is_file():
            self.data.update(json.loads(path.read_text()))

    def save(self) -> None:
        cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
        self.data["rated"] = {k: v for k, v in self.data["rated"].items() if v.get("rated_on", "") >= cutoff}
        self.data["listed"] = {k: v for k, v in self.data["listed"].items() if v >= cutoff}
        self.data["runs"] = {k: v for k, v in self.data["runs"].items() if k >= cutoff}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True, ensure_ascii=False))
        os.replace(tmp, self.path)

    def ran_on(self, day: date) -> bool:
        return bool(self.data["runs"].get(day.isoformat(), {}).get("scheduled"))

    def last_run(self) -> datetime | None:
        """Start of the last run that read the whole window."""
        starts = [v["started"] for v in self.data["runs"].values() if v.get("complete") and v.get("started")]
        return datetime.fromisoformat(max(starts)) if starts else None

    def rating(self, deal_id: str) -> dict | None:
        return self.data["rated"].get(deal_id)

    def remember_rating(self, deal_id: str, rating: dict) -> None:
        self.data["rated"][deal_id] = rating

    def listed(self, deal_id: str) -> bool:
        return deal_id in self.data["listed"]

    def mark_listed(self, deal_id: str, day: date) -> None:
        self.data["listed"].setdefault(deal_id, day.isoformat())

    def finish_run(self, day: date, started: datetime, scheduled: bool, **info) -> None:
        self.data["runs"][day.isoformat()] = {"started": started.isoformat(timespec="seconds"),
                                              "scheduled": scheduled, **info}
