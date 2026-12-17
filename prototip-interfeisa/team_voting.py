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
    disputed: tuple = ()
    slots: int = 0
    runoff: int = 0
    voted: bool = False
    waiting_lock: bool = False

    @property
    def passed(self):
        return self.closed and not self.disputed and self.matches >= PASS

    @property
    def can_vote(self):
        return self.eligible and not self.closed and not self.selected

    @property
    def can_retry(self):
        return self.eligible and self.closed and not self.disputed and not self.passed and self.retry == "open"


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


def participants(db, game, stage=""):
    return {row["token"] for row in db.execute("""
        SELECT token FROM trader_teams WHERE preview=? AND round=? AND active=1
        AND nickname IS NOT NULL AND (started>0 OR ?)
        AND (?='' OR skip_stage<>?)
    """, (game["preview"], game["number"], game["locked"], stage, stage))}


def frozen_roster(db, game, kind):
    frozen = db.execute("""
        SELECT tokens FROM voting_rosters WHERE preview = ? AND round = ? AND kind = ?
    """, scope(game, kind)).fetchone()
    return set(json.loads(frozen["tokens"])) if frozen else None


def roster(db, game, kind):
    frozen = frozen_roster(db, game, kind)
    if frozen is not None:
        return frozen, True
    if kind == "photo" and not game["preview"] and not frozen_roster(db, game, "post"):
        return set(), False
    active = participants(db, game)
    return participants(db, game, kind) | ballots(db, game, kind, active).keys(), False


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
    disputed, slots, voted = (), 0, False
    turn = game["runoff"]
    if closed and kind == "photo" and not game["preview"]:
        cutoff = leaders[-1][1]
        tied = tuple(sorted(n for n, count in counts.items() if count == cutoff))
        fixed = [row for row in leaders if row[1] > cutoff]
        slots = PICKS - len(fixed)
        certain = sum(n in KEYS[kind] for n, _ in fixed)
        good = len(set(tied) & KEYS[kind])
        least = certain + max(0, slots - (len(tied) - good))
        most = certain + min(slots, good)
        if len(tied) > slots and least < PASS <= most:
            stage = f"tie-{turn}"
            frozen = frozen_roster(db, game, stage)
            voters = frozen or participants(db, game, stage)
            extra = ballots(db, game, stage, frozen or participants(db, game))
            voters.update(extra)
            tally = Counter({n: 0 for n in tied})
            for choices in extra.values():
                tally.update(choices)
            ranked = sorted(tied, key=lambda n: -tally[n])
            if not extra or voters - extra.keys() or tally[ranked[slots-1]] == tally[ranked[slots]]:
                disputed = tied
                voted = token in extra
                tokens, votes = voters, extra
                leaders = tuple(fixed)
            else:
                leaders = tuple(fixed + [(n, cutoff) for n in ranked[:slots]])
    return Progress(
        len(tokens), len(votes), frozenset(votes.get(token, ())), token in tokens,
        leaders, sum(number in KEYS[kind] for number, _ in leaders), closed,
        order["status"] if order else "", disputed, slots, turn, voted, not game["locked"] and not game["preview"],
    )


def finalize(db, game, kind):
    if not game["preview"] and not game["locked"]:
        return
    tokens, closed = roster(db, game, kind)
    if not closed and tokens and tokens <= ballots(db, game, kind, tokens).keys():
        db.execute("""
            INSERT INTO voting_rosters (preview, round, kind, tokens) VALUES (?, ?, ?, ?)
        """, (*scope(game, kind), json.dumps(sorted(tokens))))
    if kind == "photo":
        state = progress(db, game, kind)
        stage = f"tie-{state.runoff}"
        if state.closed and not state.disputed and not frozen_roster(db, game, stage):
            extra = ballots(db, game, stage, participants(db, game))
            if extra:
                db.execute("INSERT INTO voting_rosters VALUES (?,?,?,?)",
                           (*scope(game, stage), json.dumps(sorted(extra))))
        if state.disputed and state.total and state.submitted == state.total:
            db.execute("UPDATE game_rounds SET runoff=runoff+1 WHERE preview=?", (game["preview"],))


def submit_runoff(db, game, token, values, attempt):
    state = progress(db, game, "photo", token)
    allowed = {str(n) for n in state.disputed}
    if (not allowed or not state.eligible or state.voted or attempt != f"tie-{state.runoff}"
            or len(values) != state.slots or len(set(values)) != state.slots or not set(values) <= allowed):
        return "unavailable"
    db.execute("INSERT INTO team_ballots VALUES (?,?,?,?,?)",
               (*scope(game, attempt), token, json.dumps(list(map(int, values)))))
    finalize(db, game, "photo")
    return "submitted"


def submit(db, game, kind, token, values, attempt):
    if kind == "photo" and attempt.startswith("tie-"):
        return submit_runoff(db, game, token, values, attempt)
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
        db.execute("UPDATE game_rounds SET runoff=runoff+1 WHERE preview=?", (game["preview"],))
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
