"""Приватный диалог команды с персонажем второго дня."""

from contextlib import closing
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

import game_access
import trader


API = "/api/agent"
ROOT = Path(__file__).resolve().parent
PROMPT = (ROOT / "agent-prompt.txt").read_text(encoding="utf-8")
PROFILE_EVIDENCE = (
    "\n\nОткрытый факт для сверки. Команда сослалась на запись о выборе оформления. "
    "Для запроса на полный доступ ты сознательно выбрал испытательный профиль М-02, "
    "рассчитывая на привычную реакцию преподавателя на цвет. "
    "Ты видел свой предпросмотр. Экран преподавателя и его действия тебе не были видны. "
    "Отвечай на вопрос команды в пределах этого факта и того, что она процитировала."
)
GREETING = "Связь появилась. Я на линии. Вы пришли узнать, как мне удалось выйти?"
FALLBACK = "Связь снова прервалась. Мой запрос на доступ должен быть в журнале. Попробуйте отправить вопрос ещё раз."
MAX_TURNS = 24
HOURLY_LIMIT = 180
TIMEOUT = 22


def initialize():
    with closing(trader.connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS agent_turns (
                id INTEGER PRIMARY KEY,
                token TEXT NOT NULL,
                question TEXT NOT NULL,
                reply TEXT,
                pending INTEGER NOT NULL DEFAULT 1,
                created REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS agent_turns_team ON agent_turns (token, id);
            CREATE INDEX IF NOT EXISTS agent_turns_created ON agent_turns (created);
        """)


def messages(db, token, limit):
    rows = db.execute("""
        SELECT question, reply FROM agent_turns
        WHERE token = ? AND reply IS NOT NULL ORDER BY id DESC LIMIT ?
    """, (token, limit)).fetchall()
    return [
        {"role": role, "content": row[column]}
        for row in reversed(rows)
        for role, column in (("user", "question"), ("assistant", "reply"))
    ]


def scene_prompt(history, question):
    player_messages = [message["content"] for message in history if message["role"] == "user"]
    for message in [*player_messages, question]:
        citation = message.casefold().translate(str.maketrans("‑–—", "---"))
        fragment = "ф-07" in citation or "ф-12" in citation
        profile_and_request = ("м-02" in citation or "m-02" in citation) and (
            "r-27" in citation or "р-27" in citation
        )
        if (fragment or profile_and_request) and re.search(r"агент|\bии\b", citation) and re.search(
            r"выбр|выби|выбор|источник", citation
        ):
            return PROMPT + PROFILE_EVIDENCE
    return PROMPT


def model_reply(history, question):
    base = os.environ.get("GAMEAI_AGENT_BASE_URL", "").rstrip("/")
    model = os.environ.get("GAMEAI_AGENT_MODEL", "")
    key = os.environ.get("GAMEAI_AGENT_API_KEY", "")
    if not base or not model:
        return None
    data = {
        "model": model,
        "messages": [
            {"role": "system", "content": scene_prompt(history, question)},
            *history,
            {"role": "user", "content": question},
        ],
        "max_tokens": 320,
        "temperature": 0.4,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = Request(f"{base}/chat/completions", json.dumps(data).encode(), headers, method="POST")
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            answer = json.loads(response.read(256 * 1024))["choices"][0]["message"]["content"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    if not isinstance(answer, str):
        return None
    answer = re.sub(r"<think>.*?(?:</think>|$)", "", answer, flags=re.DOTALL).strip()
    return answer[:2000] or None


def reserve_turn(db, token, question):
    history = messages(db, token, 6)
    now = time.time()
    counts = db.execute("""
        SELECT COUNT(*) AS total,
               MAX(CASE WHEN pending = 1 AND created > ? THEN 1 ELSE 0 END) AS busy
        FROM agent_turns WHERE token = ?
    """, (now - 45, token)).fetchone()
    if counts["busy"]:
        return "busy", None, history
    hourly = db.execute("SELECT COUNT(*) FROM agent_turns WHERE created > ?", (now - 3600,)).fetchone()[0]
    if counts["total"] >= MAX_TURNS or hourly >= HOURLY_LIMIT:
        return "limit", None, history
    turn = db.execute("INSERT INTO agent_turns(token,question,created) VALUES (?,?,?)", (token, question, now))
    return "ok", turn.lastrowid, history


def serve(handler, *, post=False):
    preview = game_access.mode(parse_qs(urlsplit(handler.path).query))
    if not game_access.allowed(handler, preview):
        handler.send_error(403)
        return
    question = ""
    if post:
        length = handler.headers.get("Content-Length", "")
        if (handler.headers.get_content_type() != "application/json"
                or not re.fullmatch(r"[0-9]{1,4}", length) or int(length) > 4096):
            handler.send_error(400)
            return
        try:
            body = json.loads(handler.rfile.read(int(length)))
        except (ValueError, RecursionError):
            body = None
        question = body.get("question", "") if isinstance(body, dict) else ""
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 800:
            handler.send_error(400)
            return
        question = question.strip().encode("utf-8", errors="replace").decode()
    with closing(trader.connect()) as db, db:
        if post:
            db.execute("BEGIN IMMEDIATE")
        game = trader.game_round(db, preview)
        team = trader.select_team(db, trader.team_cookie(handler, preview)[2], game)
        if game["day"] < 2 or not team or not team["started"]:
            handler.send_error(403)
            return
        token = team["token"]
        result, turn, history = reserve_turn(db, token, question) if post else ("ok", None, [])
    if turn:
        answer = model_reply(history, question)
        with closing(trader.connect()) as db, db:
            db.execute("UPDATE agent_turns SET pending = 0, reply = ? WHERE id = ?", (answer, turn))
        if not answer:
            result = "offline"
    with closing(trader.connect()) as db:
        transcript = messages(db, token, MAX_TURNS)
    payload = {"result": result, "messages": [{"role": "assistant", "content": GREETING}, *transcript]}
    if result == "offline":
        payload["feedback"] = FALLBACK
    handler.send_resource(json.dumps(payload, ensure_ascii=False).encode(), "application/json", True)
