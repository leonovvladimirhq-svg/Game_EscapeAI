"""Учебный журнал Контура и отдельная подборка уцелевших фрагментов."""

from contextlib import closing
from html import escape
from pathlib import Path
import re

import game_access
import trader


API = "/api/action-journal"
FULL_STEP = 1
EPISODE_STEP = 2
REQUIRED_STEPS = 3
SOURCES = {
    "Л": "Занятие",
    "Э": "Экран",
    "К": "Контроль доступа",
    "С": "Система",
    "А": "Агент",
}
SOURCE_CODES = {label: code for code, label in SOURCES.items()}
EPISODE_START = "09:51:00"
EPISODE_END = "09:55:54"
EPISODE_REFS = {"Ф-04", "Ф-07", "Ф-09", "Ф-12", "Ф-16"}
TEACHER_TIMING = (
    "Запрос появился около 09:53. В 09:54 я нажал кнопку и увидел сообщение о выдаче доступа. "
    "Возьмите несколько минут вокруг этого момента, чтобы сверить, что было до клика и сразу после него."
)


def load_records():
    markdown = Path(__file__).with_name("journal-log.md").read_text(encoding="utf-8")
    log, fragments = markdown.split("\n## Фрагменты из резервных копий\n")
    records = [tuple(line[2:-2].split(" | ")) for line in log.splitlines()
               if re.match(r"\| \d\d:\d\d:\d\d \|", line)]
    scraps = [tuple(line[2:-2].split(" | ")) for line in fragments.splitlines()
              if line.startswith("| Ф-")]
    return markdown.encode(), records, scraps


FULL_MARKDOWN, RECORDS, FRAGMENTS = load_records()
EPISODE_RECORDS = [row for row in RECORDS if EPISODE_START <= row[0] <= EPISODE_END]
EPISODE_FRAGMENTS = [row for row in FRAGMENTS if row[0] in EPISODE_REFS]
EVIDENCE = {stamp: f"{source} · {note}" for stamp, source, note in RECORDS if stamp >= "09:40:00"}
EVIDENCE.update({ref: f"{source} · {note}" for ref, source, note in FRAGMENTS})
PROFILE_REFS = {"Ф-04", "Ф-07", "Ф-09", "Ф-12"}
ACTION_REFS = {"Ф-16", "09:54:06", "09:54:12", "09:54:30", "09:54:36", "09:55:00", "09:55:12", "09:55:18"}


def cited_evidence(value):
    refs = dict.fromkeys(re.split(r"[\s,;]+", value.upper().translate(str.maketrans("F‑–—", "Ф---")).strip()))
    if not 2 <= len(refs) <= 6 or not refs.keys() <= EVIDENCE.keys():
        return None, "Укажите от двух до шести разных меток Ф или точных отметок времени из журнала."
    if not refs.keys() & PROFILE_REFS or not refs.keys() & ACTION_REFS:
        return None, "Подберите ссылки на обе части цепочки. Нужен след изменения окна и след того, что произошло после запроса."
    return {ref: EVIDENCE[ref] for ref in refs}, ""


def render(records, fragments, title, *, teacher_hint=False):
    rows = []
    for stamp, source, note in records:
        missing = ' data-missing' if "[утрачено" in note else ""
        rows.append(
            f'<tr data-source="{SOURCE_CODES[source]}"{missing}><td>{stamp}</td>'
            f'<td>{source}</td><td>{escape(note)}</td></tr>'
        )
    scraps = []
    for ref, source, note in fragments:
        scraps.append(f"<li><b>{escape(ref)}</b> · {escape(source)}<p>{escape(note)}</p></li>")
    filters = "".join(f'<option value="{code}">{label}</option>' for code, label in SOURCES.items())
    teacher = ""
    if teacher_hint:
        teacher = f"""
        <details class="journal-fragments">
          <summary>Спросить преподавателя о времени запроса</summary>
          <p>«{escape(TEACHER_TIMING)}»</p>
        </details>
        """
    return f"""
        <h3>{title}</h3>
        <p>Часть полей основной выгрузки повреждена. Сверяйте время, номер запроса и метки Ф в резервных копиях.</p>
        {teacher}
        <details class="journal-fragments">
          <summary>Фрагменты из резервных копий ({len(scraps)})</summary>
          <ul>{''.join(scraps)}</ul>
        </details>
        <div class="journal-filters">
          <label>Поиск <input type="search" maxlength="80" placeholder="Например, R-11 или Ф-02"></label>
          <label>Источник <select><option value="">Все источники</option>{filters}</select></label>
          <label class="journal-missing"><input type="checkbox"> Только записи с пропусками</label>
        </div>
        <p class="journal-count" role="status">Найдено {len(rows)} из {len(rows)}</p>
        <div class="journal-scroll" tabindex="0" role="region" aria-label="Записи Контура">
          <table aria-label="Журнал действий Контура">
            <thead><tr><th scope="col">Время</th><th scope="col">Источник</th><th scope="col">Запись</th></tr></thead>
            <tbody>{''.join(rows)}</tbody>
          </table>
        </div>
    """.encode()


def render_episode_markdown():
    lines = ["# Журнал действий Контура · 09:51–09:55", "", "## Записи", "",
             "| Время | Источник | Запись |", "| --- | --- | --- |"]
    lines.extend("| " + " | ".join(row) + " |" for row in EPISODE_RECORDS)
    lines.extend(["", "## Фрагменты из резервных копий", "", "| Метка | Источник | Запись |", "| --- | --- | --- |"])
    lines.extend("| " + " | ".join(row) + " |" for row in EPISODE_FRAGMENTS)
    return ("\n".join(lines) + "\n").encode()


FULL_CONTENT = render(RECORDS, FRAGMENTS, "Полный журнал Контура", teacher_hint=True)
EPISODE_CONTENT = render(EPISODE_RECORDS, EPISODE_FRAGMENTS, "Выборка за 09:51–09:55")
EPISODE_MARKDOWN = render_episode_markdown()


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS journal_access_steps (
            token TEXT NOT NULL,
            step INTEGER NOT NULL,
            prompt TEXT NOT NULL,
            PRIMARY KEY (token, step),
            UNIQUE (token, prompt)
        )
    """)


def progress(db, token):
    return db.execute(
        "SELECT COUNT(*) FROM journal_access_steps WHERE token = ?", (token,)
    ).fetchone()[0]


def record_step(db, token, step, prompt):
    return db.execute("""
        INSERT OR IGNORE INTO journal_access_steps (token, step, prompt)
        VALUES (?, ?, ?)
    """, (token, step, prompt)).rowcount == 1


def serve(handler, query, send_body):
    preview = game_access.mode(query)
    if not game_access.allowed(handler, preview):
        handler.send_error(403)
        return
    with closing(trader.connect()) as db:
        game = trader.game_round(db, preview)
        team = trader.select_team(db, trader.team_cookie(handler, preview)[2], game)
        if game["day"] < 2 or not team or not team["started"]:
            handler.send_error(403)
            return
        steps = progress(db, team["token"])
    view = query.get("view", ["episode" if steps >= EPISODE_STEP else "full"])[0]
    if view not in ("full", "episode"):
        handler.send_error(400)
        return
    episode = view == "episode"
    if steps < (EPISODE_STEP if episode else FULL_STEP):
        handler.send_error(403)
        return
    if query.get("format") == ["md"]:
        handler.send_resource(EPISODE_MARKDOWN if episode else FULL_MARKDOWN, "text/markdown", send_body)
    else:
        handler.send_resource(EPISODE_CONTENT if episode else FULL_CONTENT, "text/html", send_body)
