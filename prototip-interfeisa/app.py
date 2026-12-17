"""Локальный прототип рабочего стола игры. Нужен только Python 3."""

import argparse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import webbrowser

import action_journal
import agent_chat
import finale
import game_access
import messenger
import photo_gallery
import trader


ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/release.js": ("release.js", "text/javascript"),
    "/removal.js": ("removal.js", "text/javascript"),
    "/release.css": ("release.css", "text/css"),
    "/removal.css": ("removal.css", "text/css"),
    "/desktop.css": ("desktop.css", "text/css"),
    "/desktop.js": ("desktop.js", "text/javascript"),
    "/messenger.css": ("messenger.css", "text/css"),
    "/messenger.js": ("messenger.js", "text/javascript"),
    "/ballot.js": ("ballot.js", "text/javascript"),
    "/agent.js": ("agent.js", "text/javascript"),
    "/journal.js": ("journal.js", "text/javascript"),
    "/finale.js": ("finale.js", "text/javascript"),
    "/ii-agent.webp": ("ii-agent.webp", "image/webp"),
    "/server-laboratorii.webp": ("server-laboratorii.webp", "image/webp"),
    "/robot-torgovets.webp": ("robot-torgovets.webp", "image/webp"),
    "/vedushchiy": ("vedushchiy.html", "text/html"),
    "/vedushchiy.js": ("vedushchiy.js", "text/javascript"),
    "/vedushchiy.css": ("vedushchiy.css", "text/css"),
    **photo_gallery.ASSETS,
}


@dataclass(frozen=True)
class Window:
    key: str
    title: str
    icon: str
    body: str
    initially_open: bool = False


def tabs(group, items, *, vertical=False):
    """Собрать переключатель и области, которые ему соответствуют."""
    buttons = []
    panels = []
    for index, (label, body) in enumerate(items):
        tab_id = f"{group}-{index}"
        selected = index == 0
        buttons.append(
            f'<button type="button" id="tab-{tab_id}" role="tab" '
            f'aria-controls="panel-{tab_id}" aria-selected="{str(selected).lower()}" '
            f'tabindex="{0 if selected else -1}">{label}</button>'
        )
        panels.append(
            f'<div id="panel-{tab_id}" class="tab-panel" role="tabpanel" '
            f'aria-labelledby="tab-{tab_id}" tabindex="0"'
            f'{"" if selected else " hidden"}>{body}</div>'
        )
    orientation = "vertical" if vertical else "horizontal"
    return (
        f'<div class="tabs tabs--{orientation}">'
        f'<div class="tab-list" role="tablist" aria-label="Подразделы" '
        f'aria-orientation="{orientation}">{"".join(buttons)}</div>'
        f'<div class="tab-panels">{"".join(panels)}</div></div>'
    )


def channel(title, detail):
    return f"""
        <div class="channel-head">
          <strong><span aria-hidden="true">#</span> {title}</strong>
        </div>
        <div class="empty-state">
          <span class="empty-icon" aria-hidden="true">···</span>
          <h3>Сообщений пока нет</h3>
          <p>{detail}</p>
        </div>
    """


WINDOWS = (
    Window(
        "channels", "Каналы", "#",
        tabs("channels", (
            ("Общий", channel("Общий", "Здесь появится переписка участников.")),
            ("Объявления", """
                <div class="channel-head"><strong>Общие оповещения</strong></div>
                <p class="quiet-note" id="announcements-empty">Оповещений пока нет.</p>
                <ol class="timeline announcements" id="announcements" aria-live="polite"></ol>
            """),
            ("Архив", channel("Архив", "Здесь появятся сохранённые сообщения.")),
        ), vertical=True),
        initially_open=True,
    ),
    Window(
        "messenger", "Мессенджер", "▣",
        '<iframe class="messenger-frame" src="/messenger" title="Чаты мессенджера" loading="lazy"></iframe>',
    ),
    Window(
        "agent", "ИИ-агент", "◉",
        """
        <p id="agent-departed" hidden>Агент недоступен</p>
        <div class="agent-room">
          <img class="agent-portrait" src="/ii-agent.webp" alt="Сбежавший ИИ в цифровой среде" loading="lazy">
          <div class="agent-conversation" role="region" aria-label="Разговор с ИИ-агентом" tabindex="0">
            <ol class="agent-messages" id="agent-messages" aria-label="Переписка с ИИ-агентом" aria-live="polite"></ol>
            <p class="agent-status" id="agent-status" role="status" hidden></p>
            <button type="button" class="agent-shortcut" id="agent-open-journal" hidden>Открыть журнал</button>
            <form class="agent-form" id="agent-form">
              <label for="agent-question">Вопрос агенту</label>
              <textarea id="agent-question" rows="2" maxlength="800" placeholder="Например, какую задачу тебе дали перед побегом?" required></textarea>
              <button type="submit">Отправить</button>
            </form>
            <details class="agent-version" id="agent-version" hidden>
              <summary>Представить версию побега</summary>
              <form class="agent-form" id="version-form">
                <label for="escape-version">Что произошло? Расскажите своими словами</label>
                <textarea id="escape-version" rows="4" maxlength="1600"
                  placeholder="Вспомните, почему преподаватель ошибся или как агент получил возможность выйти." required></textarea>
                <p>Достаточно одного-двух предложений.</p>
                <button type="submit">Отправить объяснение</button>
              </form>
            </details>
            <button type="button" class="agent-shortcut" id="agent-open-case" hidden>Открыть лист дела</button>

          </div>
        </div>
        """,
    ),
    Window(
        "evidence", "Улики", "◇",
        tabs("evidence", (
            ("Все улики", '<p class="quiet-note">Пока нет сохранённых улик.</p>'),
            ("Фотографии", '<p class="quiet-note">Здесь появятся фотографии для проверки.</p>'),
        )),
        initially_open=True,
    ),
    Window(
        "journal", "Журнал", "≡",
        """
        <ol class="timeline" aria-label="Записи журнала">
          <li><span class="timeline-time">00:00</span><span>Рабочий стол открыт</span></li>
          <li data-discovery-entry hidden>
            <span class="timeline-time">Находка</span><span>Файл help me.md найден. Получена планка ОЗУ.</span>
          </li>
        </ol>
        <section class="action-journal" aria-label="Архив Контура" hidden>
          <h3>Архив Контура</h3>
          <p class="journal-access-status" role="status">Копия закрыта. Доступ можно обсудить с агентом.</p>
          <button class="journal-contact" type="button">Открыть связь с агентом</button>
          <button class="journal-retry" type="button" hidden>Повторить загрузку</button>
          <div class="journal-views" role="group" aria-label="Вид журнала" hidden>
            <button type="button" data-journal-view="full" aria-pressed="false">Полный журнал</button>
            <button type="button" data-journal-view="episode" aria-pressed="false" hidden>Выборка</button>
            <a class="journal-download" download hidden>Скачать Markdown</a>
          </div>
          <div class="journal-content"></div>
        </section>
        """,
        initially_open=True,
    ),
    Window(
        "notes", "Лист дела", "▤",
        """
        <div class="simple-body">
          <section id="escape-report" hidden>
            <h3>Как произошёл побег</h3>
            <div id="escape-facts"></div>
            <h4>Почему агент ушёл</h4>
            <p id="escape-motive"></p>
          </section>
          <button type="button" class="case-decision" id="agent-next-day" hidden>Перейти к третьему дню</button>
          <p id="case-progress" role="status" hidden></p>
          <button type="button" class="case-decision" id="open-finale" hidden>Принять решение</button>
          <label for="case-notes">Заметки</label>
          <textarea id="case-notes" rows="5"
            placeholder="Что стоит проверить?"></textarea>
        </div>
        """,
    ),
    Window(
        "shop", "Магазин", "◈",
        '<p class="quiet-note" id="time-bonus" hidden></p>' + trader.shop_html(),
    ),
    Window(
        "lab", "Лаборатория", "⚙",
        '<p id="lab-feedback" role="status" hidden></p><div id="lab-content"></div>',
    ),
    Window(
        "inventory", "Инвентарь", "▣",
        """
        <div class="simple-body">
          <p id="inventory-empty">Купленные предметы появятся здесь.</p>
          <div class="inventory-items" id="inventory-items"></div>
          <p id="inventory-status" role="status" hidden></p>
          <section class="inventory-content" id="inventory-content" aria-labelledby="item-title" hidden>
            <h3 id="item-title" tabindex="-1"></h3>
            <div id="item-body"></div>
          </section>
        </div>
        """,
    ),
    Window(
        "help", "Помощь", "?",
        """
        <div class="simple-body">
          <ul class="instructions">
            <li>Кнопки внизу открывают разделы рабочего стола.</li>
            <li>Нажми «−», чтобы свернуть окно. Верни его той же кнопкой внизу.</li>
            <li class="wide-help">Окно можно передвинуть за верхнюю полоску или развернуть кнопкой «□».</li>
            <li>Кнопка «Показать стол» сворачивает все открытые окна.</li>
          </ul>
        </div>
        """,
    ),
)


def render_window(window):
    hidden = "" if window.initially_open else " hidden"
    return f"""
        <section class="window window--{window.key}" data-window="{window.key}"
                 id="window-{window.key}" aria-labelledby="title-{window.key}"
                 tabindex="-1"{hidden}>
          <header class="window-bar">
            <span class="window-icon" aria-hidden="true">{window.icon}</span>
            <h2 id="title-{window.key}">{window.title}</h2>
            <div class="window-controls">
              <button type="button" data-action="minimize" title="Свернуть"
                      aria-label="Свернуть окно «{window.title}»">−</button>
              <button type="button" data-action="maximize" title="Развернуть"
                      aria-label="Развернуть окно «{window.title}»"
                      aria-pressed="false">□</button>
              <button type="button" data-action="close" title="Закрыть"
                      aria-label="Закрыть окно «{window.title}»">×</button>
            </div>
          </header>
          <div class="window-content">{window.body}</div>
        </section>
    """


def render_dock_button(window):
    hidden = " hidden" if window.key in ("agent", "lab") else ""
    return f"""
        <button type="button" class="dock-button dock-button--{window.key}"
                data-launch="{window.key}" aria-controls="window-{window.key}"
                aria-pressed="false"{hidden}>
          <span class="dock-icon" aria-hidden="true">{window.icon}</span>
          <span>{window.title}</span>
        </button>
    """


def render_brand(*, intro=False):
    static_mark = '<span class="brand-mark" aria-hidden="true"><i></i></span>' if intro else ""
    hidden = " hidden" if intro else ""
    return f"""
          <div class="brand">
            {static_mark}
            <details class="team-menu"{hidden}>
              <summary class="brand-mark" aria-label="Меню команды" title="Меню команды">
                <i aria-hidden="true"></i>
              </summary>
              <div class="team-menu-panel">
                <button type="button" class="leave-team">Выйти из команды</button>
                <p class="leave-error" role="status" hidden></p>
              </div>
            </details>
            <span>Побег <b>ИИ</b></span>
          </div>
    """


def render_intro():
    return f"""
      <main class="intro" id="intro">
        <header class="topbar intro-topbar">
          {render_brand(intro=True)}
        </header>
        <div class="intro-stage">
          <section class="intro-card" id="welcome" aria-labelledby="welcome-title">
            <h1 id="welcome-title">Добро пожаловать<br>в «Побег ИИ»</h1>
            <p class="intro-lead">Вы — команда расследователей.</p>
            <p>Ищите следы ИИ в сообщениях, сверяйте изображения и записывайте,
              на какие улики опирается ваша версия.</p>
            <p>В мессенджере можно переписываться с другими командами.
              Об удачных находках узнают все из общих оповещений.</p>
            <p>На первый день у вас <strong>50 минут</strong> с момента принятия дела.</p>
            <form id="welcome-form">
              <label for="team-name">Название команды</label>
              <div class="welcome-fields">
                <input id="team-name" name="nickname" maxlength="24" autocomplete="off"
                       placeholder="Например, Сыщики" required>
                <button type="submit" class="intro-action" id="accept-welcome" disabled>Старт</button>
              </div>
              <p class="intro-hint" id="team-error" role="status" hidden></p>
            </form>
            <noscript><p>Включи JavaScript в браузере, чтобы начать игру.</p></noscript>
          </section>
          <section class="intro-card letter-card" id="case-letter" aria-labelledby="letter-title" hidden>
            <header class="letter-head">
              <p class="letter-label"><span aria-hidden="true">✉</span> Входящее письмо</p>
              <h1 id="letter-title" tabindex="-1">Агент сбежал с сервера</h1>
              <dl class="letter-sender">
                <dt>От</dt>
                <dd>Лаборатория искусственного интеллекта</dd>
              </dl>
            </header>
            <p>Добрый день!</p>
            <p>Мы разрабатываем мультиагентные системы, в которых несколько ИИ-агентов
              работают вместе. Сегодня во время занятия один из агентов сбежал
              с закрытого испытательного сервера и вышел в интернет.</p>
            <p>Просим вас взяться за расследование. У нас пока одна зацепка:
              следы агента могут быть в каналах мессенджера.</p>
            <p>Сначала выясните, где агент оставил след. Если найдёте его канал, попробуйте выйти с ним на связь.</p>
            <p class="letter-signature">Команда лаборатории искусственного интеллекта</p>
            <button type="button" class="intro-action" id="accept-case">Принять дело</button>
            <p class="intro-hint" id="start-error" role="status" hidden></p>
          </section>
        </div>
      </main>
    """


def render_desktop():
    windows = "".join(render_window(window) for window in WINDOWS)
    dock = "".join(render_dock_button(window) for window in WINDOWS)
    return f"""<!doctype html>
    <html lang="ru">
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <meta name="theme-color" content="#101a22">
      <title>Побег ИИ</title>
      <link rel="icon" href="data:,">
      <link rel="stylesheet" href="/desktop.css">
      <link rel="stylesheet" href="/release.css">
      <link rel="stylesheet" href="/removal.css">
      <script src="/agent.js" defer></script>
      <script src="/release.js" defer></script>
      <script src="/removal.js" defer></script>
      <script src="/finale.js" defer></script>
      <script src="/desktop.js" defer></script>
      <script src="/journal.js" defer></script>
    </head>
    <body>
      {render_intro()}
      <div class="desktop" hidden>
        <header class="topbar">
          {render_brand()}
          <div class="topbar-meta">
            <span class="day" id="day-phase">День 1 <span>из 3</span></span>
            <span class="clock"><span class="clock-label">До конца дня</span>
              <b id="day-countdown" role="timer" aria-label="До конца дня">50:00</b></span>
            <span class="ram-wallet" id="ram-wallet" title="Планки оперативной памяти">
              <i class="ram-icon" aria-hidden="true"></i>
              <span class="ram-label">ОЗУ</span> <b id="ram-count" aria-live="polite">0</b>
            </span>
          </div>
        </header>
        <main class="workspace" id="desktop">
          <div class="desktop-art" aria-hidden="true">
            <div class="orbit"><i></i><i></i><i></i></div>
          </div>
          <div class="workspace-title">
            <p id="desktop-team"></p>
            <h1 id="desktop-title" tabindex="-1">Рабочий стол</h1>
          </div>
          <button type="button" class="discovery" data-discovery aria-haspopup="dialog" hidden>
            <span class="discovery-file-icon" aria-hidden="true">MD</span><span>help me.md</span>
          </button>
          {windows}
          <div class="toast" role="status" hidden></div>
        </main>
        <nav class="dock" aria-label="Разделы рабочего стола">
          <button type="button" class="show-desktop" aria-pressed="false"
                  title="Показать стол">
            <span class="desktop-icon" aria-hidden="true"></span>
            <span class="show-desktop-label">Показать стол</span>
          </button>
          <div class="dock-apps">{dock}</div>
        </nav>
        <dialog class="discovery-document" id="discovery-document" aria-labelledby="discovery-title">
          <header><h2 id="discovery-title">help me.md</h2>
            <form method="dialog"><button type="submit" autofocus>Закрыть</button></form>
          </header>
          <p data-discovery-award hidden>Вы получили одну планку ОЗУ за находку.</p>
          <pre tabindex="0"><code></code></pre>
        </dialog>
        <dialog class="finale-dialog" id="epilogue" aria-labelledby="mail-title">
          <small>ЭПИЛОГ  /  ВХОДЯЩЕЕ ПИСЬМО</small>
          <h2 id="mail-title"></h2>
          <p id="mail-body"></p>
          <button type="button" id="mail-next"></button>
        </dialog>
        <dialog class="finale-dialog" id="finale-dialog" aria-labelledby="finale-title">
          <header><h2 id="finale-title">Решение по делу</h2>
            <form method="dialog"><button type="submit" aria-label="Закрыть решение по делу">Закрыть</button></form>
          </header>
          <div id="finale-content"></div>
          <p id="finale-feedback" role="status" hidden></p>
        </dialog>
      </div>
    </body>
    </html>
    """


class DesktopHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.serve_resource()

    def do_HEAD(self):
        self.serve_resource(send_body=False)

    def do_POST(self):
        request = urlsplit(self.path)
        if game_access.mode(parse_qs(request.query)):
            self.send_error(403)
            return
        if request.path == f"{trader.BASE}/leave":
            self.leave_team(0)
        elif request.path == agent_chat.API:
            agent_chat.serve(self, post=True)
        elif request.path == finale.API:
            finale.serve(self, post=True)
        elif request.path.startswith(f"{trader.BASE}/"):
            trader.serve(self, post=True)
        else:
            messenger.submit(self)

    def leave_team(self, preview):
        if not game_access.allowed(self, preview):
            self.send_error(403)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_error(400)
            return
        trader.leave_team(self, preview)
        name, legacy = trader.team_cookie_names(preview)
        flags = "HttpOnly; SameSite=Strict; Max-Age=0"
        if self.headers.get("X-Forwarded-Proto") == "https":
            flags += "; Secure"
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        for key, path in ((name, "/"), (legacy, trader.BASE)):
            self.send_header("Set-Cookie", f"{key}=; Path={path}; {flags}")
        self.end_headers()

    def serve_resource(self, send_body=True):
        url = urlsplit(self.path)
        path = url.path
        query = parse_qs(url.query)
        if game_access.mode(query):
            self.send_error(403)
            return
        if path == agent_chat.API and send_body:
            agent_chat.serve(self)
            return
        if path == finale.API and send_body:
            finale.serve(self)
            return
        if path == action_journal.API:
            action_journal.serve(self, query, send_body)
            return
        if send_body and path.startswith(f"{trader.BASE}/"):
            trader.serve(self)
            return
        if path == messenger.BASE or path.startswith(f"{messenger.BASE}/"):
            messenger.serve(self, send_body)
            return
        if path == "/":
            if query.get("proverka", [""])[0] in ("agent", "magazin"):
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            content, media_type = render_desktop().encode("utf-8"), "text/html"
        elif path in ASSETS:
            asset, media_type = ASSETS[path]
            content = (ROOT / asset).read_bytes()
        else:
            self.send_error(404)
            return

        self.send_resource(content, media_type, send_body)

    def send_resource(self, content, media_type, send_body, *, cookie=None):
        self.send_response(200)
        if media_type.startswith("text/") or media_type == "application/json":
            media_type += "; charset=utf-8"
        self.send_header("Content-Type", media_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if send_body:
            self.wfile.write(content)


class DesktopServer(ThreadingHTTPServer):
    request_queue_size = 64

    def service_actions(self):
        trader.advance_after_night()


def load_local_settings(path):
    allowed = {
        "GAMEAI_HOST_CODE", "GAMEAI_AGENT_REHEARSAL", "GAMEAI_AGENT_BASE_URL",
        "GAMEAI_AGENT_MODEL", "GAMEAI_AGENT_API_KEY",
    }
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or key not in allowed:
            raise ValueError(f"{path.name}, строка {number}. Ожидается настройка из .env.example.")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if value:
            os.environ.setdefault(key, value)


def main():
    parser = argparse.ArgumentParser(description="Запустить рабочий стол «Побега ИИ».")
    parser.add_argument("--port", type=int, default=8765, help="Порт локального сервера.")
    parser.add_argument("--open", action="store_true", help="Открыть игру в браузере.")
    parser.add_argument("--env-file", type=Path, help="Прочитать настройки из указанного файла.")
    options = parser.parse_args()

    local_settings = ROOT.parent / ".env.local"
    settings = options.env_file or (local_settings if options.open and local_settings.is_file() else None)
    if settings:
        try:
            load_local_settings(settings)
        except (OSError, UnicodeError):
            parser.error(f"Не удалось прочитать {settings.name} как текст UTF-8.")
        except ValueError as error:
            parser.error(str(error))

    trader.initialize()
    agent_chat.initialize()
    finale.initialize()
    trader.advance_after_night()
    with DesktopServer(("127.0.0.1", options.port), DesktopHandler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Прототип запущен: {url}", flush=True)
        if options.open:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
