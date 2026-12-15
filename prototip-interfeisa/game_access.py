"""Отдельный прогон второго дня по ссылке ведущего."""

from http.cookies import CookieError, SimpleCookie
import os
import secrets


SHOP_PREVIEW = 1
AGENT_PREVIEW = 2
COOKIE = "gameai_agent_rehearsal"


def mode(query):
    return {"1": SHOP_PREVIEW, "2": AGENT_PREVIEW}.get(query.get("preview", [""])[0], 0)


def valid_code(value):
    configured = os.environ.get("GAMEAI_AGENT_REHEARSAL", "")
    return bool(configured) and secrets.compare_digest(configured.encode(), value.encode())


def allowed(handler, preview):
    if preview != AGENT_PREVIEW:
        return True
    cookies = SimpleCookie()
    try:
        cookies.load(handler.headers.get("Cookie", ""))
    except CookieError:
        return False
    cookie = cookies.get(COOKIE)
    return bool(cookie and valid_code(cookie.value))


def invite(handler, query):
    code = query.get("code", [""])[0]
    if not valid_code(code):
        handler.send_error(404)
        return
    cookie = f"{COOKIE}={code}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400"
    if handler.headers.get("X-Forwarded-Proto") == "https":
        cookie += "; Secure"
    handler.send_response(303)
    handler.send_header("Location", "/?proverka=agent")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Set-Cookie", cookie)
    handler.send_header("Content-Length", "0")
    handler.end_headers()
