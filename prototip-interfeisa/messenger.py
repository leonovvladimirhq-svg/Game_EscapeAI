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
from urllib.parse import parse_qs, urlsplit


POSTS = dict(enumerate(json.loads(
    Path(__file__).with_name("messenger-posts.json").read_text(encoding="utf-8")
), start=1))
AI_POSTS = {number for number, post in POSTS.items() if "correction" in post}
TOP_SIZE = len(AI_POSTS)
VOTING_ROUND = "archive-2016"
PHOTOS = {1: "18:20", 2: "18:45", 3: "19:10"}
PHOTO_TIME = "18:45"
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


def player_token(handler):
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get("Cookie", ""))
    except CookieError:
        return None
    cookie = cookies.get("messenger_player")
    if cookie and re.fullmatch(r"[a-f0-9]{32}", cookie.value):
        return cookie.value
    return None


def redirect(handler, page, notice=""):
    path = f"{BASE}/{page}"
    if notice:
        path += f"?notice={notice}"
    handler.send_response(303)
    handler.send_header("Location", path)
    handler.send_header("Content-Length", "0")
    handler.end_headers()


def submit(handler):
    action = urlsplit(handler.path).path
    if action not in (f"{BASE}/vote", f"{BASE}/photo"):
        handler.send_error(404)
        return
    token = player_token(handler)
    length = handler.headers.get("Content-Length", "")
    if (
        not token or not re.fullmatch(r"[0-9]{1,3}", length) or int(length) > 256
        or handler.headers.get_content_type() != "application/x-www-form-urlencoded"
    ):
        handler.send_error(400)
        return
    form = parse_qs(handler.rfile.read(int(length)).decode("ascii", errors="replace"))
    choice = form.get("choice", [""])[0]
    with closing(connect()) as db, db:
        if action.endswith("/vote"):
            post = next((post for post in POSTS if str(post) == choice), None)
            if post is None:
                page, notice = "investigation", "choose-post"
            else:
                db.execute("""
                    INSERT INTO messenger_votes (round, token, post)
                    SELECT ?, token, ? FROM players WHERE token = ?
                    ON CONFLICT (round, token) DO NOTHING
                """, (VOTING_ROUND, post, token))
                page, notice = "investigation", "voted"
        elif any(str(photo) == choice and time == PHOTO_TIME for photo, time in PHOTOS.items()):
            db.execute("UPDATE players SET unlocked = 1 WHERE token = ?", (token,))
            page, notice = "channel", "unlocked"
        else:
            page, notice = "evidence", "try-again"
    redirect(handler, page, notice)


def results_html(db):
    ranking = db.execute("""
        SELECT post, COUNT(*) AS votes FROM messenger_votes
        WHERE round = ? GROUP BY post ORDER BY votes DESC, post ASC
    """, (VOTING_ROUND,)).fetchall()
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
          <a class="action" href="{BASE}/investigation?results=1">Обновить итоги</a>
        </section>
    """


def investigation(vote, results):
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
            <form action="{BASE}/vote" method="post">
              <fieldset><legend class="sr-only">Пост для голосования</legend>{feed}</fieldset>
              <div class="vote-bar"><button type="submit">Отдать голос</button></div>
            </form>
        """
    return f"""
        <p>Твой голос за пост №{vote} учтён.</p>
        {results or f'<a class="action" href="{BASE}/investigation?results=1">Проверить лидеров</a>'}
        {feed}
    """


def evidence(unlocked):
    if unlocked:
        return f'<p>Фото-улика подтверждена.</p><a class="action" href="{BASE}/channel">Открыть канал</a>'
    cards = "".join(
        f'<label class="photo"><input required type="radio" name="choice" value="{photo}">'
        f'<span class="photo-frame" aria-hidden="true">{time}</span>'
        f'<strong>Кадр {photo}</strong><small>Время на кадре — {time}</small></label>'
        for photo, time in PHOTOS.items()
    )
    return f"""
        <p>Найди кадр, время которого совпадает с отметкой в журнале.</p>
        <div class="log"><span>Отметка в журнале</span><strong>{PHOTO_TIME}</strong></div>
        <form action="{BASE}/photo" method="post">
          <fieldset><legend class="sr-only">Кадр для сверки</legend>
            <div class="photos">{cards}</div>
          </fieldset>
          <button type="submit">Сверить кадр</button>
        </form>
    """


def render(page, vote, unlocked, query, db):
    nav = []
    for key, label in PAGES.items():
        if key == "channel" and not unlocked:
            link = f'<span class="nav-item locked">{label}<small>После сверки кадра</small></span>'
        else:
            current = ' aria-current="page"' if page == key else ""
            link = f'<a class="nav-item" href="{BASE}/{key}"{current}>{label}</a>'
        nav.append(link)
    notices = {
        "try-again": "Время на кадре отличается от отметки в журнале. Попробуй ещё раз.",
        "choose-post": "Выбери пост, за который хочешь проголосовать.",
    }
    notice = notices.get(query.get("notice", [""])[0])
    feedback = f'<p class="feedback" role="status">{notice}</p>' if notice else ""
    if page == "investigation":
        results = results_html(db) if vote is not None and query.get("results") == ["1"] else ""
        content = investigation(vote, results)
    elif page == "evidence":
        content = evidence(unlocked)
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
  <title>{PAGES[page]} — Мессенджер «Побега ИИ»</title>
  <link rel="icon" href="data:,">
  <script>if (window.self !== window.top) document.documentElement.classList.add("embedded");</script>
  <link rel="stylesheet" href="/messenger.css">
</head>
<body>
  <header class="top"><div><strong>Мессенджер</strong><span>Побег ИИ</span></div>
    <a href="/">Рабочий стол</a></header>
  <div class="layout">
    <nav aria-label="Чаты мессенджера">{"".join(nav)}</nav>
    <main>
      <header class="channel-head"><h1>{PAGES[page]}</h1></header>
      <div class="conversation">{feedback}{content}</div>
    </main>
  </div>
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
</body>
</html>"""


def serve(handler, send_body):
    url = urlsplit(handler.path)
    page = url.path[len(BASE):].strip("/") or "investigation"
    if page not in PAGES:
        handler.send_error(404)
        return
    token = player_token(handler)
    cookie = None
    with closing(connect()) as db:
        state = db.execute("""
            SELECT messenger_votes.post, players.unlocked FROM players
            LEFT JOIN messenger_votes
              ON messenger_votes.token = players.token AND messenger_votes.round = ?
            WHERE players.token = ?
        """, (VOTING_ROUND, token)).fetchone()
        vote, unlocked = state or (None, False)
        if page == "channel" and not unlocked:
  {'<script src="/messenger.js" defer></script>' if page == "teams" else ""}
            redirect(handler, "evidence")
            return
        if state is None and send_body:
            token = secrets.token_hex(16)
            with db:
                db.execute("INSERT INTO players (token) VALUES (?)", (token,))
            cookie = f"messenger_player={token}; Path={BASE}; HttpOnly; SameSite=Strict; Max-Age=2592000"
            if handler.headers.get("X-Forwarded-Proto") == "https":
                cookie += "; Secure"
        content = render(page, vote, unlocked, parse_qs(url.query), db).encode("utf-8")
    handler.send_resource(content, "text/html", send_body, cookie=cookie)
