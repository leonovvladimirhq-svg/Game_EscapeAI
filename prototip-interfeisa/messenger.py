from dataclasses import replace
import hashlib
"""Мессенджер первого дня и командное голосование."""

from contextlib import closing
from html import escape
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import photo_gallery
import team_voting
import trader
import game_access


PAGES = {
    "investigation": "Расследование",
    "evidence": "Улики",
    "channel": "Закрытый канал",
    "teams": "Чат команд",
    "news": "Объявления",
}
BASE = "/messenger"
BALLOT_ROUTES = {
    f"{BASE}/vote": ("post", "investigation"),
    f"{BASE}/photo": ("photo", "gallery"),
}


def page_url(page, preview):
    return f"{BASE}/{page}" + (f"?preview={preview}" if preview else "")


def redirect(handler, page, notice="", *, preview=False):
    query = {"notice": notice} if notice else {}
    if preview:
        query["preview"] = preview
    path = f"{BASE}/{page}" + (f"?{urlencode(query)}" if query else "")
    handler.send_response(303)
    handler.send_header("Location", path)
    handler.send_header("Content-Length", "0")
    handler.end_headers()


def submit(handler):
    request = urlsplit(handler.path)
    route = BALLOT_ROUTES.get(request.path)
    signal = request.path in (f"{BASE}/finish-day", f"{BASE}/rehearse-next")
    if route is None and not signal:
        handler.send_error(404)
        return
    kind, page = route or ("photo", "channel")
    preview = game_access.mode(parse_qs(request.query))
    if not game_access.allowed(handler, preview):
        handler.send_error(403)
        return
    length = handler.headers.get("Content-Length", "")
    if (
        not re.fullmatch(r"[0-9]{1,3}", length) or int(length) > 256
        or handler.headers.get_content_type() != "application/x-www-form-urlencoded"
    ):
        handler.send_error(400)
        return
    form = parse_qs(handler.rfile.read(int(length)).decode("ascii", errors="replace"))
    with closing(trader.connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        game = trader.game_round(db, preview)
        team = trader.select_team(db, trader.team_cookie(handler, preview)[2], game)
        if not team or not team["started"]:
            notice = "join"
        elif (form.get("round") != [str(game["number"])]
                or form.get("day_revision", ["0"]) != [str(game["day_revision"])]):
            notice = "round-changed"
        elif signal:
            trial = preview == game_access.AGENT_PREVIEW
            if request.path.endswith("/finish-day") and game["day"] == 1 and (
                trial or team_voting.progress(db, game, "photo", team["token"]).passed
            ):
                if trial:
                    trader.end_first_day(db, game, time.time())
                elif not game["day_ended"]:
                    db.execute("UPDATE trader_teams SET first_ready=1 WHERE token=?", (team["token"],))
                    trader.check_ready(db, game)
                notice = ""
            elif request.path.endswith("/rehearse-next") and trial and game["day"] == 1 and game["day_ended"]:
                trader.advance_day(db, game, time.time())
                notice = ""
            else:
                notice = "unavailable"
        elif game["day"] != 1 or game["day_ended"]:
            notice = "unavailable"
        else:
            notice = team_voting.submit(
                db, game, kind, team["token"], form.get("choice", []),
                form.get("attempt", [""])[0],
            )
    redirect(handler, page, notice, preview=preview)


def round_status(state, label, reload_url, started, archived=False):
    if archived:
        return '<p class="brief">Первый день завершён. Материалы доступны для просмотра. Голосование закрыто.</p>'
    if state.closed:
        if state.eligible or started:
            return ""
        return "<p>Итог общего голосования уже подведён.</p>"
    if not started:
        return "<p>Прими дело на рабочем столе, чтобы проголосовать от имени команды.</p>"
    progress = f"Проголосовали команды: {state.submitted} из {state.total}."
    if state.selected and state.waiting_lock:
        return '<p data-waiting-for-votes>Выбор сохранён. Ждём, пока ведущий закроет запись команд.</p>'
    if not state.eligible:
        return '<p data-waiting-for-votes>Команда пропускает этот этап. Ждём итогов.</p>'
    if state.selected:
        return (
            f'<p role="status" data-waiting-for-votes>Выбор команды сохранён. {progress} '
            f'Итоги появятся после голосования всех команд.</p><p><a href="{reload_url}">Обновить {label}</a></p>'
        )
    return f'<p role="status">{progress}</p>'


def results_html(state, kind):
    posts = kind == "post"
    heading = "Пост" if posts else "Кадр"
    title = "Самые популярные посты" if posts else "Самые популярные кадры"
    rows = []
    for number, votes in state.leaders:
        share = votes / state.submitted
        rows.append(f'<tr><th scope="row">{heading} №{number}</th><td>{votes}</td><td>{share:.0%}</td></tr>')
    return f"""
        <section class="summary" aria-labelledby="results-title">
          <h2 id="results-title">{title}</h2>
          <table><thead><tr><th>{heading}</th><th>Голоса команд</th><th>Доля команд</th></tr></thead>
            <tbody>{"".join(rows)}</tbody></table>
          <p><small>{"При равенстве голосов посты упорядочены по номеру." if posts else "Доли указаны по основному голосованию. Если от ничьей зависит открытие канала, проводится дополнительный тур."}</small></p>
        </section>
    """


def investigation(state, preview, round_number, day_revision, started, archived=False):
    cards = []
    for number, post in team_voting.POSTS.items():
        avatar = f'<span class="avatar tone-{number % 4}" aria-hidden="true">{number:02}</span>'
        content = (f'<span class="post-copy"><strong>№{number}. {escape(post["title"])}</strong>'
                   f'<span>{escape(post["text"])}</span></span>')
        if state.can_vote:
            card = f'<label class="post">{avatar}{content}<input type="checkbox" name="choice" value="{number}"></label>'
        else:
            mark = '<span class="your-vote">Выбор команды</span>' if number in state.selected else ""
            card = f'<article class="post">{avatar}{content}{mark}</article>'
        cards.append(card)
    feed = f'<div class="feed">{"".join(cards)}</div>'
    status = round_status(state, "итоги", page_url("investigation", preview), started, archived)
    if state.can_vote:
        return f"""
            <p>Выбери пять постов, которые, по версии команды, создал ИИ. Сверь подозрительные утверждения с источниками.</p>
            {status}
            <form action="{page_url('vote', preview)}" method="post" data-ballot>
              <input type="hidden" name="round" value="{round_number}">
              <input type="hidden" name="day_revision" value="{day_revision}">
              <input type="hidden" name="attempt" value="1">
              <fieldset><legend class="sr-only">Пять постов для голосования</legend>{feed}</fieldset>
              <div class="vote-bar"><button type="submit">Отправить выбор команды</button> <span data-pick-count></span></div>
            </form>
        """
    gallery_ready = state.closed and started
    next_step = (
        f'<p><a class="action" href="{page_url("gallery", preview)}">Перейти к фотографиям</a></p>'
        if gallery_ready else ""
    )
    return f"{status}{results_html(state, 'post') if state.closed else ''}{next_step}{feed}"


def render(page, preview, query, post, photo, game, started, ready=False, draft_key=""):
    archived = bool(game["day"] > 1 or game["day_ended"]) and not preview
    if archived:
        if post:
            post = replace(post, eligible=False)
        photo = replace(photo, eligible=False, disputed=(), retry="", closed=photo.closed and not photo.disputed)
    round_number = game["number"]
    day_revision = game["day_revision"]
    trial = preview == game_access.AGENT_PREVIEW
    unlocked = started and (photo.passed or trial)
    active_page = "evidence" if page == "gallery" else page
    title = "Фотогалерея" if page == "gallery" else PAGES[page]
    nav = []
    for key, label in PAGES.items():
        if key == "channel" and not unlocked:
            link = f'<span class="nav-item locked">{label}<small>После общего голосования по фотографиям</small></span>'
        else:
            current = ' aria-current="page"' if active_page == key else ""
            link = f'<a class="nav-item" href="{page_url(key, preview)}"{current}>{label}</a>'
        nav.append(link)
    notices = {
        "pick-five": "Отметь ровно пять разных вариантов и отправь выбор.",
        "join": "Прими дело на рабочем столе, чтобы проголосовать от имени команды.",
        "round-changed": "Началась новая игровая сессия. Открой актуальное задание.",
        "unavailable": "Эта попытка уже использована или больше не доступна.",
    }
    notice = notices.get(query.get("notice", [""])[0])
    feedback = f'<p class="feedback" role="status">{notice}</p>' if notice else ""
    if page == "investigation":
        content = investigation(post, preview, round_number, day_revision, started, archived)
        if trial and started:
            content = (f'<p><a class="action" href="{page_url("channel", preview)}">'
                       f'Открыть сигнал для прогона</a></p>{content}')
    elif page == "evidence":
        content = (
            '<p>Команды ищут пять изображений ИИ. По итогам голосования может открыться закрытый канал.</p>'
            f'<p><a class="action" href="{page_url("gallery", preview)}">Открыть фотогалерею</a></p>'
        )
    elif page == "gallery" and not preview and not archived and not post.closed:
        content = (
            f'<p>Фотогалерея откроется после голосования за посты.</p>'
            f'<p><a class="action" href="{page_url("investigation", preview)}">К расследованию</a></p>'
        )
    elif page == "gallery":
        status = round_status(photo, "итоги", page_url("gallery", preview), started, archived)
        standings = results_html(photo, "photo") if photo.closed and not photo.disputed else ""
        content = photo_gallery.render(query, preview, photo, round_number, day_revision, status, standings, started, bool(game["sources"]) and started)
    elif page == "news":
        content = """
            <h3>Лаборатория · начало расследования</h3>
            <p>Мы восстановили сообщения из открытых каналов. Проверьте их в разделе «Расследование».
            Сначала отправьте пять постов, затем проверьте фотографии. Следы пересылок могут привести к агенту.</p>
            <h3>Новости команд</h3>
            <ul id="news"><li>Пока нет новых сообщений.</li></ul>
        """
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
        if game["day"] >= 2:
            content = "<p>Агент вышел на связь. Открой окно «ИИ-агент» на нижней панели рабочего стола.</p>"
        elif game["day_ended"]:
            content = (
                "<p>ИИ найден. По этому каналу он пока не отвечает. "
                "Попробуйте установить связь во второй день.</p>"
            )
            if trial:
                content += f"""
                    <form action="{page_url("rehearse-next", preview)}" method="post">
                      <input type="hidden" name="round" value="{round_number}">
                      <input type="hidden" name="day_revision" value="{day_revision}">
                      <button type="submit">Начать день 2</button>
                    </form>
                """
        elif ready:
            content = '<p data-waiting-for-votes>Вы нашли агента. Ждём остальные команды. Перерыв начнётся у всех одновременно.</p>'
        else:
            content = f"""
                <p>Канал К-17 на связи. Агент пока молчит.</p>
                <form action="{page_url("finish-day", preview)}" method="post">
                  <input type="hidden" name="round" value="{round_number}">
                  <input type="hidden" name="day_revision" value="{day_revision}">
                  <button type="submit">ИИ найден · мы готовы к перерыву</button>
                </form>
            """
        if photo.passed:
            content = f"""
                <h3>Журнал пересылок</h3>
                <p>У подтверждённых кадров один маршрут. Сверьте строки журнала.</p>
                <ul>{"".join(f"<li>Кадр №{n} · отправитель 04 · канал К-17</li>" for n, _ in photo.leaders if n in team_voting.KEYS["photo"])}</ul>
                <p>Лаборатория подтвердила, что учётная запись 04 принадлежит беглецу.
                Теперь мы знаем, где он пересылал кадры. Кто их создал, из этих записей не узнать.</p>
            """ + content
    if page == "investigation" and not post.closed and not archived:
        content = '<aside class="brief"><b>Лаборатория · первое задание</b><p>Мы восстановили сообщения из открытых каналов. Найдите след агента. После разбора постов перейдите к фотографиям.</p></aside>' + content
    desktop_url = "/?proverka=agent" if trial else "/?proverka=magazin" if preview else "/"
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title} — Мессенджер «Побега ИИ»</title>
  <link rel="icon" href="data:,">
  <script>if (window.self !== window.top) document.documentElement.classList.add("embedded");</script>
  {'<script src="/messenger.js" defer></script>' if page == "teams" else ""}
  {'<script src="/ballot.js" defer></script>' if page in ("investigation", "gallery", "news", "channel") else ""}
  <link rel="stylesheet" href="/messenger.css">
</head>
<body data-preview="{preview}" data-draft="{draft_key}" data-archive="{int(archived)}">
  <header class="top"><div><strong>Мессенджер</strong><span>Побег ИИ</span></div>
    <a href="{desktop_url}">Рабочий стол</a></header>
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
    preview = game_access.mode(query)
    if not game_access.allowed(handler, preview):
        handler.send_error(403)
        return
    with closing(trader.connect()) as db, db:
        db.execute("BEGIN")
        game = trader.game_round(db, preview)
        team = trader.select_team(db, trader.team_cookie(handler, preview)[2], game)
        token = team["token"] if team and team["started"] else None
        photo = team_voting.progress(db, game, "photo", token)
        if page == "channel" and not (token and (photo.passed or preview == game_access.AGENT_PREVIEW)):
            redirect(handler, "gallery", preview=preview)
            return
        post = team_voting.progress(db, game, "post", token) if page in ("investigation", "gallery") else None
        if post and token and query.get("resume") == ["1"]:
            if photo.passed:
                redirect(handler, "channel", preview=preview)
                return
            gallery_ready = post.closed
            if photo.selected or gallery_ready:
                redirect(handler, "gallery", preview=preview)
                return
        key = hashlib.sha256(f"{token}:{preview}:{game['number']}:{game['day_revision']}:{page}".encode()).hexdigest()[:24]
        content = render(page, preview, query, post, photo, game, bool(token), bool(team and team["first_ready"]), key).encode("utf-8")
    handler.send_resource(content, "text/html", send_body)
