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


def notes(item):
    case = item.get("case")
    if not case:
        return ""
    link = ""
    if case.get("url"):
        link = f' <a target="_blank" rel="noopener" href="{escape(case["url"])}">Разбор случая</a>'
    return f'<p>{escape(case["note"])}{link}</p>'


def render(query, preview):
    suffix = "?preview=1" if preview else ""
    gallery_url = f"/messenger/gallery{suffix}"
    evidence_url = f"/messenger/evidence{suffix}"
    possible = {str(number): number for number in FRAMES}
    selections = {possible[value] for value in query.get("frame", []) if value in possible}
    show_credits = query.get("credits") == ["1"]
    checked = query.get("check") == ["1"]
    complete = checked and len(selections) == len(GENERATED)
    if show_credits:
        rows = "".join(
            f'<li><strong>№{number}. {escape(item["title"])}</strong><p>{credits(item)}</p></li>'
            for number, item in FRAMES.items()
        )
        return (
            f'<p><a href="{gallery_url}">Вернуться к галерее</a></p>'
            '<p>Для игры файлы уменьшены и сохранены в WebP без кадрирования.</p>'
            f'<ol class="gallery-credits">{rows}</ol>'
        )

    feedback = ""
    cards = []
    for number, item in FRAMES.items():
        frame_image = image(number, item)
        if complete:
            verdict = "Сгенерировано ИИ" if number in GENERATED else "Фотография"
            picked = " · Твой выбор" if number in selections else ""
            cards.append(f"""
              <article class="gallery-card">
                {frame_image}
                <h2>№{number}. {escape(item["title"])}</h2>
                <p><strong>{verdict}</strong>{picked}</p>
                {notes(item)}
                <p class="gallery-credit">{credits(item)}</p>
              </article>
            """)
        else:
            selected = " checked" if number in selections else ""
            cards.append(f"""
              <article class="gallery-card">
                {frame_image}
                <label><input type="checkbox" name="frame" value="{number}"{selected}> Кадр №{number}</label>
              </article>
            """)
    grid = f'<div class="gallery-grid">{"".join(cards)}</div>'
    if complete:
        matches = len(selections & GENERATED)
        return f"""
            <p role="status">Найдено кадров ИИ: {matches} из {len(GENERATED)}.</p>
            <p><a href="{gallery_url}">Начать заново</a> · <a href="{evidence_url}">К уликам</a></p>
            {grid}
        """
    if checked:
        feedback = f'<p class="feedback" role="status">Выбери ровно {len(GENERATED)} кадров. Отмечено: {len(selections)}.</p>'
    credits_url = f"{gallery_url}{'&amp;' if preview else '?'}credits=1"
    preview_input = '<input type="hidden" name="preview" value="1">' if preview else ""
    return f"""
        <p>Найди пять изображений, созданных ИИ. Сравни похожие кадры и подумай, где узнать их происхождение.</p>
        <p><a href="{evidence_url}">К уликам</a> · <a href="{credits_url}">Источники и права</a></p>
        {feedback}
        <form action="/messenger/gallery" method="get">
          {preview_input}
          <fieldset><legend class="sr-only">Кадры для проверки</legend>{grid}</fieldset>
          <div class="vote-bar"><button type="submit" name="check" value="1">Проверить кадры</button></div>
        </form>
    """
