"""Ночной магазин, награды и объявления рабочего стола."""

from contextlib import closing
from http.cookies import CookieError, SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit


BASE = "/api/trader"
PRODUCTS = ("Товар 1", "Товар 2", "Товар 3", "Товар 4")
PRICE = 1
DAY = 50 * 60
NIGHT = 10 * 60
REWARD_TEXT = {
    "age": "угадала возраст торговца",
    "desktop": "нашла пасхалку на рабочем столе",
}


def shop_html():
    cards = "".join(
        f'<article class="shop-product"><h4>{title}</h4>'
        f'<span><i class="ram-icon" aria-hidden="true"></i> {PRICE} ОЗУ</span>'
        f'<button type="button" data-buy="{index}" aria-label="Купить: {title}">Купить</button></article>'
        for index, title in enumerate(PRODUCTS, 1)
    )
    return f"""
        <p class="quiet-note" id="shop-closed">Магазин открывается ночью, после окончания дня.</p>
        <div class="shop" id="shop-open" hidden>
          <section class="shop-merchant" aria-labelledby="merchant-name">
            <img src="/robot-torgovets.webp" alt="Робот из планок памяти под настольной лампой">
            <div class="shop-dialogue">
              <h3 id="merchant-name">Робот-торговец</h3>
              <p>О, покупатели! Обожаю планки оперативной памяти.
                Приносите их мне, а я поделюсь секретами, сведениями и новыми возможностями.</p>
              <button type="button" id="ask-merchant" aria-controls="merchant-question"
                      aria-expanded="false">Вам что-нибудь нужно?</button>
              <div id="merchant-question" hidden>
                <p>Я забыл, сколько мне лет. В памяти только номер партии. Угадаете?</p>
                <details id="age-details">
                  <summary>Угадайте возраст</summary>
                  <form id="age-form">
                    <label for="age-guess">От 1 до 1000 лет</label>
                    <div class="shop-form-row">
                      <input id="age-guess" type="number" min="1" max="1000" required>
                      <button type="submit">Проверить</button>
                    </div>
                  </form>
                </details>
              </div>
              <p id="age-message" role="status" hidden></p>
            </div>
          </section>
          <section aria-labelledby="shop-assortment">
            <h3 id="shop-assortment">Товары</h3>
            <div class="shop-products">{cards}</div>
            <p id="purchase-message" role="status" hidden></p>
          </section>
        </div>
    """


def connect():
    directory = Path(os.environ.get("STATE_DIRECTORY") or Path(__file__).resolve().parent)
    db = sqlite3.connect(directory / "trader.sqlite3")
    db.row_factory = sqlite3.Row
    with db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS trader_teams (
                token TEXT PRIMARY KEY, preview INTEGER NOT NULL,
                started REAL NOT NULL, nickname TEXT
            );
            CREATE TABLE IF NOT EXISTS trader_rewards (
                id INTEGER PRIMARY KEY, token TEXT NOT NULL, source TEXT NOT NULL,
                UNIQUE(token, source)
            );
            CREATE TABLE IF NOT EXISTS trader_purchases (
                token TEXT NOT NULL, product INTEGER NOT NULL, price INTEGER NOT NULL,
                PRIMARY KEY(token, product)
            );
            CREATE TABLE IF NOT EXISTS team_messages (
                id INTEGER PRIMARY KEY,
                token TEXT NOT NULL,
                body TEXT NOT NULL
            );
        """)
    return db


def phase(team, now):
    if not team["started"]:
        return "setup", None
    remaining = team["started"] + DAY - now
    if team["preview"]:
        return "night", None
    if remaining > 0:
        return "day", remaining
    if remaining + NIGHT > 0:
        return "night", remaining + NIGHT
    return "waiting", 0


def wallet(db, token):
    rewards = [row[0] for row in db.execute(
        "SELECT source FROM trader_rewards WHERE token = ?", (token,)
    )]
    purchases = list(db.execute(
        "SELECT product, price FROM trader_purchases WHERE token = ?", (token,)
    ))
    return rewards, [row["product"] for row in purchases], len(rewards) - sum(
        row["price"] for row in purchases
    )


def team_name(data):
    name = data.get("nickname")
    if not isinstance(name, str):
        return None
    name = name.strip()
    return name if re.fullmatch(r"[\w .-]{1,24}", name) and any(c.isalnum() for c in name) else None


def apply_action(db, team, action, data):
    token = team["token"]

    if action in ("guess", "buy") and phase(team, time.time())[0] != "night":
        return "closed"
    if action == "guess":
        age = data.get("age")
        if type(age) is not int or not 1 <= age <= 1000:
            return "invalid_age"
        if age != 67:
            return "wrong_age"
    if action in ("guess", "discover"):
        if not team["nickname"]:
            return "name_required"
        source = "age" if action == "guess" else "desktop"
        inserted = db.execute(
            "INSERT OR IGNORE INTO trader_rewards (token, source) VALUES (?, ?)", (token, source)
        )
        return "rewarded" if inserted.rowcount else "already_rewarded"
    if action == "buy":
        product = data.get("product")
        if type(product) is not int or not 1 <= product <= len(PRODUCTS):
            return "invalid_product"
        _, purchased, balance = wallet(db, token)
        if product in purchased:
            return "already_bought"
        if balance < PRICE:
            return "insufficient"
        db.execute(
            "INSERT INTO trader_purchases (token, product, price) VALUES (?, ?, ?)",
            (token, product, PRICE),
        )
        return "bought"
    return "ok"


def chat_view(db, team, post, data):
    if team is None or not team["nickname"] or not team["started"]:
        return {"result": "start_required", "team": None, "messages": []}
    result = "ok"
    if post:
        body = data.get("message")
        if not isinstance(body, str) or not 1 <= len(body.strip()) <= 250:
            result = "invalid_message"
        else:
            body = body.strip().encode("utf-8", errors="replace").decode("utf-8")
            db.execute("INSERT INTO team_messages (token, body) VALUES (?, ?)", (team["token"], body))
    rows = db.execute("""
        SELECT m.id, m.body, t.nickname
        FROM team_messages AS m JOIN trader_teams AS t ON t.token = m.token
        WHERE t.preview = ? ORDER BY m.id DESC LIMIT 50
    """, (team["preview"],)).fetchall()
    return {"result": result, "team": team["nickname"], "messages": [dict(row) for row in reversed(rows)]}


def view(db, team, preview, result):
    state = {"result": result, "total": len(REWARD_TEXT), "team": None, "events": []}
    if team is None:
        return state
    current_phase, remaining = phase(team, time.time())
    rewards, purchased, balance = wallet(db, team["token"])
    events = db.execute("""
        SELECT r.id, r.source, t.nickname
        FROM trader_rewards AS r JOIN trader_teams AS t ON t.token = r.token
        WHERE t.preview = ? ORDER BY r.id DESC LIMIT 50
    """, (preview,))
    state["events"] = [
        {"id": row["id"], "text": f'Команда «{row["nickname"]}» {REWARD_TEXT[row["source"]]} и получила планку ОЗУ.'}
        for row in events
    ]
    state["team"] = {
        "nickname": team["nickname"], "phase": current_phase, "remaining": remaining,
        "rewards": rewards, "purchased": purchased, "balance": balance,
    }
    return state


def serve(handler, *, post=False):
    request = urlsplit(handler.path)
    action = request.path[len(BASE) + 1:]
    allowed = ("start", "name", "guess", "discover", "buy", "chat") if post else ("state", "chat")
    if action not in allowed:
        handler.send_error(404)
        return
    preview = int(parse_qs(request.query).get("preview") == ["1"])
    cookie_name = "trader_preview" if preview else "trader_team"
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get("Cookie", ""))
    except CookieError:
        cookies = SimpleCookie()
    token = cookies[cookie_name].value if cookie_name in cookies else ""
    data = {}
    if post:
        length = handler.headers.get("Content-Length", "")
        if (
            handler.headers.get_content_type() != "application/json"
            or not re.fullmatch(r"[0-9]{1,4}", length) or int(length) > 4096
        ):
            handler.send_error(400)
            return
        try:
            data = json.loads(handler.rfile.read(int(length)))
        except (ValueError, RecursionError):
            handler.send_error(400)
            return
        if not isinstance(data, dict):
            handler.send_error(400)
            return

    cookie = None
    with closing(connect()) as db, db:
        if post:
            # Проверка баланса, выдача наград и запись покупки выполняются под одной блокировкой.
            db.execute("BEGIN IMMEDIATE")
        select_team = "SELECT * FROM trader_teams WHERE token = ? AND preview = ?"
        team = db.execute(select_team, (token, preview)).fetchone()
        result = "ok"
        if action == "chat":
            state = chat_view(db, team, post, data)
        else:
            if action == "name":
                name = team_name(data)
                if name is None:
                    result = "invalid_name"
                elif team is None:
                    token = secrets.token_hex(16)
                    db.execute(
                        "INSERT INTO trader_teams (token, preview, started, nickname) VALUES (?, ?, 0, ?)",
                        (token, preview, name),
                    )
                    cookie = f"{cookie_name}={token}; Path={BASE}; HttpOnly; SameSite=Strict; Max-Age=2592000"
                    if handler.headers.get("X-Forwarded-Proto") == "https":
                        cookie += "; Secure"
                elif team["nickname"] is None:
                    db.execute("UPDATE trader_teams SET nickname = ? WHERE token = ?", (name, token))
            elif action == "start":
                if team is None or not team["nickname"]:
                    result = "name_required"
                elif not team["started"]:
                    db.execute("UPDATE trader_teams SET started = ? WHERE token = ?", (time.time(), token))
            elif post:
                result = apply_action(db, team, action, data) if team and team["started"] else "start_required"
            if post:
                team = db.execute(select_team, (token, preview)).fetchone()
            state = view(db, team, preview, result)
    handler.send_resource(json.dumps(state).encode(), "application/json", True, cookie=cookie)
