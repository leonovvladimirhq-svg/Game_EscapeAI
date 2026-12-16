"""Командные бюллетени и общие итоги текущей игровой сессии."""

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path

import photo_gallery


POSTS = dict(enumerate(json.loads(
    Path(__file__).with_name("messenger-posts.json").read_text(encoding="utf-8")
), start=1))
OPTIONS = {"post": POSTS, "photo": photo_gallery.FRAMES}
KEYS = {
    "post": {number for number, post in POSTS.items() if "correction" in post},
    "photo": photo_gallery.GENERATED,
}
PICKS = 5
PASS = 4
RETRY_PRODUCT = 3
FIRST_ACT_TEST_TEAMS = 3


@dataclass(frozen=True)
class Progress:
    total: int
    submitted: int
    selected: frozenset
    eligible: bool
    leaders: tuple
    matches: int
    closed: bool
    retry: str

    @property
    def passed(self):
        return self.closed and self.matches >= PASS

    @property
    def can_vote(self):
        return self.eligible and not self.closed and not self.selected

    @property
    def can_retry(self):
        return self.eligible and self.closed and not self.passed and self.retry == "open"


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS team_ballots (
            preview INTEGER NOT NULL,
            round INTEGER NOT NULL,
            kind TEXT NOT NULL,
            token TEXT NOT NULL,
            choices TEXT NOT NULL,
            PRIMARY KEY (preview, round, kind, token)
        );
        CREATE TABLE IF NOT EXISTS voting_rosters (
            preview INTEGER NOT NULL,
            round INTEGER NOT NULL,
            kind TEXT NOT NULL,
            tokens TEXT NOT NULL,
            PRIMARY KEY (preview, round, kind)
        );
    """)


def scope(game, kind):
    return game["preview"], game["number"], kind


def test_team_count(game):
    return FIRST_ACT_TEST_TEAMS if not game["preview"] else 0


def frozen_roster(db, game, kind):
    frozen = db.execute("""
        SELECT tokens FROM voting_rosters WHERE preview = ? AND round = ? AND kind = ?
    """, scope(game, kind)).fetchone()
    return set(json.loads(frozen["tokens"])) if frozen else None


def roster(db, game, kind):
    frozen = frozen_roster(db, game, kind)
    if frozen is not None:
        return frozen, True
    rows = db.execute("""
        SELECT token FROM trader_teams
        WHERE preview = ? AND round = ? AND started > 0 AND active = 1
    """, scope(game, kind)[:2])
    active = {row["token"] for row in rows}
    if kind == "photo" and test_team_count(game):
        post_roster = frozen_roster(db, game, "post")
        if not post_roster:
            return set(), False
        eligible = post_roster & (active | ballots(db, game, kind, post_roster).keys())
        return eligible or active, False
    return active, False


def ballots(db, game, kind, tokens):
    rows = db.execute("""
        SELECT token, choices FROM team_ballots WHERE preview = ? AND round = ? AND kind = ?
        ORDER BY rowid
    """, scope(game, kind))
    return {row["token"]: json.loads(row["choices"]) for row in rows if row["token"] in tokens}


def progress(db, game, kind, token=None):
    tokens, closed = roster(db, game, kind)
    votes = ballots(db, game, kind, tokens)
    leaders = ()
    if closed:
        counts = Counter(number for choices in votes.values() for number in choices)
        leaders = tuple(sorted(counts.items(), key=lambda row: (-row[1], row[0]))[:PICKS])
    order = db.execute("""
        SELECT status FROM trader_orders WHERE token = ? AND product = ?
    """, (token, RETRY_PRODUCT)).fetchone() if kind == "photo" and token in tokens else None
    total = test_team_count(game) if not closed and (kind == "post" or not tokens) else 0
    return Progress(
        total or len(tokens),
        len(votes), frozenset(votes.get(token, ())), token in tokens,
        leaders, sum(number in KEYS[kind] for number, _ in leaders), closed,
        order["status"] if order else "",
    )


def finalize(db, game, kind):
    tokens, closed = roster(db, game, kind)
    if not tokens or closed:
        return
    votes = ballots(db, game, kind, tokens)
    limit = test_team_count(game)
    if kind == "post" and limit:
        if len(votes) < limit:
            return
        tokens = set(list(votes)[:limit])
    if tokens <= votes.keys():
        db.execute("""
            INSERT INTO voting_rosters (preview, round, kind, tokens) VALUES (?, ?, ?, ?)
        """, (*scope(game, kind), json.dumps(sorted(tokens))))


def submit(db, game, kind, token, values, attempt):
    possible = {str(number): number for number in OPTIONS[kind]}
    selected = {possible[value] for value in values if value in possible}
    if len(values) != PICKS or len(selected) != PICKS:
        return "pick-five"
    state = progress(db, game, kind, token)
    choices = json.dumps(sorted(selected))
    if attempt == "1" and state.can_vote:
        db.execute("""
            INSERT INTO team_ballots (preview, round, kind, token, choices)
            VALUES (?, ?, ?, ?, ?)
        """, (*scope(game, kind), token, choices))
        finalize(db, game, kind)
        return "submitted"
    if attempt == "2" and kind == "photo" and state.can_retry:
        db.execute("""
            UPDATE trader_orders SET status = 'used'
            WHERE token = ? AND product = ? AND status = 'open'
        """, (token, RETRY_PRODUCT))
        db.execute("""
            UPDATE team_ballots SET choices = ?
            WHERE preview = ? AND round = ? AND kind = ? AND token = ?
        """, (choices, *scope(game, kind), token))
        return "submitted"
    return "unavailable"
