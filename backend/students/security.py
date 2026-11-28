"""
로그인 무차별 대입 방지.

- IP 별로 로그인 실패 횟수를 캐시에 기록하고, 일정 횟수를 넘으면 잠시 막는다.
- API 로그인(/api/login/)과 Django 관리자 로그인 둘 다 같은 카운터를 쓴다.
- 캐시는 settings.CACHES (기본: 파일 캐시) 를 쓰므로 DB 테이블이 필요 없다.
"""

import time

from django.conf import settings
from django.core.cache import cache
from rest_framework.throttling import BaseThrottle

_ident = BaseThrottle()


def client_ip(request) -> str:
    """
    실제 접속자 IP. ALB 뒤에서는 X-Forwarded-For 의 마지막 값(ALB 가 붙인 값)을 쓴다.
    (settings.REST_FRAMEWORK["NUM_PROXIES"] 기준, DRF 스로틀과 같은 방식)
    """
    return _ident.get_ident(request) or "unknown"


def _key(request) -> str:
    return f"login-fail:{client_ip(request)}"


def _limits():
    return (
        int(getattr(settings, "LOGIN_FAILURE_LIMIT", 10)),
        int(getattr(settings, "LOGIN_FAILURE_WINDOW_SECONDS", 15 * 60)),
    )


def _current(key):
    """(실패 횟수, 만료 시각). 만료됐거나 없으면 (0, 0)."""
    value = cache.get(key)
    if isinstance(value, dict) and value.get("until", 0) > time.time():
        return int(value.get("count", 0)), float(value["until"])
    return 0, 0.0


def is_login_blocked(request) -> bool:
    limit, _ = _limits()
    count, _ = _current(_key(request))
    return count >= limit


def register_login_failure(request) -> None:
    # cache.incr 는 (파일 캐시에서) 만료 시간을 기본값으로 다시 늘려 버리므로 쓰지 않는다.
    # 첫 실패 시각부터 정해진 시간(기본 15분)이 지나면 풀리도록 만료 시각을 직접 저장한다.
    _, window = _limits()
    key = _key(request)
    count, until = _current(key)
    if not count:
        until = time.time() + window
    remaining = max(1, int(until - time.time()))
    cache.set(key, {"count": count + 1, "until": until}, remaining)


def reset_login_failures(request) -> None:
    cache.delete(_key(request))


LOGIN_BLOCKED_MESSAGE = "로그인 시도가 너무 많습니다. 잠시 후 다시 시도해주세요."
