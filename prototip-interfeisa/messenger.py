"""Отдельный мессенджер первого дня и общее демоголосование."""

from contextlib import closing
from html import escape
from http.cookies import CookieError, SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from urllib.parse import parse_qs, urlencode, urlsplit

import trader
import photo_gallery


POSTS = dict(enumerate(json.loads(
    Path(__file__).with_name("messenger-posts.json").read_text(encoding="utf-8")
), start=1))
AI_POSTS = {number for number, post in POSTS.items() if "correction" in post}
TOP_SIZE = len(AI_POSTS)
VOTING_ROUND = "archive-2016"
PHOTOS = trader.PHOTO_TIMES
PHOTO_TIME = trader.PHOTO_REFERENCE
PAGES = {
    "investigation": "Расследование",
    "evidence": "Улики",
    "channel": "Закрытый канал",
    "teams": "Чат команд",
}
BASE = "/messenger"


def connect():
    state_dir = os.environ.get("STATE_DIRECTORY")
    directory = Path(state_dir) if state_dir else Path(__file__).resolve().parent
    db = sqlite3.connect(directory / "messenger.sqlite3")
    db.execute("""
        CREATE TABLE IF NOT EXISTS players (
            token TEXT PRIMARY KEY,
            unlocked INTEGER NOT NULL DEFAULT 0
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS messenger_votes (
            round TEXT NOT NULL,
            token TEXT NOT NULL,
            post INTEGER NOT NULL,
            PRIMARY KEY (round, token)
        )
    """)
    return db


def player_token(handler, name):
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get("Cookie", ""))
    except CookieError:
        return None
    cookie = cookies.get(name)
    if cookie and re.fullmatch(r"[a-f0-9]{32}", cookie.value):
        return cookie.value
    return None


def page_url(page, preview, **query):
    if preview:
        query["preview"] = 1
    return f"{BASE}/{page}" + (f"?{urlencode(query)}" if query else "")


def round_keys(game):
    if game["number"] == 1 and not game["preview"]:
        return "messenger_player", VOTING_ROUND
    scope = f'{game["preview"]}_{game["number"]}'
    return f"messenger_player_{scope}", f"{VOTING_ROUND}-{scope}"


def redirect(handler, page, notice="", *, preview=False):
    path = page_url(page, preview, **({"notice": notice} if notice else {}))
    handler.send_response(303)
    handler.send_header("Location", path)
    handler.send_header("Content-Length", "0")
    handler.end_headers()


def submit(handler):
    request = urlsplit(handler.path)
    action = request.path
    if action not in (f"{BASE}/vote", f"{BASE}/photo"):
        handler.send_error(404)
        return
    preview = int(parse_qs(request.query).get("preview") == ["1"])
    length = handler.headers.get("Content-Length", "")
    if (
        not re.fullmatch(r"[0-9]{1,3}", length) or int(length) > 256
        or handler.headers.get_content_type() != "application/x-www-form-urlencoded"
    ):
        handler.send_error(400)
        return
    form = parse_qs(handler.rfile.read(int(length)).decode("ascii", errors="replace"))
    choice = form.get("choice", [""])[0]
    with closing(trader.connect()) as game_db, game_db, closing(connect()) as db, db:
        game_db.execute("BEGIN IMMEDIATE")
        game = trader.game_round(game_db, preview)
        name, voting = round_keys(game)
        token = player_token(handler, name)
        if not token:
            redirect(handler, "evidence" if action.endswith("/photo") else "investigation", preview=preview)
            return
        team = trader.select_team(game_db, trader.team_cookie(handler, preview)[2], game)
        if action.endswith("/vote"):
            post = next((post for post in POSTS if str(post) == choice), None)
            if post is None:
                page, notice = "investigation", "choose-post"
            else:
                db.execute("""
                    INSERT INTO messenger_votes (round, token, post)
                    SELECT ?, token, ? FROM players WHERE token = ?
                    ON CONFLICT (round, token) DO NOTHING
                """, (voting, post, token))
                page, notice = "investigation", "voted"
        elif team and team["started"]:
            photo = next((photo for photo in PHOTOS if str(photo) == choice), None)
            result = trader.save_photo_attempt(game_db, team["token"], 1, photo) if photo else "invalid_photo"
            page, notice = ("channel", "unlocked") if result == "correct" else ("evidence", "photo-used")
        elif any(str(photo) == choice and time == PHOTO_TIME for photo, time in PHOTOS.items()):
            db.execute("UPDATE players SET unlocked = 1 WHERE token = ?", (token,))
            page, notice = "channel", "unlocked"
        else:
            page, notice = "evidence", "try-again"
    redirect(handler, page, notice, preview=preview)


def results_html(db, voting, preview):
    ranking = db.execute("""
        SELECT post, COUNT(*) AS votes FROM messenger_votes
        WHERE round = ? GROUP BY post ORDER BY votes DESC, post ASC
    """, (voting,)).fetchall()
    if not ranking:
        return "<p>Голосов пока нет.</p>"
    cutoff = ranking[min(len(ranking), TOP_SIZE) - 1][1]
    leaders = [(post, votes) for post, votes in ranking if votes >= cutoff]
    matches = sum(post in AI_POSTS for post, _ in leaders)
    rows = []
    for number, votes in leaders:
        post = POSTS[number]
        source = post["source"]
        verdict = "Пост ИИ" if number in AI_POSTS else "По архивной публикации"
        correction = escape(post.get("correction", ""))
        url = escape(source["url"], quote=True)
        rows.append(f"""
            <tr><th scope="row">Пост №{number}</th><td>{votes}</td>
              <td><strong>{verdict}</strong>
                <small>{correction} <a href="{url}" target="_blank" rel="noopener">Источник</a></small>
              </td>
            </tr>
        """)
    return f"""
        <section class="summary" aria-labelledby="results-title">
          <h2 id="results-title">Проверка лидеров</h2>
          <p>Постов ИИ среди лидеров: {matches} из {len(AI_POSTS)}.
            Всего голосов: {sum(votes for _, votes in ranking)}.</p>
          <table><thead><tr><th>Пост</th><th>Голоса</th><th>Проверка</th></tr></thead>
            <tbody>{"".join(rows)}</tbody></table>
          <a class="action" href="{escape(page_url('investigation', preview, results=1))}">Обновить итоги</a>
        </section>
    """


def investigation(vote, results, preview):
    cards = []
    for number, post in POSTS.items():
        avatar = f'<span class="avatar tone-{number % 4}" aria-hidden="true">{number:02}</span>'
        content = (f'<span class="post-copy"><strong>{escape(post["title"])}</strong>'
                   f'<span>{escape(post["text"])}</span></span>')
        if vote is None:
            card = (f'<label class="post">{avatar}{content}'
                    f'<input required type="radio" name="choice" value="{number}"></label>')
        else:
            mark = '<span class="your-vote">Твой голос</span>' if number == vote else ""
            card = f'<article class="post">{avatar}{content}{mark}</article>'
        cards.append(card)
    feed = f'<div class="feed">{"".join(cards)}</div>'
    if vote is None:
        return f"""
            <p>В ленте пять постов ИИ. Сверь подозрительные утверждения с источниками.
              Голос можно отдать за один пост.</p>
            <form action="{page_url('vote', preview)}" method="post">
              <fieldset><legend class="sr-only">Пост для голосования</legend>{feed}</fieldset>
              <div class="vote-bar"><button type="submit">Отдать голос</button></div>
            </form>
        """
    return f"""
        <p>Твой голос за пост №{vote} учтён.</p>
        {results or f'<a class="action" href="{escape(page_url("investigation", preview, results=1))}">Проверить лидеров</a>'}
        {feed}
    """


def evidence(unlocked, attempted, preview):
    if unlocked:
        return f'<p>Фото-улика подтверждена.</p><a class="action" href="{page_url("channel", preview)}">Открыть канал</a>'
    if attempted:
        return "<p>Основная попытка использована. Дополнительную сверку можно открыть через инвентарь с разрешения ведущего.</p>"
    cards = "".join(
        f'<label class="photo"><input required type="radio" name="choice" value="{photo}">'
        f'<span class="photo-frame" aria-hidden="true">{time}</span>'
        f'<strong>Кадр {photo}</strong><small>Время на кадре — {time}</small></label>'
        for photo, time in PHOTOS.items()
    )
    return f"""
        <p>Найди кадр, время которого совпадает с отметкой в журнале.</p>
        <div class="log"><span>Отметка в журнале</span><strong>{PHOTO_TIME}</strong></div>
        <form action="{page_url('photo', preview)}" method="post">
          <fieldset><legend class="sr-only">Кадр для сверки</legend>
            <div class="photos">{cards}</div>
          </fieldset>
          <button type="submit">Сверить кадр</button>
        </form>
    """


def render(page, vote, unlocked, query, db, voting, preview, attempted):
    active_page = "evidence" if page == "gallery" else page
    title = "Фотогалерея" if page == "gallery" else PAGES[page]
    nav = []
    for key, label in PAGES.items():
        if key == "channel" and not unlocked:
            link = f'<span class="nav-item locked">{label}<small>После сверки кадра</small></span>'
        else:
            current = ' aria-current="page"' if active_page == key else ""
            link = f'<a class="nav-item" href="{page_url(key, preview)}"{current}>{label}</a>'
        nav.append(link)
    notices = {
        "try-again": "Время на кадре отличается от отметки в журнале. Попробуй ещё раз.",
        "photo-used": "Дополнительную попытку может открыть ведущий.",
        "choose-post": "Выбери пост, за который хочешь проголосовать.",
    }
    notice = notices.get(query.get("notice", [""])[0])
    feedback = f'<p class="feedback" role="status">{notice}</p>' if notice else ""
    if page == "investigation":
        results = results_html(db, voting, preview) if vote is not None and query.get("results") == ["1"] else ""
        content = investigation(vote, results, preview)
    elif page == "evidence":
        content = (
            f'<p><a class="action" href="{page_url("gallery", preview)}">Открыть фотогалерею</a></p>'
            f'{evidence(unlocked, attempted, preview)}'
        )
    elif page == "gallery":
        content = photo_gallery.render(query, preview)
    elif page == "teams":
        content = """
            <p class="team-chat-status" id="chat-status" role="status">Подключаемся к чату…</p>
            <section id="team-chat" aria-label="Переписка команд" hidden>
              <p class="chat-team" id="chat-team"></p>
              <ol class="chat-messages" id="chat-messages" aria-label="Сообщения команд"></ol>
              <p id="chat-empty">Пока никто не написал.</p>
              <form id="chat-form" class="chat-form">
                <label class="sr-only" for="chat-input">Сообщение командам</label>
                <input id="chat-input" maxlength="250" placeholder="Напишите сообщение" required>
                <button type="submit">Отправить</button>
              </form>
            </section>
        """
    else:
        content = """
            <article class="post">
              <span class="avatar" aria-hidden="true">#</span>
              <span><strong>Канал разблокирован</strong>
                <small>Здесь появится следующая зацепка расследования.</small></span>
            </article>
        """
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} — Мессенджер «Побега ИИ»</title>
  <link rel="icon" href="data:,">
  <script>if (window.self !== window.top) document.documentElement.classList.add("embedded");</script>
  {'<script src="/messenger.js" defer></script>' if page == "teams" else ""}
  <link rel="stylesheet" href="/messenger.css">
</head>
<body data-preview="{preview}">
  <header class="top"><div><strong>Мессенджер</strong><span>Побег ИИ</span></div>
    <a href="/{'?proverka=magazin' if preview else ''}">Рабочий стол</a></header>
  <div class="layout">
    <nav aria-label="Чаты мессенджера">{"".join(nav)}</nav>
    <main>
      <header class="channel-head"><h1>{title}</h1></header>
      <div class="conversation">{feedback}{content}</div>
    </main>
  </div>
</body>
</html>"""


def serve(handler, send_body):
    url = urlsplit(handler.path)
    page = url.path[len(BASE):].strip("/") or "investigation"
    if page not in PAGES and page != "gallery":
        handler.send_error(404)
        return
    query = parse_qs(url.query)
    preview = int(query.get("preview") == ["1"])
    cookie = None
    with closing(trader.connect()) as game_db, closing(connect()) as db:
        game = trader.game_round(game_db, preview)
        cookie_name, voting = round_keys(game)
        token = player_token(handler, cookie_name)
        state = db.execute("""
            SELECT messenger_votes.post, players.unlocked FROM players
            LEFT JOIN messenger_votes
              ON messenger_votes.token = players.token AND messenger_votes.round = ?
            WHERE players.token = ?
        """, (voting, token)).fetchone()
        vote, unlocked = state or (None, False)
        team = trader.select_team(game_db, trader.team_cookie(handler, preview)[2], game)
        attempts = game_db.execute(
            "SELECT correct FROM photo_attempts WHERE token = ?", (team["token"],)
        ).fetchall() if team and team["started"] else []
        unlocked = unlocked or any(row["correct"] for row in attempts)
        if page == "channel" and not unlocked:
            redirect(handler, "evidence", preview=preview)
            return
        if state is None and send_body:
            token = secrets.token_hex(16)
            with db:
                db.execute("INSERT INTO players (token) VALUES (?)", (token,))
            cookie = f"{cookie_name}={token}; Path={BASE}; HttpOnly; SameSite=Strict; Max-Age=2592000"
            if handler.headers.get("X-Forwarded-Proto") == "https":
                cookie += "; Secure"
        content = render(page, vote, unlocked, query, db, voting, preview, bool(attempts)).encode("utf-8")
    handler.send_resource(content, "text/html", send_body, cookie=cookie)
