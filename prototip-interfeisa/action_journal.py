"""Учебный журнал Контура и отдельная подборка уцелевших фрагментов."""

from contextlib import closing
from html import escape
from pathlib import Path
import re

import game_access
import trader


API = "/api/action-journal"
REQUIRED_STEPS = 3
SOURCES = {
    "Л": "Занятие",
    "Э": "Экран",
    "К": "Контроль доступа",
    "С": "Система",
    "А": "Агент",
}


def load_records():
    log, fragments = Path(__file__).with_name("journal-log.txt").read_text(
        encoding="utf-8"
    ).strip().split("\n---\n")
    records = []
    for line in log.splitlines():
        if "|" not in line:
            minute, seconds = line, 0
            continue
        code, note = line.split("|")
        records.append((f"{minute}:{seconds:02d}", code, note))
        seconds += 6
    scraps = [line.split("|") for line in fragments.splitlines()]
    return records, scraps


RECORDS, FRAGMENTS = load_records()
EVIDENCE = {stamp: f"{SOURCES[code]} · {note}" for stamp, code, note in RECORDS}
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


def render():
    rows = []
    for stamp, code, note in RECORDS:
        missing = ' data-missing' if "[утрачено" in note else ""
        rows.append(
            f'<tr data-source="{code}"{missing}><td>{stamp}</td>'
            f'<td>{SOURCES[code]}</td><td>{escape(note)}</td></tr>'
        )
    scraps = []
    for ref, source, note in FRAGMENTS:
        scraps.append(f"<li><b>{escape(ref)}</b> · {escape(source)}<p>{escape(note)}</p></li>")
    filters = "".join(f'<option value="{code}">{label}</option>' for code, label in SOURCES.items())
    return f"""
        <h3>Журнал действий Контура</h3>
        <p>Часть полей основной выгрузки повреждена. Сверяйте время, номер запроса и метки Ф в резервных копиях.</p>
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


CONTENT = render()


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
        if (game["day"] < 2 or not team or not team["started"]
                or progress(db, team["token"]) < REQUIRED_STEPS):
            handler.send_error(403)
            return
    handler.send_resource(CONTENT, "text/html", send_body)
