"""
알림톡 중복 발송 방지.

"같은 내용" 의 정의
- 같은 학생, 같은 종류(수업 보고서 / 보강 안내), 같은 메시지 본문.
- 단, 수업 보고서의 "(반 평균: 72.5점 / 최고: 95점)" 처럼 다른 학생 점수가 들어오면 바뀌는
  통계 부분은 비교에서 뺀다. (그렇지 않으면 평균이 조금만 바뀌어도 같은 보고서가 또 나감)
  → 이 학생의 날짜·수업·출석·숙제·점수·코멘트가 같으면 "같은 내용" 이다.
- 점수를 고치는 등 학생 본인 내용이 바뀌면 다른 내용이므로 다시 보낼 수 있다.

막는 경우
- 이전 발송이 성공(SUCCESS) 했거나,
- 결과를 알 수 없음(UNKNOWN: 응답 대기 시간 초과 등, 실제로 갔을 수 있음) 인 경우.
- 사용자가 화면에서 "그래도 다시 보내기"(resend=true) 를 고르면 보낸다.

동시에 두 번 누르는 경우는 잠금 파일로 막는다 (2분 동안 같은 메시지 발송 중이면 대기).
"""

import hashlib
import os
import re
import tempfile
import time

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from ..models import NotificationLog
from .alimtalk import UNKNOWN_RESULT

_STATS_PATTERN = re.compile(r"\n?[ \t]*\((?:반 평균|전체 평균):[^)\n]*\)")
# 예전 문자는 "80.0점" 처럼 보냈으므로 "80점" 과 같은 내용으로 본다
_TRAILING_ZERO = re.compile(r"(\d+)\.0(?=점)")
LOCK_SECONDS = 120


def fingerprint(message: str) -> str:
    text = _STATS_PATTERN.sub("", message or "")
    text = _TRAILING_ZERO.sub(r"\1", text)
    text = "\n".join(line.rstrip() for line in text.strip().splitlines())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def previous_sends(student_ids, log_type):
    """{(student_id, fingerprint): 가장 최근 발송 로그} — 성공 또는 결과 불명만."""
    logs = NotificationLog.objects.filter(
        Q(status="SUCCESS") | Q(status="FAILED", error_code=UNKNOWN_RESULT),
        student_id__in=list(student_ids),
        type=log_type,
    ).only("id", "student_id", "content", "status", "created_at")
    found = {}
    for log in logs:
        key = (log.student_id, fingerprint(log.content))
        if key not in found or log.created_at > found[key].created_at:
            found[key] = log
    return found


def describe(log):
    """화면에 보여줄 이전 발송 정보."""
    if log is None:
        return None
    return {
        "sent_at": log.created_at.isoformat(),
        "status": "SUCCESS" if log.status == "SUCCESS" else "UNKNOWN",
        "log_id": log.id,
    }


def duplicate_message(log):
    when = timezone.localtime(log.created_at).strftime("%Y-%m-%d %H:%M")
    if log.status == "SUCCESS":
        return f"{when} 에 같은 내용으로 이미 발송했습니다."
    return f"{when} 에 같은 내용으로 보냈는데 결과를 알 수 없습니다(이미 전달됐을 수 있음)."


def _lock_path(student_id, log_type, fp):
    lock_dir = getattr(settings, "NOTIFICATION_LOCK_DIR", None) or os.path.join(
        tempfile.gettempdir(), "comet-student-locks"
    )
    os.makedirs(lock_dir, exist_ok=True)
    name = hashlib.sha256(f"{log_type}:{student_id}:{fp}".encode()).hexdigest()
    return os.path.join(lock_dir, f"{name}.lock")


def acquire(student_id, log_type, fp) -> bool:
    """
    "지금 보내는 중" 잠금. 운영체제의 O_CREAT|O_EXCL 파일 생성은 원자적이라
    같은 서버의 gunicorn 워커 여러 개가 동시에 눌러도 한 곳만 성공한다.
    (프로세스가 죽어 남은 잠금은 LOCK_SECONDS 가 지나면 무시)
    """
    path = _lock_path(student_id, log_type, fp)
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(path) <= LOCK_SECONDS:
                    return False
                os.remove(path)  # 오래된 잠금 → 지우고 한 번 더 시도
            except FileNotFoundError:
                pass
    return False


def release(student_id, log_type, fp) -> None:
    try:
        os.remove(_lock_path(student_id, log_type, fp))
    except FileNotFoundError:
        pass
