import copy
import logging
from datetime import date

from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .. import access
from ..exceptions import GENERIC_ERROR_MESSAGE
from ..models import NotificationLog
from ..serializers import NotificationLogSerializer
from ..services import notification_dedup as dedup
from ..services import notifications as notif
from ..services.alimtalk import BLOCKED
from ..utils import int_param

logger = logging.getLogger("students")

# 화면은 필터된 학생 전체를 보내고, 서버가 그날 출석이 있는 학생만 골라 보낸다
BULK_MAX_STUDENTS = 1000


class NotificationLogPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class NotificationLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    알림톡 발송 이력 조회
    - 관리자: 전체 (user_id 로 발송자 필터)
    - 선생님: 자기가 보낸 기록 + 자기 과목 학생에게 간 기록 (user_id 로 발송자 필터)
    - 조교: 자기가 보낸 기록만
    """

    serializer_class = NotificationLogSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = NotificationLogPagination

    def get_queryset(self):
        user = self.request.user
        queryset = access.accessible_notification_logs(
            user, NotificationLog.objects.select_related("sender", "student")
        )
        target_user_id = int_param(self.request, "user_id")
        if target_user_id and not access.is_assistant(user):
            queryset = queryset.filter(sender_id=target_user_id)
        return queryset.order_by("-created_at", "-id")

    @action(detail=False, methods=["delete"])
    def clear_logs(self, request):
        if not access.is_admin(request.user):
            return Response({"detail": "관리자 권한이 필요합니다."}, status=status.HTTP_403_FORBIDDEN)

        count, _ = NotificationLog.objects.all().delete()
        return Response({"detail": f"성공적으로 {count}개의 발송 이력을 삭제했습니다."}, status=status.HTTP_200_OK)


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _expected(value):
    """미리보기 때 받은 지문 {key: fingerprint}. 없으면 None (확인 생략)."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValidationError({"expected_fingerprints": "형식이 올바르지 않습니다."})
    return {str(k): str(v) for k, v in value.items()}


class KakaoNotificationView(APIView):
    """
    카카오 알림톡 발송 (요청 해석 + 응답 만들기만 담당).

    type
    - single        : 출석 기록 1건의 수업 결과 보고서 (student_id, attendance_id)
    - bulk          : 학생들의 그날 수업 결과 보고서 (student_ids, target_date)
    - supplementary : 보강 안내 (student_id, supplementary_date, supplementary_content)
    공통 옵션
    - preview=true  : 보내지 않고 실제로 나갈 문자(message)와 지문(fingerprint)을 돌려줌
    - expected_fingerprints={key: fingerprint} : 미리보기와 달라진 건은 보내지 않음
    - resend=true   : 같은 내용으로 이미 보낸 건도 다시 보냄

    권한 확인·문구·중복 확인은 services/notifications.py 에 있다.
    조교에게는 응답의 학부모 전화번호를 가려서 보낸다.
    """

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "notifications"

    def post(self, request):
        mode = request.data.get("type")
        handlers = {
            "single": self._handle_single,
            "bulk": self._handle_bulk,
            "supplementary": self._handle_supplementary,
        }
        handler = handlers.get(mode)
        if handler is None:
            return Response({"detail": "유효하지 않은 유형입니다."}, status=400)
        try:
            return handler(request)
        except notif.NotificationError as exc:
            return Response({"detail": exc.detail}, status=exc.status)
        except ValidationError:
            raise
        except Exception:
            # 내부 오류 내용은 서버 로그에만 남기고 응답에는 노출하지 않는다.
            logger.exception("Kakao notification failed (type=%s)", mode)
            return Response({"detail": GENERIC_ERROR_MESSAGE}, status=500)

    # ------------------------------------------------------------------
    # 응답용 데이터 (조교에게는 전화번호 마스킹)
    # ------------------------------------------------------------------
    @staticmethod
    def _for_response(user, data):
        if not access.is_assistant(user):
            return data
        data = copy.deepcopy(data)
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item.get("student"), dict) and "parent_phone" in item["student"]:
                item["student"]["parent_phone"] = access.mask_phone(item["student"]["parent_phone"])
            if "parent_phone" in item:
                item["parent_phone"] = access.mask_phone(item["parent_phone"])
        return data

    def _single_response(self, request, message, success_text):
        """메시지 1건을 보내고 결과를 기존 응답 형태로 돌려준다."""
        user = request.user
        [outcome] = notif.deliver(
            user,
            [message],
            resend=_truthy(request.data.get("resend", False)),
            expected=_expected(request.data.get("expected_fingerprints")),
        )
        data = self._for_response(user, message.data)
        if outcome.result == notif.SENT:
            return Response({"message": success_text, "data": data})

        if outcome.result == notif.SKIPPED:
            body = {"detail": outcome.reason, "code": outcome.code, "data": data}
            if outcome.code == notif.ALREADY_SENT:
                body["detail"] += " 다시 보내려면 '다시 보내기'를 선택하세요."
                body["already_sent"] = dedup.describe(outcome.previous)
            if outcome.code == notif.CHANGED:
                body["preview"] = self._for_response(user, notif.preview_items([message])[0])
            return Response(body, status=status.HTTP_409_CONFLICT)

        return Response(
            {"detail": outcome.reason, "error_code": outcome.code, "data": data},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # ------------------------------------------------------------------
    # 단건 수업 보고서
    # ------------------------------------------------------------------
    def _handle_single(self, request):
        s_id, a_id = request.data.get("student_id"), request.data.get("attendance_id")
        if not s_id or not a_id:
            return Response({"detail": "필수 ID가 누락되었습니다."}, status=400)
        message = notif.REPORT.for_attendance(
            request.user, s_id, a_id, _truthy(request.data.get("use_subject_average", False))
        )
        if _truthy(request.data.get("preview", False)):
            return Response(self._for_response(request.user, notif.preview_items([message])[0]))
        return self._single_response(request, message, f"{message.student_name} 학생 전송 성공")

    # ------------------------------------------------------------------
    # 일괄 수업 보고서
    # ------------------------------------------------------------------
    def _handle_bulk(self, request):
        user = request.user
        student_ids = request.data.get("student_ids") or []
        target_date = request.data.get("target_date")
        if not student_ids or not target_date:
            return Response({"detail": "데이터가 누락되었습니다."}, status=400)
        if not isinstance(student_ids, list) or len(student_ids) > BULK_MAX_STUDENTS:
            return Response(
                {"detail": f"한 번에 최대 {BULK_MAX_STUDENTS}명까지 보낼 수 있습니다."}, status=400
            )
        try:
            student_ids = [int(s) for s in student_ids]
        except (TypeError, ValueError):
            return Response({"detail": "학생 ID 형식이 올바르지 않습니다."}, status=400)
        try:
            target_date = date.fromisoformat(str(target_date))
        except ValueError:
            return Response({"detail": "날짜 형식이 올바르지 않습니다. (예: 2026-01-31)"}, status=400)

        messages = notif.REPORT.for_date(
            user, student_ids, target_date, _truthy(request.data.get("use_subject_average", False))
        )
        if not messages:
            return Response({"detail": "전송할 출석 기록이 없습니다."}, status=400)

        if _truthy(request.data.get("preview")):
            return Response(self._for_response(user, notif.preview_items(messages)))

        outcomes = notif.deliver(
            user,
            messages,
            resend=_truthy(request.data.get("resend", False)),
            expected=_expected(request.data.get("expected_fingerprints")),
        )
        sent = [o for o in outcomes if o.result == notif.SENT]
        failed = [o for o in outcomes if o.result == notif.FAILED]
        skipped = [o for o in outcomes if o.result == notif.SKIPPED]

        failed_items = [{**o.message.data, "error_code": o.code} for o in failed]
        skipped_items = [
            {
                **o.message.data,
                "code": o.code,
                "skip_reason": o.reason,
                "already_sent": dedup.describe(o.previous),
            }
            for o in skipped
        ]

        summary = f"{len(sent)}명 전송 성공"
        blocked_count = sum(1 for o in failed if o.code == BLOCKED)
        if blocked_count:
            summary += f" (차단된 사용자 {blocked_count}명 제외)"
        already = sum(1 for o in skipped if o.code == notif.ALREADY_SENT)
        changed = sum(1 for o in skipped if o.code == notif.CHANGED)
        if already:
            summary += f" (이미 보낸 {already}명은 다시 보내지 않음)"
        if changed:
            summary += f" (미리보기 이후 내용이 바뀐 {changed}명은 보내지 않음 — 다시 확인해주세요)"

        return Response(
            {
                "message": summary,
                "total": len(outcomes),
                "sent": len(sent) + len(failed),
                "success": len(sent),
                "failed_items": self._for_response(user, failed_items),
                "skipped_items": self._for_response(user, skipped_items),
            }
        )

    # ------------------------------------------------------------------
    # 보강 안내
    # ------------------------------------------------------------------
    def _handle_supplementary(self, request):
        message = notif.SUPPLEMENTARY.for_student(
            request.user,
            request.data.get("student_id"),
            request.data.get("supplementary_date"),
            request.data.get("supplementary_content"),
        )
        if _truthy(request.data.get("preview", False)):
            return Response(self._for_response(request.user, notif.preview_items([message])[0]))
        return self._single_response(
            request, message, f"{message.student_name} 학생 보강 안내 전송 성공"
        )
