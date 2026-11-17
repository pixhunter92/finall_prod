# -*- coding: utf-8 -*-
"""Ограничение попыток входа.

Пароль у внутреннего инструмента может быть простым, поэтому перебор
надо тормозить. Счётчик живёт в памяти процесса: при перезапуске
обнуляется, для одного небольшого сервиса этого достаточно.

За прокси (Cloudflare) реальный адрес приходит в CF-Connecting-IP.
"""
import threading
import time
from collections import defaultdict, deque

from flask import current_app, has_request_context, request

_lock = threading.Lock()
_failures = defaultdict(deque)


def client_key():
    if not has_request_context():
        return 'unknown'
    forwarded = request.headers.get('CF-Connecting-IP')
    return forwarded or request.remote_addr or 'unknown'


def _limit():
    return int(current_app.config.get('LOGIN_MAX_FAILURES', 10))


def _window():
    return int(current_app.config.get('LOGIN_WINDOW_SECONDS', 900))


def _prune(bucket, now):
    edge = now - _window()
    while bucket and bucket[0] < edge:
        bucket.popleft()


def is_blocked(key=None):
    key = key or client_key()
    now = time.monotonic()
    with _lock:
        bucket = _failures[key]
        _prune(bucket, now)
        return len(bucket) >= _limit()


def register_failure(key=None):
    key = key or client_key()
    now = time.monotonic()
    with _lock:
        bucket = _failures[key]
        _prune(bucket, now)
        bucket.append(now)


def reset(key=None):
    key = key or client_key()
    with _lock:
        _failures.pop(key, None)


def retry_after():
    """Сколько секунд осталось до снятия блокировки (для заголовка Retry-After)."""
    key = client_key()
    now = time.monotonic()
    with _lock:
        bucket = _failures[key]
        _prune(bucket, now)
        if not bucket:
            return 0
        return max(0, int(bucket[0] + _window() - now))
