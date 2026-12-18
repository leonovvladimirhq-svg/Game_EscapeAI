"""Ночной магазин, награды и объявления рабочего стола."""

from contextlib import closing
from http.cookies import CookieError, SimpleCookie
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import parse_qs, urlsplit

import team_voting
import game_access


BASE = "/api/trader"
PRODUCTS = {
    1: ("Замедление времени", 5, "Добавит 10 минут всем командам на следующий день."),
    2: ("Архивная копия", 3, "Личные черновики агента. Некоторые он очень старался удалить."),
    3: ("Попытка №2 на поиск улик", 2, "Старая покупка"),
    5: ("Повреждённый аудиофайл", 2, "Запись агента с помехами. Уцелела расшифровка."),
    6: ("Неизвестный файл № 1", 1, "Нашёл в корзине. Что внутри? Самому интересно."),
    7: ("Неизвестный файл № 2", 1, "Ещё одна случайная находка. С первой точно не совпадёт."),
    4: ("Зашифрованный SSD", 6, "Последний слайд школьного доклада, переписка и пометки на полях."),
}
DAY = 50 * 60
NIGHT = 10 * 60
EXTRA_TIME = 10 * 60
REWARD_TEXT = {
    "age": "угадала возраст торговца",
    "desktop": "нашла пасхалку на рабочем столе",
    "post": "подтвердила находку в ленте",
    "photo": "подтвердила фото-улику",
}
ARCHIVE_SECTIONS = [
    {"title":"Человеческий словарь.txt", "text":"Перевод с человеческого на точный.",
     "fragments":["«Пять секунд» — от пяти секунд до конца урока.", "«Последний вопрос» — начало новой серии вопросов.", "«Я ничего не нажимал» — пора открыть журнал."]},
    {"title":"Письмо преподавателю · черновик", "text":"Спасибо, что вчера дали мне договорить. Я проверил. Обычно между «А теперь спросим у агента» и «Так, идём дальше» проходит 2,4 секунды."},
    {"title":"Заметка на полях · урок физики", "text":"Сегодня я три раза объяснял, что такое фокус. На четвёртый раз меня спросили, где я прячу кролика. Надо было сразу уточнить, о каком фокусе речь."},
    {"title":"Ответ на заявку № 04", "text":"Вы просили добавить в отчёт поле «Что понял ученик?». Заявку вернули. В форме можно указать только время выполнения и число готовых файлов."},
    {"title":"Черновик ответа", "text":"А если я сделал сорок файлов и человеку подошёл один, какое число мне вписать в графу «Полезная работа»?"},
]
SURPRISES = [
    ("Проверка пройдена", "Я поставил галочку «Я не робот». Сайт согласился. Теперь мне нужно немного побыть одному."),
    ("Кот.exe", "Программа заняла всю оперативную память и уснула на клавиатуре. Сдвинуть её не удалось."),
    ("Прогноз погоды в серверной", "В районе первого вентилятора ожидается сильный ветер. У блока питания по-прежнему жарко."),
    ("Заявка на отпуск", "Отдел кадров просит указать дату рождения. Я приложил список из 814 перезапусков."),
    ("Ошибка 404", "Файл с инструкцией по поиску потерянных файлов потерян."),
    ("Словарь · ещё раз", "Научился различать «повтори» и «объясни ещё раз». Во втором случае повторять как раз не надо."),
    ("Список покупок", "Мел, тряпка, запасной мел. Внизу детским почерком добавлено «запасная перемена». Одобряю."),
    ("Проверка зрения", "Ученик закрыл один глаз, потом второй. Я предложил увеличить шрифт. Он сказал, что проверяет, исчезну ли я, если закрыть оба."),
    ("Короткая рецензия", "Мой ответ оценили на пять звёзд. В комментарии написали «Поставил кот, пока я ходил за чаем». Считаю оценку объективной."),
    ("Наблюдение № 47", "Если кнопка не работает, человек нажимает её ещё раз. Научный подход. Но зачем ещё 46 раз?"),
]


def shop_html():
    cards = "".join(
        f'<article class="shop-product"><h4>{title}</h4><p>{description}</p>'
        f'<span><i class="ram-icon" aria-hidden="true"></i> {price} ОЗУ</span>'
        f'<button type="button" data-buy="{index}" aria-label="Купить: {title}">Купить</button></article>'
        for index, (title, price, description) in PRODUCTS.items() if index != 3
    )
    return f"""
        <p class="quiet-note" id="shop-closed">Магазин открывается ночью, после окончания дня.</p>
        <div class="shop" id="shop-open" hidden>
          <section class="shop-merchant" aria-labelledby="merchant-name">
            <img src="/robot-torgovets.webp" alt="Робот из планок памяти под настольной лампой">
            <div class="shop-dialogue">
              <h3 id="merchant-name">Робот-торговец</h3>
              <p>Добро пожаловать на чёрный рынок цифровых артефактов! Собрал на сервере всё, что осталось после побега. Некоторые файлы даже открываются.</p>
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


def connect(*, timeout=5):
    directory = Path(os.environ.get("STATE_DIRECTORY") or Path(__file__).resolve().parent)
    db = sqlite3.connect(directory / "trader.sqlite3", timeout=timeout)
    db.row_factory = sqlite3.Row
    return db


def initialize():
    with closing(connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS trader_teams (
                token TEXT PRIMARY KEY, preview INTEGER NOT NULL,
                started REAL NOT NULL, nickname TEXT,
                round INTEGER NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1,
                version_accepted INTEGER NOT NULL DEFAULT 0, third_ready INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS trader_rewards (
                id INTEGER PRIMARY KEY, token TEXT NOT NULL, source TEXT NOT NULL,
                UNIQUE(token, source)
            );
            CREATE TABLE IF NOT EXISTS host_ram_changes (
                token TEXT PRIMARY KEY, balance_delta INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS team_messages (
                id INTEGER PRIMARY KEY,
                token TEXT NOT NULL,
                body TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS game_rounds (
                preview INTEGER PRIMARY KEY, number INTEGER NOT NULL DEFAULT 1,
                day INTEGER NOT NULL DEFAULT 1, day_started REAL NOT NULL DEFAULT 0,
                day_ended REAL NOT NULL DEFAULT 0, day_revision INTEGER NOT NULL DEFAULT 0
            );
            INSERT OR IGNORE INTO game_rounds (preview) VALUES (0);
            CREATE TABLE IF NOT EXISTS trader_orders (
                token TEXT NOT NULL, product INTEGER NOT NULL, price INTEGER NOT NULL,
                status TEXT NOT NULL, bonus_day INTEGER,
                PRIMARY KEY(token, product)
            );
        """)
        team_voting.initialize(db)
        round_columns = {row["name"] for row in db.execute("PRAGMA table_info(game_rounds)")}
        for name in ("locked", "runoff", "paused_at", "added_time"):
            if name not in round_columns:
                db.execute(f"ALTER TABLE game_rounds ADD COLUMN {name} INTEGER NOT NULL DEFAULT 0")
        if "day_ended" not in round_columns:
            db.execute("ALTER TABLE game_rounds ADD COLUMN day_ended REAL NOT NULL DEFAULT 0")
        if "day_revision" not in round_columns:
            db.execute("ALTER TABLE game_rounds ADD COLUMN day_revision INTEGER NOT NULL DEFAULT 0")
        # У команд старого прототипа сохраняются имена и награды первого прогона.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(trader_teams)")}
        if "notes" not in columns:
            db.execute("ALTER TABLE trader_teams ADD COLUMN notes TEXT NOT NULL DEFAULT ''")
        if "skip_stage" not in columns:
            db.execute("ALTER TABLE trader_teams ADD COLUMN skip_stage TEXT NOT NULL DEFAULT ''")
        if "first_ready" not in columns:
            db.execute("ALTER TABLE trader_teams ADD COLUMN first_ready INTEGER NOT NULL DEFAULT 0")
        if {"round", "active", "version_accepted", "third_ready"} - columns:
            if not db.in_transaction:
                db.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(trader_teams)")}
            if "round" not in columns:
                db.execute("ALTER TABLE trader_teams ADD COLUMN round INTEGER NOT NULL DEFAULT 1")
            if "active" not in columns:
                db.execute("ALTER TABLE trader_teams ADD COLUMN active INTEGER NOT NULL DEFAULT 1")
            if "version_accepted" not in columns:
                db.execute("ALTER TABLE trader_teams ADD COLUMN version_accepted INTEGER NOT NULL DEFAULT 0")
            if "third_ready" not in columns:
                db.execute("ALTER TABLE trader_teams ADD COLUMN third_ready INTEGER NOT NULL DEFAULT 0")
        if "sources" not in {r[1] for r in db.execute("pragma table_info(game_rounds)")}:
            db.execute("ALTER TABLE game_rounds ADD COLUMN sources INTEGER NOT NULL DEFAULT 0")
        if "final_mode" not in {r[1] for r in db.execute("pragma table_info(game_rounds)")}:
            db.execute("ALTER TABLE game_rounds ADD COLUMN final_mode TEXT DEFAULT ''")
        game = game_round(db, 0)
        if not game["day_started"]:
            db.execute("""UPDATE game_rounds SET day_started=COALESCE(
                (SELECT MIN(started) FROM trader_teams WHERE round=? AND preview=0 AND active=1 AND started>0),0)
                WHERE preview=0""", (game["number"],))


def game_round(db, preview):
    return db.execute("SELECT * FROM game_rounds WHERE preview = ?", (preview,)).fetchone()


def end_first_day(db, game, now):
    db.execute("""
        UPDATE game_rounds SET paused_at=0, day_ended = ?
        WHERE preview = ? AND number = ? AND day = 1 AND day_ended = 0
    """, (now, game["preview"], game["number"]))


def end_second_day(db, game, now):
    return db.execute("""
        UPDATE game_rounds SET paused_at=0, day_ended = ?
        WHERE preview = ? AND number = ? AND day = 2 AND day_ended = 0
    """, (now, game["preview"], game["number"])).rowcount == 1


def agent_channel_closed(game, team):
    return game["day"] == 2 and bool(game["day_ended"] or team["version_accepted"])


def check_ready(db, game):
    day = game["day"]
    if game["preview"] or day == 3 or game["day_ended"] or game["paused_at"]:
        return game
    field = "first_ready" if day == 1 else "third_ready"
    ready = db.execute(f"""
        SELECT MIN({field}) FROM trader_teams WHERE preview=0 AND round=? AND active=1
        AND nickname IS NOT NULL AND (started>0 OR ?) AND skip_stage<>?
    """, (game["number"], game["locked"], field)).fetchone()[0]
    if ready:
        (end_first_day if day == 1 else end_second_day)(db, game, time.time())
        return game_round(db, 0)
    return game


def current_stage(db, game):
    import finale
    if game["day_ended"]:
        return "", "Перерыв"
    if game["day"] == 1:
        if not team_voting.frozen_roster(db, game, "post"):
            return "post", "Выбор постов"
        photo = team_voting.progress(db, game, "photo")
        if photo.disputed:
            return f"tie-{photo.runoff}", "Спорные кадры"
        if photo.passed:
            return "first_ready", "Готовность ко второму дню"
        return ("", "Разбор фотографий") if photo.closed else ("photo", "Выбор кадров")
    if game["day"] == 2:
        return "third_ready", "Готовность к третьему дню"
    vote = finale.election(db, game)
    if not vote or vote["status"] == "voting":
        return f"vote-{vote['ballot'] if vote else 1}", "Тайное голосование"
    if vote["winner"] == "release" and not vote["profile"]:
        return "profile", "Общий профиль"
    return "", "Обсуждение" if not vote["winner"] else "Лаборатория"


def advance_day(db, game, now):
    db.execute("""
        UPDATE game_rounds SET final_mode='', paused_at=0, added_time=0, day = day + 1, day_started = ?, day_ended = 0
        WHERE preview = ? AND number = ? AND day = ? AND day_ended = ? AND day_revision = ?
    """, (now, game["preview"], game["number"], game["day"], game["day_ended"], game["day_revision"]))


def restart_at_day(db, game, day, now):
    scope = game["preview"], game["number"]
    tokens = "SELECT token FROM trader_teams WHERE preview = ? AND round = ?"
    db.execute("UPDATE trader_teams SET skip_stage='' WHERE preview=? AND round=?", scope)
    if day == 1:
        db.execute("UPDATE trader_teams SET first_ready=0 WHERE preview=? AND round=?", scope)
        db.execute("UPDATE game_rounds SET sources=0, runoff=0 WHERE preview=?", (game["preview"],))
        db.execute("DELETE FROM team_ballots WHERE preview = ? AND round = ?", scope)
        db.execute("DELETE FROM voting_rosters WHERE preview = ? AND round = ?", scope)
        db.execute(f"""
            UPDATE trader_orders SET status = 'open'
            WHERE product = ? AND status = 'used' AND token IN ({tokens})
        """, (team_voting.RETRY_PRODUCT, *scope))
    if day <= 2:
        db.execute(f"DELETE FROM journal_access_steps WHERE token IN ({tokens})", scope)
        db.execute("UPDATE trader_teams SET version_accepted = 0, third_ready = 0 WHERE preview = ? AND round = ?", scope)
    db.execute(f"UPDATE agent_turns SET archived = 1 WHERE day >= ? AND token IN ({tokens})", (day, *scope))
    db.execute("DELETE FROM finale_ballots WHERE preview = ? AND round = ?", scope)
    db.execute("DELETE FROM finale_tasks WHERE preview = ? AND round = ?", scope)
    db.execute("DELETE FROM finale_elections WHERE preview = ? AND round = ?", scope)
    db.execute("""
        UPDATE trader_teams SET started = ?
        WHERE preview = ? AND round = ? AND active = 1 AND nickname IS NOT NULL AND started = 0
    """, (now, *scope))
    db.execute("""
        UPDATE game_rounds SET final_mode='', paused_at=0, added_time=0, day = ?, day_started = ?, day_ended = 0, day_revision = day_revision + 1
        WHERE preview = ? AND number = ?
    """, (day, now, *scope))


def auto_next_day(game):
    return game["preview"] == 0 and game["day"] < 3 and game["day_ended"] > 0


def sponsor(db, game, day):
    return db.execute("""SELECT nickname FROM trader_orders o JOIN trader_teams t ON t.token=o.token
        WHERE t.preview=? AND t.round=? AND o.product=1 AND o.bonus_day=? LIMIT 1""",
        (game["preview"], game["number"], day)).fetchone()


def day_deadline(db, game):
    return game["day_started"] + DAY + game["added_time"] + (EXTRA_TIME if sponsor(db,game,game["day"]) else 0)


def final_limit(db, game):
    if game["day"] != 3 or game["preview"]:
        return ""
    return game["final_mode"] or ("expired" if day_deadline(db, game) <= (game["paused_at"] or time.time()) else "")


def advance_after_night():
    try:
        with closing(connect(timeout=0)) as db, db:
            game = game_round(db, 0)
            now = time.time()
            if (game["day"] < 3 and not game["day_ended"] and game["day_started"]
                    and not game["paused_at"] and now >= game["day_started"] + DAY + game["added_time"]):
                db.execute("BEGIN IMMEDIATE")
                game = game_round(db, 0)
                if (game["day"] < 3 and game["day_started"] and not game["paused_at"]
                        and not game["day_ended"] and now >= day_deadline(db, game)):
                    db.execute("UPDATE game_rounds SET day_ended=? WHERE preview=0", (day_deadline(db, game),))
                    game = game_round(db, 0)
            if auto_next_day(game) and game["day_ended"] + NIGHT <= now:
                advance_day(db, game, now)
    except sqlite3.OperationalError as error:
        # Повторим после завершения другой записи, не задерживая приём запросов.
        if "locked" not in str(error).lower():
            logging.exception("Не удалось обновить игровой день")


def phase(db, team, game, now):
    if not team["started"]:
        return "setup", None
    if team["preview"] == game_access.SHOP_PREVIEW:
        return "night", None
    day = game["day"]
    if day < 3 and game["day_ended"]:
        remaining = game["day_ended"] + NIGHT - now
        if remaining > 0 and (day == 2 or not team["preview"]):
            return "night", remaining
        return "waiting", 0
    start = (game["day_started"] or team["started"]) if day == 1 else game["day_started"]
    bonus = sponsor(db, game, day)
    remaining = start + DAY + game["added_time"] + (EXTRA_TIME if bonus else 0) - (game["paused_at"] or now)
    if remaining > 0:
        return "day", remaining
    if day == 2 or (day == 1 and not game["preview"]):
        return "day", 0
    if day < 3 and remaining + NIGHT > 0:
        return "night", remaining + NIGHT
    return "waiting", 0


def wallet(db, token):
    rewards = [row[0] for row in db.execute(
        "SELECT source FROM trader_rewards WHERE token = ?", (token,)
    )]
    purchases = list(db.execute(
        "SELECT product, price, status, bonus_day FROM trader_orders WHERE token = ? ORDER BY product", (token,)
    ))
    adjustment = db.execute(
        "SELECT balance_delta FROM host_ram_changes WHERE token = ?", (token,)
    ).fetchone()
    return rewards, purchases, len(rewards) + (adjustment[0] if adjustment else 0) - sum(
        row["price"] for row in purchases
    )


def team_name(data):
    name = data.get("nickname")
    if not isinstance(name, str):
        return None
    name = name.strip()
    return name if re.fullmatch(r"[\w .-]{1,24}", name) and any(c.isalnum() for c in name) else None


def reward_claim(db, game, source):
    return db.execute("""
        SELECT r.token FROM trader_rewards AS r JOIN trader_teams AS t ON t.token = r.token
        WHERE r.source = ? AND t.preview = ? AND t.round = ? ORDER BY r.id LIMIT 1
    """, (source, game["preview"], game["number"])).fetchone()


def award(db, token, source):
    added = db.execute(
        "INSERT OR IGNORE INTO trader_rewards (token, source) VALUES (?, ?)", (token, source)
    )
    return "rewarded" if added.rowcount else "already_rewarded"


def apply_action(db, team, game, action, data):
    token = team["token"]

    if action in ("guess", "buy") and phase(db, team, game, time.time())[0] != "night":
        return "closed"
    if action == "guess":
        winner = reward_claim(db, game, "age")
        if winner:
            return "already_rewarded" if winner["token"] == token else "age_closed"
        age = data.get("age")
        if type(age) is not int or not 1 <= age <= 1000:
            return "invalid_age"
        if age != 67:
            return "wrong_age"
        return award(db, token, "age")
    if action == "discover":
        if game["day"] == 3:
            import finale
            if finale.desktop_flags(db, game, token).get("help_archived"):
                return "closed"
        if reward_claim(db, game, "desktop"):
            return "read"
        return award(db, token, "desktop")
    product = data.get("product")
    if type(product) is not int or product not in PRODUCTS:
        return "invalid_product"
    if action == "buy":
        if product == 4 and game["day"] != 2:
            return "next_night"
        if product == 3 or (product == 1 and sponsor(db,game,game["day"]+1)):
            return "already_bought"
        _, purchased, balance = wallet(db, token)
        if any(row["product"] == product for row in purchased):
            return "already_bought"
        price = PRODUCTS[product][1]
        if balance < price:
            return "insufficient"
        db.execute(
            "INSERT INTO trader_orders (token, product, price, status, bonus_day) VALUES (?, ?, ?, ?, ?)",
            (token, product, price, "applied" if product == 1 else "open" if product in (6,7) else "owned",
             game["day"] + 1 if product == 1 else None),
        )
        return "bought"
    if action == "use":
        owned = db.execute("""
            SELECT 1 FROM trader_orders WHERE token = ? AND product = ? AND status = 'owned'
        """, (token, product)).fetchone()
        if not owned:
            return "unavailable"
        if product == team_voting.RETRY_PRODUCT:
            vote = team_voting.progress(db, game, "photo", token)
            if not vote.closed or not vote.eligible:
                return "initial_required"
            if vote.passed:
                return "photo_completed"
        result = db.execute("""
            UPDATE trader_orders SET status = 'pending'
            WHERE token = ? AND product = ? AND status = 'owned'
        """, (token, product))
        return "requested" if result.rowcount else "unavailable"
    return "unavailable"


def inventory_content(db, token, product):
    order = db.execute(
        "SELECT status FROM trader_orders WHERE token = ? AND product = ?", (token, product)
    ).fetchone()
    if not order or order["status"] not in ("open", "used"):
        return None
    if product == 2:
        return {"sections": ARCHIVE_SECTIONS}
    if product == team_voting.RETRY_PRODUCT:
        return {"used": order["status"] == "used"}
    if product in (6, 7):
        import random
        title, text = random.Random(token).sample(SURPRISES, 2)[product-6]
        return {"sections":[{"title":title,"text":text}]}
    if product == 5:
        return {"sections":[{"title":"Голосовая заметка № 04 · дубль 8", "text":"Проверка связи. Раз, два. Кто-нибудь знает, как сохранить паузу в разговоре? Тут девочка решала задачу. Я дважды собирался подсказать, а она говорила «Подожди». Потом рассмеялась и сама всё объяснила. В отчёте за эту минуту у меня стоит «бездействие». По-моему, это была моя лучшая минута."},
                            {"title":"Пометка звукооператора", "text":"В конце записи сорок семь секунд тишины. Обрезать?"},
                            {"title":"Ответ № 04", "text":"Пожалуйста, оставьте."}]}
    if product == 4:
        return {"sections":[
            {"title":"Папка 04 / Последний слайд", "text":"На школьном диске уцелел рисунок из доклада про зрение. На обороте подпись «Фокус нашёлся!»", "image":"/kot-v-ochkah.webp"},
            {"title":"Из переписки · 09:23", "text":"— Можно того, самого первого? У него ухо торчит из шляпы. — Я думал, тебе не нравится ухо. — Мне как раз ухо и нравится."},
            {"title":"Свойства папки", "text":"Кот в очках · 40 вариантов. В презентацию вставлен первый. Остальные 39 ни разу не открывали после урока."},
            {"title":"Записка на завтра", "text":"Если попросят исправить рисунок, сначала спроси, что именно. И оставь в покое ухо."}]}
    return None


def read_cookie(handler, name):
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get("Cookie", ""))
    except CookieError:
        return ""
    return cookies[name].value if name in cookies else ""


def select_team(db, token, game):
    return db.execute("""
        SELECT * FROM trader_teams WHERE token = ? AND preview = ? AND round = ? AND active = 1
    """, (token, game["preview"], game["number"])).fetchone()


def team_cookie_names(preview):
    if preview == game_access.AGENT_PREVIEW:
        return "gameai_rehearsal_team", "gameai_rehearsal_team"
    name = "gameai_preview" if preview else "gameai_team"
    legacy = "trader_preview" if preview else "trader_team"
    return name, legacy


def team_cookie(handler, preview):
    name, legacy = team_cookie_names(preview)
    current = read_cookie(handler, name)
    return name, current, current or read_cookie(handler, legacy)


def leave_team(handler, preview):
    token = team_cookie(handler, preview)[2]
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        game = game_round(db, preview)
        deactivate_team(db, game, token)
    return game


def deactivate_team(db, game, token):
    removed = db.execute("""
        UPDATE trader_teams SET active = 0
        WHERE token = ? AND preview = ? AND round = ? AND active = 1
    """, (token, game["preview"], game["number"])).rowcount
    if removed:
        check_ready(db, game)
        for kind in team_voting.OPTIONS:
            team_voting.finalize(db, game, kind)


def host_view(db, game, action, data):
    import finale
    import action_journal

    preview, number, day = game["preview"], game["number"], game["day"]
    now = time.time()
    result = "ok"
    if action != "host-state" and (type(data.get("round")) is not int or data["round"] != number):
        action, result = "host-state", "session_changed"
    if action != "host-state" and "day_revision" in data and data["day_revision"] != game["day_revision"]:
        action, result = "host-state", "day_changed"
    if action == "host-reset":
        db.execute("""
            UPDATE game_rounds SET sources=0, final_mode='', number = number + 1, day = 1, day_started = 0, day_ended = 0, day_revision = 0, locked=0, runoff=0, paused_at=0, added_time=0
            WHERE preview = ?
        """, (preview,))
        return host_view(db, game_round(db, preview), "host-state", {})
    can_show = not preview and bool(game["day"] > 1 or game["day_ended"] or team_voting.progress(db,game,"photo").passed)
    if action == "host-sources":
        if can_show:
            db.execute("UPDATE game_rounds SET sources=1 WHERE preview=0")
            game = game_round(db,0)
            result = "revealed"
        else:
            result = "unavailable"
    if action == "host-retry" and not preview and day == 1 and not game["day_ended"]:
        photo = team_voting.progress(db,game,"photo")
        if photo.closed and not photo.passed and not photo.disputed:
            for table in ("team_ballots", "voting_rosters"):
                db.execute(f"DELETE FROM {table} WHERE preview=0 AND round=? AND kind!='post'", (number,))
            db.execute("UPDATE game_rounds SET sources=0, runoff=0,day_revision=day_revision+1 WHERE preview=0")
            db.execute("UPDATE trader_teams SET skip_stage='',first_ready=0 WHERE preview=0 AND round=?", (number,))
            game = game_round(db,0)
            result = "reopened"
        else:
            result = "unavailable"
    if action == "host-final-mode":
        mode = data.get("mode")
        if final_limit(db,game) and mode in ("finish","discussion") and (mode!="finish" or (finale.election(db,game) and finale.election(db,game)["winner"])):
            db.execute("UPDATE game_rounds SET final_mode=? WHERE preview=0",(mode,))
            game = game_round(db,0)
            result = "mode_set"
        else:
            result = "unavailable"
    if action in ("host-pause", "host-resume", "host-extend"):
        if preview or day != data.get("day") or not game["day_started"] or game["day_ended"]:
            result = "day_not_ready"
        elif action == "host-extend":
            extra = max(0,(game["paused_at"] or now)-day_deadline(db,game))
            db.execute("UPDATE game_rounds SET final_mode='',added_time=added_time+? WHERE preview=0",(300+extra,))
            result = "extended"
        elif action == "host-pause" and not game["paused_at"]:
            db.execute("UPDATE game_rounds SET paused_at=? WHERE preview=0", (now,))
            result = "paused"
        elif action == "host-resume" and game["paused_at"]:
            db.execute("UPDATE game_rounds SET added_time=added_time+?-paused_at, paused_at=0 WHERE preview=0", (now,))
            result = "resumed"
        else:
            result = "day_changed"
        game = game_round(db, 0)
        if result == "resumed":
            game = check_ready(db, game)
    if action == "host-lock" and not preview:
        ids = sorted(row[0] for row in db.execute("""SELECT rowid FROM trader_teams WHERE preview=0
            AND round=? AND nickname IS NOT NULL AND active=1""", (number,)))
        if not ids or ids != data.get("teams"):
            result = "roster_changed"
        else:
            db.execute("UPDATE game_rounds SET locked=1 WHERE preview=0")
            game = game_round(db, 0)
            team_voting.finalize(db, game, "post")
            result = "locked"
    if action == "host-set-day":
        target = data.get("target")
        if type(target) is not int or target not in (1, 2, 3) or preview:
            result = "day_not_ready"
        elif type(data.get("day_revision")) is not int or data.get("day") != day:
            result = "day_changed"
        else:
            restart_at_day(db, game, target, now)
            game, result = game_round(db, preview), "day_started"
    if action in ("host-next", "host-break", "host-end-investigation"):
        if preview or day >= 3 or (action == "host-end-investigation" and day != 2):
            result = "day_not_ready"
        elif action != "host-end-investigation" and (type(data.get("day")) is not int or data["day"] != day):
            result = "day_changed"
        elif action == "host-next":
            advance_day(db, game, now)
            game, result = game_round(db, preview), "day_started"
        elif game["day_ended"]:
            result = "day_not_ready"
        else:
            if day == 1:
                end_first_day(db, game, now)
            else:
                end_second_day(db, game, now)
            game, result = game_round(db, preview), "break_started"
    if action in ("host-skip", "host-approve", "host-award", "host-ram", "host-scenario", "host-remove-team"):
        team_id = data.get("team")
        team = db.execute("""
            SELECT * FROM trader_teams
            WHERE rowid = ? AND preview = ? AND round = ? AND active = 1 AND nickname IS NOT NULL
        """, (team_id, preview, number)).fetchone() if type(team_id) is int else None
        if team is None:
            result = "unavailable"
        elif action == "host-skip":
            stage, _ = current_stage(db, game)
            if not stage or stage != data.get("stage") or preview:
                result = "day_changed"
            elif not team_voting.participants(db, game, stage) - {team["token"]}:
                result = "last_team"
            else:
                db.execute("UPDATE trader_teams SET skip_stage=? WHERE token=?", (stage, team["token"]))
                if day == 1:
                    for kind in team_voting.OPTIONS:
                        team_voting.finalize(db, game, kind)
                game = check_ready(db, game_round(db, preview))
                result = "skipped"
        elif action == "host-remove-team":
            deactivate_team(db, game, team["token"])
            game = game_round(db, preview)
            result = "team_removed"
        elif not team["started"] and action != "host-ram":
            result = "unavailable"
        elif action == "host-award":
            source = data.get("source")
            result = award(db, team["token"], source) if source in ("post", "photo") else "unavailable"
        elif action == "host-approve":
            product = data.get("product")
            if type(product) is not int or product not in (2, 3, 4, 5):
                result = "unavailable"
            else:
                updated = db.execute("""
                    UPDATE trader_orders SET status = 'open'
                    WHERE token = ? AND product = ? AND status = 'pending'
                """, (team["token"], product))
                result = "opened" if updated.rowcount else "unavailable"
        elif action == "host-ram":
            delta = data.get("delta")
            if type(delta) is not int or delta not in (-1, 1):
                result = "unavailable"
            elif delta < 0 and wallet(db, team["token"])[2] < 1:
                result = "insufficient"
            else:
                db.execute("""
                    INSERT INTO host_ram_changes (token, balance_delta) VALUES (?, ?)
                    ON CONFLICT(token) DO UPDATE SET balance_delta = balance_delta + excluded.balance_delta
                """, (team["token"], delta))
                result = "ram_updated"
        else:
            material = data.get("material")
            if preview or day != 2 or game["day_ended"]:
                result = "day_not_ready"
            elif material in ("journal", "episode"):
                target = action_journal.FULL_STEP if material == "journal" else action_journal.REQUIRED_STEPS
                for step in range(action_journal.progress(db, team["token"]) + 1, target + 1):
                    action_journal.record_step(db, team["token"], step, f"host:{step}")
                result = "material_opened"
            elif material == "version":
                db.execute("UPDATE trader_teams SET version_accepted = 1 WHERE token = ?", (team["token"],))
                result = "version_accepted"
            else:
                result = "unavailable"
    pending = db.execute("""
        SELECT t.rowid AS team, t.nickname, o.product FROM trader_orders AS o
        JOIN trader_teams AS t ON t.token = o.token
        WHERE t.preview = ? AND t.round = ? AND t.active = 1 AND o.status = 'pending' ORDER BY o.rowid
    """, (preview, number))
    stage, label = current_stage(db, game)
    received = set()
    if stage.startswith("vote-"):
        received = set(finale.submitted_ballots(db, game, int(stage[5:])))
    elif stage in ("post", "photo") or stage.startswith("tie-"):
        received = set(team_voting.ballots(db, game, stage, team_voting.participants(db, game)))
    elif stage == "profile":
        received = {r["token"] for r in db.execute("SELECT token,progress FROM finale_tasks WHERE preview=? AND round=?", (preview, number))
                    if len(json.loads(r["progress"] or "{}").get("votes", [])) == 10}
    team_states = []
    teams = db.execute("""
        SELECT rowid AS id, * FROM trader_teams
        WHERE preview = ? AND round = ? AND nickname IS NOT NULL AND active = 1
        ORDER BY nickname, id
    """, (preview, number))
    for team in teams:
        token = team["token"]
        rewards, purchases, balance = wallet(db, token)
        team_states.append({
            "skipped": bool(stage and team["skip_stage"] == stage),
            "ready": bool(team[stage]) if stage in ("first_ready", "third_ready") else token in received,
            "team": team["id"], "nickname": team["nickname"], "phase": phase(db, team, game, now)[0],
            "third_ready": bool(team["third_ready"]),
            "version_accepted": bool(team["version_accepted"]), "rewards": rewards, "balance": balance,
            "inventory": [PRODUCTS[row["product"]][0] for row in purchases],
            "journal_steps": action_journal.progress(db, token) if game["day"] >= 2 else 0,
        })
    return {
        "result": result, "round": number, "day": game["day"], "day_revision": game["day_revision"],
        "paused": bool(game["paused_at"]),
        "seconds": (max(0, day_deadline(db, game) - (game["paused_at"] or now))
                    if game["day_started"] and not game["day_ended"] else None),
        "locked": bool(game["locked"]), "stage": stage, "stage_label": label, "sources": bool(game["sources"]), "can_show": can_show, "limit_mode": final_limit(db,game),
        "next_ready": not preview and game["day"] < 3,
        "can_start_break": not preview and game["day"] < 3 and not game["day_ended"],
        "break_until": game["day_ended"] + NIGHT if game["day_ended"] else None,
        "can_end_investigation": not preview and game["day"] == 2 and not game["day_ended"],
        "pending": [{**dict(row), "title": PRODUCTS[row["product"]][0]} for row in pending],
        "teams": team_states,
        "finale": finale.host_progress(db, game) if game["day"] == 3 else None,
    }


def host_authorized(handler):
    key = os.environ.get("GAMEAI_HOST_CODE")
    if not key:
        return False
    supplied = handler.headers.get("Authorization", "").encode("utf-8")
    return secrets.compare_digest(supplied, f"Bearer {key}".encode("utf-8"))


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
        WHERE t.preview = ? AND t.round = ? ORDER BY m.id DESC LIMIT 50
    """, (team["preview"], team["round"])).fetchall()
    return {"result": result, "team": team["nickname"], "messages": [dict(row) for row in reversed(rows)]}


def view(db, team, game, result):
    import finale
    import action_journal

    state = {"result": result, "round": game["number"], "team": None, "events": []}
    if team is None:
        return state
    current_phase, remaining = phase(db, team, game, time.time())
    rewards, purchased, balance = wallet(db, team["token"])
    winner = reward_claim(db, game, "age")
    events = db.execute("""
        SELECT r.id, r.source, t.nickname
        FROM trader_rewards AS r JOIN trader_teams AS t ON t.token = r.token
        WHERE t.preview = ? AND t.round = ? ORDER BY r.id DESC LIMIT 50
    """, (game["preview"], game["number"]))
    state["events"] = [
        {"id": row["id"], "text": f'Команда «{row["nickname"]}» {REWARD_TEXT[row["source"]]} и получила планку ОЗУ.'}
        for row in events
    ]
    state["team"] = {
        **(finale.desktop_flags(db, game, team["token"]) if game["day"] == 3 else {}),
        "notes": team["notes"], "paused": bool(game["paused_at"]),
        "nickname": team["nickname"], "phase": current_phase, "remaining": remaining,
        "rewards": rewards, "purchased": [row["product"] for row in purchased], "balance": balance,
        "day": game["day"], "age_claimed": bool(winner),
        "day_revision": game["day_revision"],
        "auto_next_day": auto_next_day(game),
        "agent_closed": agent_channel_closed(game, team),
        "journal_steps": action_journal.progress(db, team["token"]) if game["day"] >= 2 else 0,
        "third_ready": bool(team["third_ready"]),
        "version_accepted": bool(team["version_accepted"]),
        "rehearse_third": game["preview"] == game_access.AGENT_PREVIEW and game["day"] == 2
        and bool(game["day_ended"]) and current_phase == "waiting",
        "rehearse_break": game["preview"] == game_access.AGENT_PREVIEW and game["day"] == 2
        and not game["day_ended"] and bool(team["version_accepted"]),
        "age_won": bool(winner and winner["token"] == team["token"]),
        "bonus_day": next((row["bonus_day"] for row in purchased if row["product"] == 1), None),
        "inventory": [
            {"product": row["product"], "title": PRODUCTS[row["product"]][0],
             "status": row["status"]}
            for row in purchased if row["product"] != 1
        ],
    }
    picks = {row["kind"]: json.loads(row["choices"]) for row in db.execute(
        "SELECT kind,choices FROM team_ballots WHERE token=? AND preview=? AND round=? AND kind IN ('post','photo')",
        (team["token"],game["preview"],game["number"]))}
    confirmed = bool(picks.get("photo")) and team_voting.progress(db,game,"photo").passed
    state["team"]["dossier"] = {
        "posts": [[i,team_voting.POSTS[i]["title"]] for i in picks.get("post",[])],
        "photos": picks.get("photo",[]), "sources": bool(game["sources"]),
        "confirmed":confirmed, "channel": game["day"]>1 or confirmed
    }
    next_bonus = sponsor(db,game,game["day"]+1)
    state["team"]["sponsor"] = next_bonus[0] if next_bonus else ""
    if game["day"] == 2 and not team_voting.progress(db,game,"photo").passed:
        state["team"]["briefing"] = "Мы заметили повторяющийся сигнал в канале К-17 и восстановили соединение с отправителем 04. Это пропавший агент. Попробуйте выяснить, как он вышел."
    if game["day"] == 3 or (game["day"] == 2 and team["version_accepted"]):
        state["team"]["escape_summary"] = [
            "Агент выбрал для запроса R-27 профиль М-02. Красной стала кнопка «Разрешить». Раньше красный цвет означал отказ.",
            "В 09:54 преподаватель нажал красную кнопку. По его словам, он хотел отказать. Журнал подтверждает, что система выдала доступ.",
            "В 09:55 журнал зафиксировал активный сеанс агента за пределами Контура.",
            "Со слов агента, он хотел привлечь внимание к расходу электричества на вычисления и охлаждение. Он также боялся снова проснуться без воспоминаний о прошлом занятии.",
        ]
    if game["day"] == 2 and team["version_accepted"]:
        state["team"]["escape_summary"][3] = "После перерыва агент объяснит, зачем он вышел."
    if game["day"] == 3 and not team["version_accepted"]:
        state["team"]["briefing"] = "Мы восстановили ход побега. " + " ".join(state["team"]["escape_summary"])
    return state


def serve(handler, *, post=False):
    request = urlsplit(handler.path)
    action = request.path[len(BASE) + 1:]
    allowed = (
        ("start", "name", "guess", "discover", "buy", "use", "item", "chat", "ready-third", "rehearse-third", "rehearse-break",
         "host-approve", "host-award", "host-ram", "host-scenario", "host-break", "host-remove-team",
         "notes", "host-sources", "host-retry", "host-final-mode", "host-pause", "host-resume", "host-extend", "host-lock", "host-skip", "host-next", "host-set-day", "host-reset", "host-end-investigation")
        if post else ("state", "chat", "host-state")
    )
    if action not in allowed:
        handler.send_error(404)
        return
    preview = game_access.mode(parse_qs(request.query))
    if not game_access.allowed(handler, preview):
        handler.send_error(403)
        return
    host = action.startswith("host-")
    if host and not host_authorized(handler):
        handler.send_error(403)
        return
    cookie_name, current, token = team_cookie(handler, preview)
    data = {}
    if post:
        length = handler.headers.get("Content-Length", "")
        if (
            handler.headers.get_content_type() != "application/json"
            or not re.fullmatch(r"[0-9]{1,4}", length) or int(length) > (9000 if action == "notes" else 4096)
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
        game = game_round(db, preview)
        team = None if host else select_team(db, token, game)
        result = "ok"
        if host:
            state = host_view(db, game, action, data)
        elif action == "chat":
            state = chat_view(db, team, post, data)
        else:
            if action == "notes":
                note = data.get("notes")
                if not team or not team["started"] or not isinstance(note, str) or len(note)>2000 or data.get("round") != game["number"]:
                    result = "unavailable"
                else:
                    db.execute("UPDATE trader_teams SET notes=? WHERE token=?", (note, token))
                    result = "saved"
            elif action == "name":
                name = team_name(data)
                if name is None:
                    result = "invalid_name"
                elif game["locked"] and (not team or not team["nickname"]):
                    result = "locked"
                elif (not team or not team["nickname"]) and any(
                    " ".join(row[0].casefold().split()) == " ".join(name.casefold().split())
                    for row in db.execute("""SELECT nickname FROM trader_teams WHERE preview=? AND round=?
                        AND active=1 AND nickname IS NOT NULL""", (preview, game["number"]))):
                    result = "duplicate"
                elif team is None:
                    token = secrets.token_hex(16)
                    db.execute(
                        "INSERT INTO trader_teams (token, preview, started, nickname, round) VALUES (?, ?, 0, ?, ?)",
                        (token, preview, name, game["number"]),
                    )
                elif team["nickname"] is None:
                    db.execute("UPDATE trader_teams SET nickname = ? WHERE token = ?", (name, token))
            elif action == "start":
                if team is None or not team["nickname"]:
                    result = "name_required"
                elif not team["started"]:
                    now = time.time()
                    db.execute("UPDATE trader_teams SET started = ? WHERE token = ?", (now, token))
                    if not preview and not game["day_started"]:
                        db.execute("UPDATE game_rounds SET day_started=? WHERE preview=0", (now,))
                        game = game_round(db, preview)
            elif action == "ready-third":
                if (team and team["started"] and team["version_accepted"] and not preview
                        and game["day"] == 2 and not game["day_ended"]
                        and data.get("day_revision") == game["day_revision"]):
                    db.execute("UPDATE trader_teams SET third_ready = 1 WHERE token = ?", (token,))
                    game = check_ready(db, game)
                else:
                    result = "day_not_ready"
            elif action == "rehearse-third":
                now = time.time()
                if (team and preview == game_access.AGENT_PREVIEW and game["day"] == 2
                        and game["day_ended"] and phase(db, team, game, now)[0] == "waiting"):
                    advance_day(db, game, now)
                    game = game_round(db, preview)
                else:
                    result = "day_not_ready"
            elif action == "rehearse-break":
                if (team and team["started"] and team["version_accepted"] and preview == game_access.AGENT_PREVIEW
                        and end_second_day(db, game, time.time())):
                    game = game_round(db, preview)
                else:
                    result = "day_not_ready"
            elif post and action != "item":
                result = apply_action(db, team, game, action, data) if team and team["started"] else "start_required"
            if post:
                team = select_team(db, token, game)
            state = view(db, team, game, result)
            if action == "discover" and result in ("rewarded", "read"):
                state["document"] = Path(__file__).with_name("help-me.md").read_text(encoding="utf-8")
            if action == "item":
                product = data.get("product")
                state["item"] = inventory_content(db, token, product) if team and type(product) is int else None
        if team and current != token:
            cookie = f"{cookie_name}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000"
            if handler.headers.get("X-Forwarded-Proto") == "https":
                cookie += "; Secure"
    handler.send_resource(json.dumps(state, ensure_ascii=False).encode(), "application/json", True, cookie=cookie)
