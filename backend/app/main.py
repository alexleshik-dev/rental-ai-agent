"""Точка входа HTTP-сервера на стандартной библиотеке.

Отдаёт:
- /api/*      — API кабинета;
- /webhooks/* — приём сообщений от каналов;
- /*          — собранную статику кабинета (frontend/dist).

Запуск: python -m app.main
"""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import posixpath
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .api.http_utils import ApiError, Request, json_response
from .api.routes import Api
from .config import Settings
from .db import close_pool, init_pool

log = logging.getLogger("app")

STATIC_DIR = Path(os.environ.get("STATIC_DIR", "/app/static"))
MAX_BODY_BYTES = 1024 * 1024  # 1 МБ: сообщения и настройки больше не бывают


class Handler(BaseHTTPRequestHandler):
    server_version = "RentalAgent/1.0"
    protocol_version = "HTTP/1.1"

    api: Api  # проставляется при создании сервера

    # ------------------------------------------------------------------ разбор
    def _request(self) -> Request:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_BYTES:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "тело запроса слишком большое",
                           "too_large")
        body = self.rfile.read(length) if length else b""
        return Request(
            method=self.command,
            path=unquote(parsed.path),
            query=parse_qs(parsed.query),
            body=body,
            headers={k.lower(): v for k, v in self.headers.items()},
        )

    def _respond(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # Браузер закрыл соединение, не дождавшись ответа: клиент ушёл
            # на другую страницу или отменил запрос. Для нас это не ошибка,
            # но без перехвата в лог падает простыня трассировки.
            log.debug("клиент разорвал соединение до конца ответа: %s", self.path)

    # ------------------------------------------------------------------ методы
    def do_GET(self) -> None:  # noqa: N802
        self._handle()

    def do_POST(self) -> None:  # noqa: N802
        self._handle()

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle()

    def do_PUT(self) -> None:  # noqa: N802
        self._handle()

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle()

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._respond(HTTPStatus.NO_CONTENT, {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, PATCH, PUT, DELETE, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        }, b"")

    def _handle(self) -> None:
        try:
            req = self._request()
        except ApiError as exc:
            status, headers, body = json_response(
                {"error": exc.code, "message": exc.message}, exc.status
            )
            self._respond(status, headers, body)
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("не удалось прочитать запрос")
            status, headers, body = json_response(
                {"error": "bad_request", "message": str(exc)}, HTTPStatus.BAD_REQUEST
            )
            self._respond(status, headers, body)
            return

        if req.path.startswith("/api/") or req.path.startswith("/webhooks/"):
            self._handle_api(req)
        else:
            self._serve_static(req)

    def _handle_api(self, req: Request) -> None:
        try:
            handler, path_params = self.api.router.route(req.method, req.path)
            status, headers, body = handler(req, **path_params)
        except ApiError as exc:
            log.info("%s %s -> %s %s", req.method, req.path, exc.status, exc.message)
            status, headers, body = json_response(
                {"error": exc.code, "message": exc.message}, exc.status
            )
        except Exception as exc:  # noqa: BLE001
            log.error("ошибка обработки %s %s: %s\n%s",
                      req.method, req.path, exc, traceback.format_exc())
            status, headers, body = json_response(
                {"error": "internal", "message": f"внутренняя ошибка: {exc}"},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        headers = {**headers, "Access-Control-Allow-Origin": "*"}
        self._respond(status, headers, body)

    # ------------------------------------------------------------------ статика
    def _serve_static(self, req: Request) -> None:
        rel = posixpath.normpath(req.path).lstrip("/")
        if rel in {"", "."}:
            rel = "index.html"
        target = (STATIC_DIR / rel).resolve()

        # защита от выхода за пределы каталога статики
        if not str(target).startswith(str(STATIC_DIR.resolve())):
            self._respond(HTTPStatus.FORBIDDEN, {"Content-Type": "text/plain; charset=utf-8"},
                          b"forbidden")
            return

        if not target.is_file():
            # одностраничное приложение: неизвестный путь отдаём как index.html
            index = STATIC_DIR / "index.html"
            if index.is_file() and "." not in Path(rel).name:
                target = index
            else:
                self._respond(
                    HTTPStatus.NOT_FOUND,
                    {"Content-Type": "text/plain; charset=utf-8"},
                    "Файл не найден. Соберите кабинет: npm run build".encode("utf-8"),
                )
                return

        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in {"application/javascript", "application/json"}:
            ctype += "; charset=utf-8"
        data = target.read_bytes()
        cache = "no-cache" if target.name == "index.html" else "public, max-age=3600"
        self._respond(HTTPStatus.OK, {
            "Content-Type": ctype,
            "Content-Length": str(len(data)),
            "Cache-Control": cache,
        }, data)

    # ------------------------------------------------------------------ логи
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        log.debug("%s - %s", self.address_string(), format % args)


def build_server(settings: Settings) -> ThreadingHTTPServer:
    api = Api(settings)

    class BoundHandler(Handler):
        pass

    BoundHandler.api = api
    server = ThreadingHTTPServer((settings.app_host, settings.app_port), BoundHandler)
    server.daemon_threads = True
    return server


def main() -> int:
    settings = Settings.from_env()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if not settings.database_url:
        log.error("не задан DATABASE_URL")
        return 1

    init_pool(settings.database_url)
    server = build_server(settings)
    log.info("сервер слушает %s:%s", settings.app_host, settings.app_port)
    log.info("модель: %s (%s)", settings.llm.model or "не задана", settings.llm.base_url or "-")
    log.info("статика: %s (есть: %s)", STATIC_DIR, (STATIC_DIR / "index.html").is_file())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("остановка по запросу")
    finally:
        server.server_close()
        close_pool()
    return 0


if __name__ == "__main__":
    sys.exit(main())
