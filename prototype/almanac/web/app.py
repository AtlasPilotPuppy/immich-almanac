"""The page over HTTP: who is signed in, what may be asked for, and what a browser may keep. Served by uvicorn, with Starlette for files, compression
and threads. What the answers hold is made in almanac.web."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import secrets
import socket
import threading
from pathlib import Path
from urllib.parse import quote, urlsplit

import psycopg
import uvicorn
from psycopg_pool import PoolTimeout
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from almanac.web import People
from almanac.web.access import DAYS, NoAccess

COOKIE, MARK = "almanac", "almanac_away"
WEB = Path(os.environ.get("ALMANAC_WEB") or Path(__file__).parents[3] / "web" / "out")  # the built pages: cd web && npm ci && npm run build
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".ico": "image/x-icon", ".png": "image/png", ".mjs": "text/javascript; charset=utf-8", ".json": "application/json", ".webmanifest": "application/manifest+json"}
# Nothing is loaded from elsewhere, and nothing can be sent elsewhere. The built pages start with scripts of their own inside.
RULES = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
ALWAYS = {"Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}
# What a browser may keep. ASK: a copy that counts only after we said that nothing has changed. WHILE: a picture need not be fetched twice while
# somebody goes back and forth. A copy counts only for the login it was made for, and signing out empties it all.
NEVER, ASK, WHILE, EVER = "no-store", "private, no-cache", "private, max-age=300", "public, max-age=31536000, immutable"
MOST = 400_000  # bytes somebody may send
SILENT = "The database did not answer. Please try again."
# What Immich trusts by itself too: a proxy on this machine or in a network of containers. Under rootless Podman no narrower rule holds, as
# whoever comes through a published port has the container's own address.
PRIVATE = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "::1/128", "169.254.0.0/16", "fe80::/10", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")]


def place(peer: str, told: list[str], proxy: str | None) -> str:
    """The address somebody comes from. If it is our proxy that asks, then what the proxy added at the very end; what stands before could be made up.
    proxy: an address, a network, or "private". Only the brake on wrong passwords asks for this: nobody is signed in by it."""
    def read(text: str):
        text = text.strip()
        if text.startswith("["):  # [address]:port
            text = text[1:].partition("]")[0]
        elif text.count(":") == 1:
            text = text.partition(":")[0]
        ip = ipaddress.ip_address(text.partition("%")[0])
        return getattr(ip, "ipv4_mapped", None) or ip
    try:
        ip = read(peer)
        ours = PRIVATE if proxy == "private" else [ipaddress.ip_network(proxy, strict=False)] if proxy else []
        if told and any(net.version == ip.version and ip in net for net in ours):
            ip = read(",".join(told).rsplit(",", 1)[-1])
        return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)  # one household has a whole /64
    except ValueError:
        return "unknown"


def reply(code: int, data: bytes | str = b"", kind: str = "text/plain; charset=utf-8", keep: str = NEVER, cookies=(), **more) -> Response:
    r = Response(data, code, {"Content-Type": kind, "Cache-Control": keep, **ALWAYS, **{k.replace("_", "-"): v for k, v in more.items()}})
    for c in cookies:
        r.headers.append("Set-Cookie", c)
    return r


def said(request: Request, data: bytes, kind: str, keep: str) -> Response:
    """An answer the browser may have already."""
    mark = f'W/"{hashlib.blake2b(data, digest_size=12).hexdigest()}"'
    if mark in [x.strip() for x in request.headers.get("if-none-match", "").split(",")]:
        return reply(304, kind=kind, keep=keep, ETag=mark, Vary="Cookie")
    return reply(200, data, kind, keep, ETag=mark, Vary="Cookie")


def onward(to: str, *cookies: str) -> Response:
    """By a page, not a redirect: a strict cookie does not go along on a redirect that began at another site."""
    return reply(200, f'<!doctype html><meta http-equiv="refresh" content="0;url={to}"><title>Almanac</title>', TYPES[".html"], cookies=cookies)


def app(people: People, token: str | None = None, web: Path | None = None, proxy: str | None = None) -> Starlette:
    """token: a secret address that signs the first person in. Only for a page that listens on this machine alone.

    /api/... answers in JSON, everything else are the built pages."""
    access, root = people.access, (web or WEB).resolve()
    files = StaticFiles(directory=root, check_dir=False)

    def safe(request: Request) -> str:
        return "; Secure" if request.headers.get("x-forwarded-proto") == "https" or request.headers.get("origin", "").startswith("https:") else ""

    def session(request: Request, fresh: str) -> str:
        return f"{COOKIE}={fresh}; Path=/; HttpOnly; SameSite=Strict; Max-Age={DAYS * 86400}{safe(request)}"

    def where(request: Request) -> str:
        return place(request.client.host if request.client else "", request.headers.getlist("x-forwarded-for"), proxy)

    def ours(request: Request) -> bool:
        """Did our own page send this? Another site, also one on the same machine, cannot use somebody's login."""
        return urlsplit(request.headers.get("origin", "")).netloc.casefold() == request.headers.get("host", "").casefold() != ""

    def built(request: Request, path: str) -> Response:
        """A file of the built pages. They hold no data of anybody, so scripts and pictures of the page need no login."""
        path = path.rstrip("/")
        for name in () if "\0" in path else (path, f"{path}.html", f"{path}/index.html") if path else ("index.html",):
            file = (root / name).resolve()
            if file.is_relative_to(root) and file.is_file() and file.suffix in TYPES:
                r = files.file_response(file, file.stat(), request.scope)  # says "not changed" where that is so
                r.headers.update({"Content-Type": TYPES[file.suffix], "Cache-Control": EVER if path.startswith("_next/static/") else ASK, **ALWAYS})
                if file.suffix == ".html":
                    r.headers["Content-Security-Policy"] = RULES
                return r
        return reply(404, "Not here. If the pages were never built: cd web, npm ci, npm run build.")

    def answer(path: str, make) -> Response:
        """make() gives the response, and may fail."""
        try:
            return make()
        except NoAccess as e:
            return reply(403, str(e))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            return reply(400, str(e))
        except (psycopg.Error, PoolTimeout) as e:  # which one says our log, without what was asked for
            print(f"database: {type(e).__name__} {getattr(e, 'sqlstate', '') or ''} at {path.rsplit('/', 1)[-1][:40]}", flush=True)
            return reply(503, SILENT)

    def get(request: Request) -> Response:
        path = request.scope["path"].removeprefix("/")
        first, _, rest = path.partition("/")
        if request.method == "HEAD":  # the pages ask this way whether a next page is there. Only for the pages themselves: it opens no session
            return reply(404) if path.strip("/") == "signin/back" or path.strip("/").partition("/")[0] == "api" else built(request, path)
        if token and "/" in path and secrets.compare_digest(first.encode(), token.encode()):
            return answer("secret", lambda: onward("/", session(request, access.open(access.first))))
        if path == "signin/back":
            try:
                fresh = access.back(request.cookies.get(MARK), request.url.query)
            except NoAccess as e:
                return onward("/signin?why=" + quote(str(e)))
            return onward("/", session(request, fresh), f"{MARK}=; Path=/signin; Max-Age=0")
        cookie = request.cookies.get(COOKIE)
        if path == "api/ways":
            # a link from another site comes without the strict cookie, so the sign-in page asks from here whether one is signed in already
            return answer(path, lambda: reply(200, json.dumps({**access.ways(), "signed_in": access.who(cookie) is not None}), TYPES[".json"]))
        if first == "api" or "." not in path:
            try:
                user = access.who(cookie)
            except (psycopg.Error, PoolTimeout):
                return reply(503, SILENT)
        if first != "api":
            return built(request, "signin" if "." not in path and user is None else path)
        if user is None:
            return reply(401, "Please sign in.")
        if rest.startswith("map/"):  # needs nobody's data
            got = people.tiles.get(rest[4:])
            return said(request, got[1], got[0], "private, max-age=86400") if got else reply(404)
        if rest.endswith(".jpg"):
            def picture():
                if not (data := people.picture(user, rest)):
                    return reply(404)
                return said(request, data, "image/webp" if data[8:12] == b"WEBP" else "image/jpeg", NEVER if rest.startswith("held/") else WHILE)
            return answer("picture", picture)
        if rest not in people.shown:
            return reply(404)
        return answer(rest, lambda: said(request, json.dumps(people.get(user, rest, dict(request.query_params))).encode(), TYPES[".json"], ASK))

    def post(request: Request, body: bytes) -> Response:
        first, _, path = request.scope["path"].removeprefix("/").partition("/")
        if first != "api":
            return reply(404)
        cookie = request.cookies.get(COOKIE)
        if path == "signin":
            def enter():
                told = json.loads(body)
                return reply(200, "{}", TYPES[".json"], cookies=[session(request, access.sign_in(str(told["email"]), str(told["password"]), where(request)))])
            r = answer(path, enter)
            return reply(400, "This could not be read.") if r.status_code == 400 else r
        if path == "signin/away":
            def leave():
                url, mark = access.leave(request.headers["origin"] + "/signin/back", where(request))
                return reply(200, json.dumps({"url": url}), TYPES[".json"], cookies=[f"{MARK}={mark}; Path=/signin; HttpOnly; SameSite=Lax; Max-Age=600{safe(request)}"])
            return answer(path, leave)
        try:
            user = access.who(cookie)
            if user is None:
                return reply(401, "Please sign in.")
            if path == "signout":
                access.sign_out(cookie)
                return reply(200, "{}", TYPES[".json"], cookies=[f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"], Clear_Site_Data='"cache"')
        except (psycopg.Error, PoolTimeout):
            return reply(503, SILENT)
        if path not in people.said:
            return reply(404)
        return answer(path, lambda: reply(200, json.dumps(people.post(user, path, json.loads(body))), TYPES[".json"]))

    async def take(request: Request) -> Response:
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or not 0 < int(size) < MOST or not ours(request):
            return reply(403 if size.isdecimal() else 400, "This did not come from the page itself.", Connection="close")
        return await run_in_threadpool(post, request, await request.body())

    return Starlette(routes=[Route("/{path:path}", get, methods=["GET", "HEAD"]), Route("/{path:path}", take, methods=["POST"])],
                     middleware=[Middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)])


def server(people: People, host: str = "127.0.0.1", port: int = 8766, token: str | None = None, web: Path | None = None, proxy: str | None = None) -> tuple[uvicorn.Server, socket.socket]:
    """The server and what it listens on: server.run(sockets=[socket])."""
    # Whom to believe about where somebody comes from is decided in place(). Longer open than the proxy in front keeps its side open, so that
    # no request meets a closing door.
    config = uvicorn.Config(app(people, token, web, proxy), host, port, log_level="warning", access_log=False, proxy_headers=False, server_header=False, timeout_keep_alive=120, timeout_graceful_shutdown=5)
    listens = config.bind_socket()
    listens.listen(config.backlog)  # who comes while it still starts waits, and is not turned away
    return uvicorn.Server(config), listens


def serve(people: People, host: str = "127.0.0.1", port: int = 8766, ready=print, proxy: str | None = None) -> None:
    here = host in ("127.0.0.1", "::1", "localhost")
    token = (os.environ.get("ALMANAC_PAGE_SECRET") or secrets.token_urlsafe(16)) if here else None
    page, listens = server(people, host, port, token, proxy=proxy)
    ready(f"http://{host}:{port}/{token + '/' if token else ''}", flush=True)
    threading.Thread(target=people.warm, daemon=True).start()
    threading.Thread(target=people.rest, daemon=True).start()
    page.run(sockets=[listens])
