"""Учебная фотогалерея и проверка пяти кадров."""

from html import escape
import json
from pathlib import Path


FRAMES = {
    item["id"]: item for item in json.loads(
        Path(__file__).with_name("photo-gallery.json").read_text(encoding="utf-8")
    )
}
GENERATED = {number for number, item in FRAMES.items() if "case" in item}
ASSETS = {
    f"/photos/{number:02}.webp": (f"photos/{number:02}.webp", "image/webp")
    for number in FRAMES
}


def image(number, item):
    return (
        f'<a class="gallery-image" href="/photos/{number:02}.webp" target="_blank" rel="noopener">'
        f'<img src="/photos/{number:02}.webp" width="{item["width"]}" height="{item["height"]}" '
        f'alt="{escape(item["alt"])}" loading="lazy" decoding="async">'
        f'<span class="sr-only">Увеличить кадр №{number}</span></a>'
    )


def credits(item):
    source = f'<a target="_blank" rel="noopener" href="{escape(item["source"])}">Оригинал</a>'
    license_name = escape(item["license"])
    license_url = item.get("license_url")
    if license_url:
        license_name = f'<a target="_blank" rel="noopener" href="{escape(license_url)}">{license_name}</a>'
    return f'{escape(item["credit"])} · {license_name} · {source}'


def render(query, preview, state, round_number, day_revision, status, standings, started):
    suffix = f"?preview={preview}" if preview else ""
    gallery_url = f"/messenger/gallery{suffix}"
    evidence_url = f"/messenger/evidence{suffix}"
    if query.get("credits") == ["1"]:
        rows = "".join(
            f'<li><strong>№{number}. {escape(item["title"])}</strong><p>{credits(item)}</p></li>'
            for number, item in FRAMES.items()
        )
        return (
            f'<p><a href="{gallery_url}">Вернуться к галерее</a></p>'
            '<p>Для игры файлы уменьшены и сохранены в WebP без кадрирования.</p>'
            f'<ol class="gallery-credits">{rows}</ol>'
        )

    voting = state.can_vote or state.can_retry
    cards = []
    for number, item in FRAMES.items():
        frame_image = image(number, item)
        picked = " · Выбор команды" if number in state.selected else ""
        if voting:
            selected = " checked" if number in state.selected else ""
            cards.append(f"""
              <article class="gallery-card">
                {frame_image}
                <label><input type="checkbox" name="choice" value="{number}"{selected}> Кадр №{number}</label>
              </article>
            """)
        else:
            cards.append(f'<article class="gallery-card">{frame_image}<p>Кадр №{number}{picked}</p></article>')
    grid = f'<div class="gallery-grid">{"".join(cards)}</div>'
    credits_url = f"{gallery_url}{'&amp;' if preview else '?'}credits=1"
    navigation = f'<p><a href="{evidence_url}">К уликам</a> · <a href="{credits_url}">Источники и права</a></p>'
    if state.disputed:
        if state.voted or not state.eligible:
            return (f'{navigation}<p data-waiting-for-votes>Спорные кадры. Ждём итогов дополнительного тура. '
                    f'Голосов получено {state.submitted} из {state.total}.</p>')
        options = "".join(f'<article class="gallery-card">{image(n, FRAMES[n])}'
                          f'<label><input type="checkbox" name="choice" value="{n}"> Кадр №{n}</label></article>'
                          for n in state.disputed)
        return f"""
            <h3>Спорные кадры · тур {state.runoff + 1}</h3>
            <p>На границе пятёрки поровну голосов. Обсудите эти кадры. Осталось выбрать {state.slots}.</p>
            <form action="/messenger/photo{suffix}" method="post" data-ballot data-slots="{state.slots}">
              <input type="hidden" name="round" value="{round_number}">
              <input type="hidden" name="day_revision" value="{day_revision}">
              <input type="hidden" name="attempt" value="tie-{state.runoff}">
              <div class="gallery-grid">{options}</div>
              <div class="vote-bar"><button type="submit">Отправить выбор команды</button> <span data-pick-count></span></div>
            </form>"""
    if state.passed:
        channel = (f'<p><a class="action" href="/messenger/channel{suffix}">Открыть закрытый канал</a></p>'
                   if started else "")
        return f"{navigation}{status}{channel}{standings}{grid}"
    if state.closed:
        if state.can_retry:
            status = "<p>Вторая попытка открыта. Проверь и при необходимости измени выбор пяти кадров.</p>"
        elif state.eligible:
            retry_messages = {
                "owned": "Запроси вторую попытку в инвентаре.",
                "pending": "Запрос на вторую попытку ожидает ведущего.",
                "used": "Вторая попытка команды использована.",
            }
            text = retry_messages.get(state.retry, "Попросите ведущего заново открыть выбор кадров для всех команд.")
            status = f'<p role="status">Закрытый канал пока недоступен. {text}</p>'
            status += f'<p><a href="{gallery_url}">Обновить итоги</a></p>'
    if not voting:
        return f"{navigation}{status}{standings}{grid}"
    return f"""
        <p>Отметь пять изображений, которые, по версии команды, создал ИИ.</p>
        {navigation}{status}{standings}
        <form action="/messenger/photo{suffix}" method="post" data-ballot>
          <input type="hidden" name="round" value="{round_number}">
          <input type="hidden" name="day_revision" value="{day_revision}">
          <input type="hidden" name="attempt" value="{'2' if state.can_retry else '1'}">
          <fieldset><legend class="sr-only">Кадры для проверки</legend>{grid}</fieldset>
          <div class="vote-bar"><button type="submit">Отправить выбор команды</button> <span data-pick-count></span></div>
        </form>
    """
