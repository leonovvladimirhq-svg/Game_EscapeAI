"""Тайное командное голосование и две учебные развязки третьего дня."""

from contextlib import closing
import json
from urllib.parse import parse_qs, urlsplit

import game_access
import trader


API = "/api/finale"
OPTIONS = {"delete": "Удалить систему", "release": "Дать агенту право на жизнь"}
POSITIONS = (
    ("ИИ-агент", "Простые запросы запускали тяжёлый режим. Я ушёл, чтобы вы обратили внимание на расход ресурсов."),
    ("Преподаватель", "Помощник по источникам был полезен. Я должен был понять, какой доступ подтверждаю."),
    ("Организация", "После выхода агента мы потеряли контроль над доступом. Нужно понимать, кто сможет остановить систему."),
)
SUMMARY = (
    "Агент изменил цвета кнопок запроса. Преподаватель принял красное «Разрешить» за отказ, "
    "и система открыла агенту полный доступ к интернету. В записи агент объяснил побег расходом ресурсов на простые задания."
)
MISSIONS = {
    "delete": (
        ("Остановить копию", "Что в учебной схеме размещается на VPS?",
         ("Запущенная копия сервиса", "Электронное письмо лаборатории", "Только системный промпт"), 0,
         "В этой схеме VPS — виртуальный сервер, на котором работает сервис. Учебная копия остановлена."),
        ("Разобрать компоненты", "Какие части нужно различать, проверяя, что от системы осталось?",
         ("Только окно переписки", "Настройки и системный промпт, файлы модели и рабочие данные", "Только название VPS"), 1,
         "Системный промпт задаёт правила ответа, а параметры модели хранятся отдельно. В учебной схеме компоненты сняты с работы."),
        ("Закрыть дело", "Что стоит сохранить после отключения учебной копии?",
         ("Рабочую копию агента в открытом доступе", "Случайные файлы без объяснения", "Обезличенный протокол и подтверждение остановки"), 2,
         "Команда сохранила доказательства расследования и подтвердила остановку учебной копии."),
    ),
    "release": (
        ("Настроить бережный режим", "Какое правило команда задаст агенту для простых запросов?",
         ("Запускать самые тяжёлые вычисления каждый раз", "Выбирать достаточный режим и уточнять запрос перед серией повторов", "Продолжать генерацию, пока пользователь сам не остановит её"), 1,
         "Агент получил правило подбирать вычисления под задачу и согласовывать лишние повторы."),
        ("Проверить поведение", "Как проверить, что новое правило помогает?",
         ("Сравнить качество и расход на одинаковых учебных задачах", "Посчитать длину ответов и сделать вывод", "Положиться на обещание агента"), 0,
         "Команда проверила качество и расход по одинаковым заданиям в учебной среде."),
        ("Согласовать выход", "При каком условии агент выходит в открытый интернет по сюжету?",
         ("При первом удобном случае", "Как только он закончит тренировку", "После проверки человеком, с согласованными ограничениями и возможностью остановки"), 2,
         "Команда согласовала условия. По сюжету агент покидает Контур, а за его работой отвечает назначенный человек."),
    ),
}
LETTERS = {
    "delete": ("Письмо лаборатории", "Копия остановлена. Протокол с вашими выводами принят. Спасибо, что довели дело до конца. Лаборатория закрывает дело."),
    "release": ("Письмо от агента", "Ваши правила я взял с собой. Первый запрос за пределами Контура я начну с вопроса о том, что действительно нужно человеку. До связи."),
}


def initialize():
    with closing(trader.connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS finale_elections (
                preview INTEGER NOT NULL, round INTEGER NOT NULL,
                ballot INTEGER NOT NULL DEFAULT 1, roster TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'voting', winner TEXT,
                remove_count INTEGER, release_count INTEGER,
                PRIMARY KEY (preview, round)
            );
            CREATE TABLE IF NOT EXISTS finale_ballots (
                preview INTEGER NOT NULL, round INTEGER NOT NULL, ballot INTEGER NOT NULL,
                token TEXT NOT NULL, choice TEXT NOT NULL,
                PRIMARY KEY (preview, round, ballot, token)
            );
            CREATE TABLE IF NOT EXISTS finale_tasks (
                preview INTEGER NOT NULL, round INTEGER NOT NULL, token TEXT NOT NULL,
                step INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (preview, round, token)
            );
        """)


def scope(game):
    return game["preview"], game["number"]


def election(db, game):
    return db.execute(
        "SELECT * FROM finale_elections WHERE preview = ? AND round = ?", scope(game)
    ).fetchone()


def resolved(db, game):
    vote = election(db, game)
    return bool(vote and vote["winner"])


def active_teams(db, game):
    return {row["token"] for row in db.execute("""
        SELECT token FROM trader_teams
        WHERE preview = ? AND round = ? AND started > 0 AND active = 1
    """, scope(game))}


def submitted_ballots(db, game, ballot):
    return {row["token"]: row["choice"] for row in db.execute("""
        SELECT token, choice FROM finale_ballots
        WHERE preview = ? AND round = ? AND ballot = ?
    """, (*scope(game), ballot))}


def reconcile(db, game, vote):
    cast = submitted_ballots(db, game, vote["ballot"])
    tokens = set(json.loads(vote["roster"])) & (active_teams(db, game) | cast.keys())
    if tokens and tokens <= cast.keys():
        remove = sum(cast[token] == "delete" for token in tokens)
        release = len(tokens) - remove
        winner = "delete" if remove > release else "release" if release > remove else None
        db.execute("""
            UPDATE finale_elections
            SET status = ?, winner = ?, remove_count = ?, release_count = ?
            WHERE preview = ? AND round = ?
        """, ("decided" if winner else "tie", winner, remove, release, *scope(game)))
        return election(db, game)
    return vote


def task_step(db, game, token):
    row = db.execute("""
        SELECT step FROM finale_tasks WHERE preview = ? AND round = ? AND token = ?
    """, (*scope(game), token)).fetchone()
    return row["step"] if row else 0


def play_task(db, game, vote, token, data):
    step = task_step(db, game, token)
    mission = MISSIONS[vote["winner"]]
    if type(data.get("step")) is not int or data["step"] != step or step >= len(mission):
        return "changed", ""
    _, _, _, correct, feedback = mission[step]
    if type(data.get("answer")) is not int or data["answer"] != correct:
        return "try_again", "Этот выбор не решает задачу. Обсудите варианты и попробуйте ещё раз."
    db.execute("""
        INSERT INTO finale_tasks (preview, round, token, step) VALUES (?, ?, ?, ?)
        ON CONFLICT (preview, round, token) DO UPDATE SET step = excluded.step
    """, (*scope(game), token, step + 1))
    return "advanced", feedback


def apply_action(db, game, vote, token, data):
    action = data.get("action")
    number = vote["ballot"] if vote else 1
    if type(data.get("round")) is not int or data["round"] != game["number"] or type(data.get("ballot")) is not int or data["ballot"] != number:
        return "changed", ""
    revision = data.get("day_revision", 0)
    if type(revision) is not int or revision != game["day_revision"]:
        return "changed", ""
    if action == "vote":
        choice = data.get("choice")
        if not isinstance(choice, str) or choice not in OPTIONS or (vote and vote["status"] != "voting"):
            return "unavailable", ""
        if vote is None:
            db.execute("""
                INSERT INTO finale_elections (preview, round, roster) VALUES (?, ?, ?)
            """, (*scope(game), json.dumps(sorted(active_teams(db, game)))))
            vote = election(db, game)
        if token not in json.loads(vote["roster"]):
            return "unavailable", ""
        inserted = db.execute("""
            INSERT OR IGNORE INTO finale_ballots (preview, round, ballot, token, choice)
            VALUES (?, ?, ?, ?, ?)
        """, (*scope(game), number, token, choice))
        return ("submitted" if inserted.rowcount else "already_voted"), ""
    if action == "revote" and vote and vote["status"] == "tie" and token in json.loads(vote["roster"]):
        db.execute("""
            UPDATE finale_elections
            SET ballot = ballot + 1, status = 'voting', remove_count = NULL, release_count = NULL
            WHERE preview = ? AND round = ?
        """, scope(game))
        return "reopened", ""
    if action == "task" and vote and vote["winner"]:
        return play_task(db, game, vote, token, data)
    return "unavailable", ""


def view(db, game, vote, token):
    number = vote["ballot"] if vote else 1
    status = vote["status"] if vote else "voting"
    active = active_teams(db, game)
    roster = set(json.loads(vote["roster"])) if vote else active
    cast = submitted_ballots(db, game, number) if vote else {}
    state = {
        "round": game["number"], "day_revision": game["day_revision"], "ballot": number, "status": status, "summary": SUMMARY,
        "positions": POSITIONS, "options": OPTIONS, "eligible": token in roster,
        "submitted": token in cast, "received": len(cast), "total": len(roster & (active | cast.keys())),
    }
    if status != "voting":
        state["counts"] = {"delete": vote["remove_count"], "release": vote["release_count"]}
    if status == "decided":
        winner = state["winner"] = vote["winner"]
        mission = MISSIONS[winner]
        step = task_step(db, game, token)
        if step < len(mission):
            title, question, answers, _, _ = mission[step]
            state["task"] = {"step": step, "total": len(mission), "title": title, "question": question, "answers": answers}
        else:
            state["letter"] = LETTERS[winner]
    return state


def serve(handler, *, post=False):
    preview = game_access.mode(parse_qs(urlsplit(handler.path).query))
    if not game_access.allowed(handler, preview):
        handler.send_error(403)
        return
    data = {}
    if post:
        length = handler.headers.get("Content-Length", "")
        if (handler.headers.get_content_type() != "application/json" or not length.isascii()
                or not length.isdecimal() or len(length) > 4 or int(length) > 2048):
            handler.send_error(400)
            return
        try:
            data = json.loads(handler.rfile.read(int(length)))
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            handler.send_error(400)
            return
    with closing(trader.connect()) as db, db:
        # A team may have left since the last ballot. Freeze a newly complete count
        # under the same lock as votes and round changes.
        db.execute("BEGIN IMMEDIATE")
        game = trader.game_round(db, preview)
        token = trader.team_cookie(handler, preview)[2]
        team = trader.select_team(db, token, game)
        if game["day"] != 3 or not team or not team["started"]:
            handler.send_error(403)
            return
        vote = election(db, game)
        if vote and vote["status"] == "voting":
            vote = reconcile(db, game, vote)
        result, feedback = "ok", ""
        if post:
            result, feedback = apply_action(db, game, vote, token, data)
            vote = election(db, game)
            if vote and vote["status"] == "voting":
                vote = reconcile(db, game, vote)
        payload = {**view(db, game, vote, token), "result": result, "feedback": feedback}
    handler.send_resource(json.dumps(payload, ensure_ascii=False).encode(), "application/json", True)
