"""
비즈엠 카카오 알림톡 전송 (HTTP 만 담당).
메시지 문구·권한·중복 확인은 services/notifications.py 에 있다.

중복 발송 방지 규칙:
- 연결 자체가 안 된 경우(ConnectTimeout, 요청이 나가기 전 실패)와
  비즈엠이 명시적으로 실패를 돌려준 경우(K120 차단 제외)만 한 번 재시도한다.
- 응답을 기다리다 시간 초과(ReadTimeout)되었거나 응답을 해석할 수 없는 경우는
  "이미 발송됐을 수도 있으므로" 재시도하지 않고 UNKNOWN_RESULT 로 기록한다.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger("students")

# (연결 타임아웃, 응답 대기 타임아웃) 초
REQUEST_TIMEOUT = (3.05, 15)
CHUNK_SIZE = 100

# 오류 코드는 NotificationLog.error_code(최대 10자)에 저장되므로 10자 이내로 유지한다.
BLOCKED = "K120"  # 수신자가 알림톡 차단
CONNECTION_ERROR = "CONN_ERR"  # 연결 실패 (발송 안 됨)
UNKNOWN_RESULT = "UNKNOWN"  # 응답 대기 시간 초과 등, 발송 여부 불명 → 재시도하지 않음
INVALID_PAYLOAD = "NO_PHONE"  # 전화번호가 없거나 메시지를 만들 수 없음


def _error_code_from_message(msg):
    msg = msg or ""
    return msg.split(":")[0] if ":" in msg else msg


class AlimtalkService:
    def __init__(self):
        self.api_url = settings.BIZM_API_URL
        self.user_id = settings.BIZM_USER_ID
        self.profile_key = settings.BIZM_PROFILE_KEY
        self.headers = {"Content-type": "application/json", "userid": self.user_id}

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------
    def _post(self, payloads):
        """
        payloads 를 한 번 전송하고 항목별 결과 코드 목록을 돌려준다.
        성공은 None, 실패는 오류 코드 문자열.
        """
        try:
            res = requests.post(
                self.api_url, headers=self.headers, json=payloads, timeout=REQUEST_TIMEOUT
            )
        except requests.exceptions.ConnectTimeout:
            logger.warning("Alimtalk connect timeout")
            return [CONNECTION_ERROR] * len(payloads)
        except requests.exceptions.ConnectionError as exc:
            # 연결 거부/이름 해석 실패 등. 요청이 서버에 닿았는지 알 수 없는 경우도 섞여 있어
            # 보수적으로 재시도하지 않는다.
            logger.warning("Alimtalk connection error: %s", exc.__class__.__name__)
            return [UNKNOWN_RESULT] * len(payloads)
        except requests.exceptions.RequestException as exc:
            logger.warning("Alimtalk request failed: %s", exc.__class__.__name__)
            return [UNKNOWN_RESULT] * len(payloads)

        if res.status_code >= 500:
            # 게이트웨이 타임아웃(504) 등은 비즈엠이 이미 보냈을 수 있으므로 "결과 불명" (재시도 안 함)
            logger.warning("Alimtalk HTTP %s", res.status_code)
            return [UNKNOWN_RESULT] * len(payloads)
        if res.status_code in (401, 403):
            # 인증 오류: 발송되지 않았지만 다시 보내도 같은 결과라 재시도하지 않음
            logger.warning("Alimtalk HTTP %s", res.status_code)
            return [f"HTTP{res.status_code}"] * len(payloads)

        try:
            result = res.json()
        except ValueError:
            logger.warning("Alimtalk returned non-JSON response (HTTP %s)", res.status_code)
            return [UNKNOWN_RESULT] * len(payloads)

        if not isinstance(result, list):
            return [UNKNOWN_RESULT] * len(payloads)

        codes = []
        for i in range(len(payloads)):
            item = result[i] if i < len(result) and isinstance(result[i], dict) else None
            if item is None:
                codes.append(UNKNOWN_RESULT)
            elif item.get("code") == "success":
                codes.append(None)
            else:
                codes.append(_error_code_from_message(item.get("message")) or UNKNOWN_RESULT)
        return codes

    @staticmethod
    def _should_retry(code):
        # 성공 / 수신 차단 / 발송 여부를 알 수 없음 → 재시도하지 않음
        # 인증 오류(HTTP401/403) → 다시 보내도 같은 결과
        # 연결 실패, 비즈엠이 돌려준 실패 코드 → 발송되지 않았으므로 한 번 재시도
        return code not in (None, BLOCKED, UNKNOWN_RESULT) and not str(code).startswith("HTTP")

    # ------------------------------------------------------------------
    # 공개 API
    # ------------------------------------------------------------------
    def send_payloads(self, payloads):
        """
        여러 건 발송 → 항목별 결과 코드 목록 (성공은 None).
        100건씩 나눠 보내고, 재시도해도 중복 위험이 없는 실패만 한 번 다시 보낸다.
        """

        def run(pairs):
            results = {}
            for start in range(0, len(pairs), CHUNK_SIZE):
                chunk = pairs[start : start + CHUNK_SIZE]
                codes = self._post([p for _, p in chunk])
                for (idx, _), code in zip(chunk, codes):
                    results[idx] = code
            return results

        indexed = list(enumerate(payloads))
        first = run(indexed)
        retry_pairs = [(idx, p) for idx, p in indexed if self._should_retry(first[idx])]
        second = run(retry_pairs) if retry_pairs else {}
        return [second.get(idx, first[idx]) for idx, _ in indexed]

    def make_payload(self, phone, template_id, text):
        """비즈엠 요청 1건. 전화번호가 없으면 None."""
        phn = format_phone(phone)
        if not phn:
            return None
        return {
            "message_type": "AT",
            "phn": phn,
            "profile": self.profile_key,
            "tmplId": template_id,
            "msg": text,
            "smsKind": "N",
        }


def format_phone(phone):
    if not phone:
        return ""
    cleaned = phone.replace("-", "").replace(" ", "")
    return "82" + cleaned[1:] if cleaned.startswith("010") else cleaned
