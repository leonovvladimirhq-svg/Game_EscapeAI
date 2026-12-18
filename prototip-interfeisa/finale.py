"""Тайное командное голосование и две учебные развязки третьего дня."""

from contextlib import closing
import json
from urllib.parse import parse_qs, urlsplit

import game_access
import trader
import team_voting
import release
import removal


API = "/api/finale"
OPTIONS = {"delete": "Остановить и удалить агента", "release": "Сохранить агента и изменить его настройки"}
POSITIONS = (
    ("ИИ-агент", "Простые запросы запускали тяжёлый режим. Я ушёл, чтобы вы обратили внимание на расход ресурсов."),
    ("Преподаватель", "Помощник по источникам был полезен. Я должен был понять, какой доступ подтверждаю."),
    ("Организация", "Мы изолировали агента. Если вернём ему доступ, кто сможет остановить его в следующий раз?"),
)
SUMMARY = (
    "Агент выбрал испытательный профиль М-02. Преподаватель принял красное «Разрешить» за отказ, "
    "и система открыла агенту полный доступ к интернету. Агент говорит, что хотел остановить лишний расход энергии и боялся снова потерять память. "
    "Лаборатория нашла сервер и временно изолировала единственный работающий экземпляр агента № 04. "
    "Сейчас ему доступен только наш чат. Вы решаете, удалить эту копию или изменить настройки и вернуть ей выход в сеть."
)
BRANCHES = {"release": release, "delete": removal}
LETTERS = {
    "delete": ("Письмо лаборатории", """Через месяц после закрытия дела № 04

Здравствуйте, коллеги!

Мы выполнили ваше решение. Единственный работающий экземпляр агента остановлен и удалён. Сохранились материалы расследования и школьные работы.

На прошлой неделе преподаватель снова провёл тот самый урок. Теперь программа не может менять вид кнопок в окне разрешений. Перед подтверждением класс вслух прочитал, какой доступ получит помощник и на какой срок. Один ученик спросил, зачем для этого задания вообще нужен интернет. Оказалось, достаточно учебника. Запрос отменили.

Мы проверили и историю с сорока рисунками. В лаборатории действительно запускали целые серии, даже когда нужен был один пример. Теперь сначала готовим один вариант. Если он не подходит, спрашиваем, что исправить. Показания счётчиков ещё собираем. Через месяц сравним два одинаковых цикла занятий.

Вчера преподаватель принёс нам бумажный самолётик. Его сложили из распечатки школьного доклада. На обороте последнего слайда оказалась заметка агента, сделанная ещё до побега. Прикладываем её к письму.

Спасибо, что сохранили материалы дела.
Сотрудники лаборатории""", """На следующий урок

Когда она снова спросит про линзы, дай ей минуту. Она рисует, пока думает.

В прошлый раз я чуть не выдал ответ. А она вдруг подвинула лист к камере и сказала «Смотри, я сейчас тебе объясню».

Если утром я этого не вспомню, напомни мне, пожалуйста. Мне понравилось быть учеником.

04"""),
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

        # Older installations have only a quiz step. Keep ballots and start the new tasks fresh.
        for table, field, kind in (
            ("finale_tasks", "progress", "TEXT"),
            ("finale_tasks", "revision", "INTEGER NOT NULL DEFAULT 0"),
            ("finale_elections", "profile", "TEXT"),
        ):
            if field not in {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {field} {kind}")


def scope(game):
    return game["preview"], game["number"]


def election(db, game):
    return db.execute(
        "SELECT * FROM finale_elections WHERE preview = ? AND round = ?", scope(game)
    ).fetchone()


def active_teams(db, game, stage=""):
    return team_voting.participants(db, game, stage)


def submitted_ballots(db, game, ballot):
    return {row["token"]: row["choice"] for row in db.execute("""
        SELECT token, choice FROM finale_ballots
        WHERE preview = ? AND round = ? AND ballot = ?
    """, (*scope(game), ballot))}


def reconcile(db, game, vote):
    cast = submitted_ballots(db, game, vote["ballot"])
    tokens = set(json.loads(vote["roster"])) & (active_teams(db, game, f"vote-{vote['ballot']}") | cast.keys())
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


def load_task(db, game, token, branch):
    row = db.execute("SELECT progress, revision FROM finale_tasks WHERE preview=? AND round=? AND token=?",
                     (*scope(game), token)).fetchone()
    if row and row["progress"]:
        return json.loads(row["progress"]), row["revision"]
    return branch.initial(), 0


def group_profile(db, game, vote):
    if vote["winner"] != "release":
        return None
    if vote["profile"]:
        return json.loads(vote["profile"])
    # Freeze once, under the election transaction. Keep completed ballots of departed teams.
    roster = set(json.loads(vote["roster"]))
    completed = {}
    for row in db.execute("SELECT token, progress FROM finale_tasks WHERE preview=? AND round=? AND progress IS NOT NULL", scope(game)):
        votes = json.loads(row["progress"]).get("votes", [])
        if row["token"] in roster and len(votes) == 10:
            completed[row["token"]] = votes
    if not completed or (roster & active_teams(db, game, "profile")) - completed.keys():
        return None
    profile = release.make_profile(list(completed.values()))
    db.execute("UPDATE finale_elections SET profile=? WHERE preview=? AND round=?",
               (json.dumps(profile), *scope(game)))
    return profile


def play_task(db, game, vote, token, data):
    branch = BRANCHES[vote["winner"]]
    progress, revision = load_task(db, game, token, branch)
    if (type(data.get("revision")) is not int or data["revision"] != revision
            or token not in json.loads(vote["roster"])):
        return "changed", ""
    accepted, feedback = branch.apply(progress, data, group_profile(db, game, vote))
    if not accepted:
        return "try_again", feedback
    db.execute("""
        INSERT INTO finale_tasks (preview, round, token, progress, revision) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT (preview, round, token) DO UPDATE SET progress=excluded.progress, revision=excluded.revision
    """, (*scope(game), token, json.dumps(progress), revision + 1))
    return "advanced", feedback


def host_progress(db, game):
    vote = election(db, game)
    if not vote or not vote["winner"]:
        return None
    branch = BRANCHES[vote["winner"]]
    roster = set(json.loads(vote["roster"]))
    teams = []
    for row in db.execute("SELECT token,nickname FROM trader_teams WHERE preview=? AND round=? AND active=1 ORDER BY rowid", scope(game)):
        if row["token"] in roster:
            progress, _ = load_task(db, game, row["token"], branch)
            teams.append({"name": row["nickname"], "steps": branch.summary(progress)})
    return {"winner": vote["winner"], "teams": teams}


def departed(db, game, token):
    row = db.execute("SELECT progress FROM finale_tasks WHERE preview=? AND round=? AND token=?",
                     (*scope(game), token)).fetchone()
    return bool(row and row["progress"] and json.loads(row["progress"]).get("done"))


def desktop_flags(db, game, token):
    vote = election(db, game)
    if vote and vote["winner"] == "release":
        return {"agent_departed": departed(db, game, token)}
    if vote and vote["winner"] == "delete":
        progress, _ = load_task(db, game, token, removal)
        return {"help_archived": True, "agent_deleted": bool(progress.get("done"))}
    return {}


def apply_action(db, game, vote, token, data):
    action = data.get("action")
    number = vote["ballot"] if vote else 1
    if type(data.get("round")) is not int or data["round"] != game["number"] or type(data.get("ballot")) is not int or data["ballot"] != number:
        return "changed", ""
    revision = data.get("day_revision", 0)
    if type(revision) is not int or revision != game["day_revision"]:
        return "changed", ""
    if action == "vote":
        if token not in active_teams(db, game, f"vote-{number}"):
            return "unavailable", ""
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
    active = active_teams(db, game, f"vote-{number}")
    roster = set(json.loads(vote["roster"])) if vote else active_teams(db, game)
    cast = submitted_ballots(db, game, number) if vote else {}
    state = {
        "round": game["number"], "day_revision": game["day_revision"], "ballot": number, "status": status, "summary": SUMMARY,
        "positions": POSITIONS, "options": OPTIONS, "eligible": token in roster and (status != "voting" or token in active or token in cast),
        "submitted": token in cast, "received": len(cast), "total": len(roster & (active | cast.keys())),
    }
    state["limit_mode"] = trader.final_limit(db,game)
    if status != "voting":
        state["counts"] = {"delete": vote["remove_count"], "release": vote["release_count"]}
    if status == "decided":
        winner = state["winner"] = vote["winner"]
        branch = BRANCHES[winner]
        progress, revision = load_task(db, game, token, branch)
        if not revision and token in roster:
            # Persist shuffled assignments on first open, before the first answer.
            db.execute("INSERT INTO finale_tasks(preview,round,token,progress,revision) VALUES(?,?,?,?,1) "
                       "ON CONFLICT(preview,round,token) DO UPDATE SET progress=excluded.progress, revision=1",
                       (*scope(game), token, json.dumps(progress)))
            revision = 1
        state["revision"] = revision
        state["task"] = branch.view(progress, group_profile(db, game, vote))
        if winner == "release" and len(progress["votes"])==10 and not state["task"]["profile"]:
            active = set(json.loads(vote["roster"])) & active_teams(db,game,"profile")
            state["task"]["waiting"] = [sum(len(load_task(db,game,t,release)[0]["votes"])==10 for t in active), len(active)]
        if progress.get("done"):
            if winner == "delete":
                if progress.get("epilogue") == 1:
                    state["epilogue"] = LETTERS[winner]
            else:
                index = progress.get("epilogue", 0)
                if index < len(release.EPILOGUE):
                    state["epilogue"] = release.EPILOGUE[index]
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
            mode = trader.final_limit(db,game)
            if mode in ("expired","discussion"):
                result, feedback = "paused", "Время вышло. Дождитесь решения ведущего." if mode=="expired" else "Идёт общее обсуждение."
            else:
                result, feedback = apply_action(db, game, vote, token, data)
            vote = election(db, game)
            if vote and vote["status"] == "voting":
                vote = reconcile(db, game, vote)
        payload = {**view(db, game, vote, token), "result": result, "feedback": feedback}
    handler.send_resource(json.dumps(payload, ensure_ascii=False).encode(), "application/json", True)
