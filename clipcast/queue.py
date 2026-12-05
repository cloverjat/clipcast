"""SQLite post queue: every (clip, platform) pair is a job, posted on a schedule."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    clip_path TEXT NOT NULL,
    platform TEXT NOT NULL,
    caption TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | posted | failed
    attempts INTEGER NOT NULL DEFAULT 0,
    not_before REAL NOT NULL DEFAULT 0,
    result_url TEXT DEFAULT '',
    error TEXT DEFAULT '',
    created_at REAL NOT NULL,
    UNIQUE(clip_path, platform)
);
"""
MAX_ATTEMPTS = 3


@dataclass
class Job:
    id: int
    clip_path: Path
    platform: str
    caption: str
    attempts: int


class PostQueue:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, timeout=30)
        self.db.executescript(SCHEMA)

    def add(self, clip_path: Path, platform: str, caption: str, interval_minutes: int) -> None:
        """Queue a post, spaced `interval_minutes` after the last one for the same platform."""
        row = self.db.execute(
            # count already-posted jobs too, so spacing holds across live-stream chunks
            "SELECT MAX(not_before) FROM jobs WHERE platform=? AND status IN ('pending','posted')", (platform,)
        ).fetchone()
        now = time.time()
        last = row[0] or 0
        not_before = max(now, last + interval_minutes * 60) if last else now
        self.db.execute(
            "INSERT OR IGNORE INTO jobs (clip_path, platform, caption, not_before, created_at) VALUES (?,?,?,?,?)",
            (str(clip_path), platform, caption, not_before, now),
        )
        self.db.commit()

    def due(self, now: float | None = None) -> list[Job]:
        now = now or time.time()
        rows = self.db.execute(
            "SELECT id, clip_path, platform, caption, attempts FROM jobs "
            "WHERE status='pending' AND not_before<=? ORDER BY not_before",
            (now,),
        ).fetchall()
        # at most one due job per platform per run, so spacing is respected
        seen, jobs = set(), []
        for r in rows:
            if r[2] in seen:
                continue
            seen.add(r[2])
            jobs.append(Job(r[0], Path(r[1]), r[2], r[3], r[4]))
        return jobs

    def mark_posted(self, job: Job, url: str) -> None:
        self.db.execute("UPDATE jobs SET status='posted', result_url=? WHERE id=?", (url, job.id))
        self.db.commit()

    def mark_failed(self, job: Job, error: str, retry_minutes: int = 30) -> None:
        attempts = job.attempts + 1
        status = "failed" if attempts >= MAX_ATTEMPTS else "pending"
        self.db.execute(
            "UPDATE jobs SET status=?, attempts=?, error=?, not_before=? WHERE id=?",
            (status, attempts, error[:1000], time.time() + retry_minutes * 60, job.id),
        )
        self.db.commit()

    def pending_count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM jobs WHERE status='pending'").fetchone()[0]

    def next_due_at(self) -> float | None:
        return self.db.execute("SELECT MIN(not_before) FROM jobs WHERE status='pending'").fetchone()[0]

    def summary(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for platform, status, n in self.db.execute(
            "SELECT platform, status, COUNT(*) FROM jobs GROUP BY platform, status"
        ):
            out.setdefault(platform, {})[status] = n
        return out
