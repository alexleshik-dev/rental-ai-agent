"""HTTP-слой на стандартной библиотеке: маршруты, разбор запросов, отдача статики.

Осознанно без сторонних фреймворков: требование задания.
"""

from __future__ import annotations

import json
import logging
import re
from http import HTTPStatus
from typing import Any, Callable
from uuid import UUID

log = logging.getLogger(__name__)

Handler = Callable[..., Any]


class ApiError(Exception):
    def __init__(self, status: int, message: str, code: str = "error") -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.code = code


def parse_uuid(value: str, name: str = "идентификатор") -> UUID:
    """Разбирает идентификатор из адреса.

    Без этого неверный адрес вида /api/leads/abc приводил бы к ошибке 500:
    исключение разбора долетало до общего перехватчика.
    """
    try:
        return UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            f"{name} «{value}» имеет неверный формат",
            "bad_param",
        ) from exc


class Request:

    def __init__(self, method: str, path: str, query: dict[str, list[str]],
                 body: bytes, headers: dict[str, str]) -> None:
        self.method = method.upper()
        self.path = path
        self.query = query
        self.body = body
        self.headers = headers

    def json(self) -> dict[str, Any]:
        if not self.body:
            return {}
        try:
            data = json.loads(self.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(HTTPStatus.BAD_REQUEST, "тело запроса не является JSON",
                           "bad_json") from exc
        if not isinstance(data, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "ожидался JSON-объект", "bad_json")
        return data

    def param(self, name: str, default: str | None = None) -> str | None:
        values = self.query.get(name)
        return values[0] if values else default

    def int_param(self, name: str, default: int, minimum: int = 1,
                  maximum: int = 500) -> int:
        raw = self.param(name)
        if raw is None or raw == "":
            return default
        try:
            value = int(raw)
        except ValueError as exc:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"параметр {name} должен быть числом",
                           "bad_param") from exc
        return max(minimum, min(maximum, value))

    def uuid(self, name: str) -> UUID:
        raw = self.param(name)
        if not raw:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"не передан {name}", "missing_param")
        try:
            return UUID(raw)
        except ValueError as exc:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"{name} не похож на идентификатор",
                           "bad_param") from exc


class Router:
    """Простой маршрутизатор: путь с параметрами вида /items/{id}."""

    def __init__(self) -> None:
        self._routes: list[tuple[str, re.Pattern[str], Handler]] = []

    def add(self, method: str, pattern: str, handler: Handler) -> None:
        regex = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", pattern)
        self._routes.append((method.upper(), re.compile(f"^{regex}$"), handler))

    def route(self, method: str, path: str) -> tuple[Handler, dict[str, str]]:
        allowed: set[str] = set()
        for route_method, regex, handler in self._routes:
            match = regex.match(path)
            if not match:
                continue
            if route_method != method.upper():
                allowed.add(route_method)
                continue
            return handler, match.groupdict()
        if allowed:
            raise ApiError(HTTPStatus.METHOD_NOT_ALLOWED,
                           f"метод {method} не поддерживается: {', '.join(sorted(allowed))}",
                           "method_not_allowed")
        raise ApiError(HTTPStatus.NOT_FOUND, "маршрут не найден", "not_found")

    def get(self, pattern: str, handler: Handler) -> None:
        self.add("GET", pattern, handler)

    def post(self, pattern: str, handler: Handler) -> None:
        self.add("POST", pattern, handler)

    def patch(self, pattern: str, handler: Handler) -> None:
        self.add("PATCH", pattern, handler)

    def put(self, pattern: str, handler: Handler) -> None:
        self.add("PUT", pattern, handler)

    def delete(self, pattern: str, handler: Handler) -> None:
        self.add("DELETE", pattern, handler)


def json_response(payload: Any, status: int = HTTPStatus.OK) -> tuple[int, dict[str, str], bytes]:
    body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": str(len(body)),
        "Cache-Control": "no-store",
    }
    return status, headers, body
