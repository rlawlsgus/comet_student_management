from rest_framework import permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from django.db.models import Avg, Max, Min, Count
from django.conf import settings
from datetime import date
import requests
import calendar

from ..models import (
    SupplementaryRecord,
    User,
    Class,
    Student,
    Attendance,
    Exam,
    Subject,
    NotificationLog,
)
from ..serializers import SubjectSerializer, NotificationLogSerializer, SupplementaryRecordSerializer


class SubjectViewSet(viewsets.ModelViewSet):
    queryset = Subject.objects.all()
    serializer_class = SubjectSerializer
    permission_classes = [permissions.IsAuthenticated]

    def create(self, request, *args, **kwargs):
        if request.user.role != User.Role.ADMIN and not request.user.is_superuser:
            return Response(
                {"detail": "관리자만 과목을 생성할 수 있습니다."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if request.user.role != User.Role.ADMIN and not request.user.is_superuser:
            return Response(
                {"detail": "관리자만 과목을 수정할 수 있습니다."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if request.user.role != User.Role.ADMIN and not request.user.is_superuser:
            return Response(
                {"detail": "관리자만 과목을 수정할 수 있습니다."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if request.user.role != User.Role.ADMIN and not request.user.is_superuser:
            return Response(
                {"detail": "관리자만 과목을 삭제할 수 있습니다."},
                status=status.HTTP_403_FORBIDDEN,
            )

        instance = self.get_object()
        if instance.class_set.exists():
            return Response(
                {
                    "detail": "해당 과목으로 등록된 반이 존재하여 삭제할 수 없습니다. 반을 먼저 삭제하거나 변경해주세요."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return super().destroy(request, *args, **kwargs)


class NotificationLogPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class NotificationLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    알림톡 발송 이력 조회 뷰셋
    """

    serializer_class = NotificationLogSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = NotificationLogPagination

    def get_queryset(self):
        user = self.request.user
        target_user_id = self.request.query_params.get("user_id")

        # 관리자나 선생님은 모든 기록 또는 특정 사용자 기록 조회 가능
        if user.role in [User.Role.ADMIN, User.Role.TEACHER]:
            if target_user_id:
                return NotificationLog.objects.filter(sender_id=target_user_id)
            return NotificationLog.objects.all()

        # 조교는 자신의 기록만 조회 가능
        return NotificationLog.objects.filter(sender=user)

    @action(detail=False, methods=["delete"])
    def clear_logs(self, request):
        user = request.user
        if user.role != User.Role.ADMIN:
            return Response({"detail": "관리자 권한이 필요합니다."}, status=status.HTTP_403_FORBIDDEN)

        count, _ = NotificationLog.objects.all().delete()
        return Response({"detail": f"성공적으로 {count}개의 발송 이력을 삭제했습니다."}, status=status.HTTP_200_OK)


class DashboardView(APIView):
    """
    학원 대시보드 통계 뷰
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        class_id = request.query_params.get("class_id")
        month_param = request.query_params.get("month")

        target_month = self._parse_target_month(month_param)
        classes = self._get_accessible_classes(user)

        response_data = {
            "class_stats": self._get_class_list_stats(classes),
            "attendance_stats": [],
            "grade_stats": [],
        }

        if class_id:
            selected_class = classes.filter(id=class_id).first()
            if selected_class:
                first_day, last_day = self._get_month_range(target_month)
                response_data["attendance_stats"] = self._get_attendance_stats(
                    selected_class, first_day, last_day
                )
                response_data["grade_stats"] = self._get_grade_stats(
                    selected_class, first_day, last_day
                )

        return Response(response_data)

    def _parse_target_month(self, month_param):
        if month_param:
            try:
                year, month = map(int, month_param.split("-"))
                return date(year, month, 1)
            except (ValueError, TypeError):
                pass
        return date.today().replace(day=1)

    def _get_accessible_classes(self, user):
        classes = Class.objects.all()
        if user.role in [User.Role.TEACHER, User.Role.ASSISTANT]:
            from django.db.models import Q

            return classes.filter(Q(subject__in=user.subjects.all()) | Q(name="퇴원"))
        return classes

    def _get_class_list_stats(self, classes):
        return [
            {
                "id": c.id,
                "name": c.name,
                "subject": c.subject.name if c.subject else "과목없음",
                "student_count": c.students.count(),
            }
            for c in classes
        ]

    def _get_month_range(self, target_month):
        first_day = target_month.replace(day=1)
        last_day = target_month.replace(
            day=calendar.monthrange(target_month.year, target_month.month)[1]
        )
        return first_day, last_day

    def _get_attendance_stats(self, selected_class, first_day, last_day):
        attendances = Attendance.objects.filter(
            class_info=selected_class, date__range=(first_day, last_day)
        ).order_by("date")

        total_students = selected_class.students.count()
        stats_by_date = {}

        for att in attendances:
            d_str = att.date.strftime("%Y-%m-%d")
            if d_str not in stats_by_date:
                stats_by_date[d_str] = {
                    "present": 0,
                    "late": 0,
                    "absent": 0,
                    "is_session_day": False,
                }

            if att.class_type in [
                Attendance.ClassType.REGULAR,
                Attendance.ClassType.ADDITIONAL,
            ]:
                stats_by_date[d_str]["is_session_day"] = True

            if att.is_late:
                stats_by_date[d_str]["late"] += 1
            else:
                stats_by_date[d_str]["present"] += 1

        result = []
        for d_str, counts in sorted(stats_by_date.items()):
            if counts["is_session_day"]:
                counts["absent"] = total_students - (counts["present"] + counts["late"])
            else:
                counts["absent"] = 0

            # Remove the temporary flag before returning
            del counts["is_session_day"]
            result.append({"date": d_str, **counts})
        return result

    def _get_grade_stats(self, selected_class, first_day, last_day):
        recent_exams = Exam.objects.filter(
            attendance__class_info=selected_class,
            attendance__date__range=(first_day, last_day),
        ).exclude(score__isnull=True).exclude(max_score__isnull=True).exclude(max_score=0)

        exam_groups = {}
        for exam in recent_exams:
            # 시험 이름, 만점, 시험 종류가 모두 같아야 같은 시험으로 취급
            group_key = (exam.name, exam.max_score, exam.category, exam.get_category_display())
            if group_key not in exam_groups:
                exam_groups[group_key] = []
            exam_groups[group_key].append(exam.score)

        return [
            {
                "exam_name": name,
                "max_score": max_score,
                "category": category,
                "category_display": category_display,
                "average": round(sum(scores) / len(scores)) if scores else 0,
                "highest": max(scores) if scores else 0,
                "count": len(scores),
            }
            for (name, max_score, category, category_display), scores in exam_groups.items()
        ]


class AlimtalkService:
    """
    비즈엠 알림톡 발송 서비스 엔진
    """

    def __init__(self):
        self.api_url = settings.BIZM_API_URL
        self.user_id = settings.BIZM_USER_ID
        self.profile_key = settings.BIZM_PROFILE_KEY
        self.report_template_id = settings.BIZM_REPORT_TEMPLATE_ID
        self.supp_template_id = settings.BIZM_SUPPLEMENTARY_TEMPLATE_ID
        self.headers = {"Content-type": "application/json", "userid": self.user_id}

    def send(self, notification_data, tmpl_type="report", retry=True):
        payload = self._build_payload(notification_data, tmpl_type)
        if not payload:
            return False, "INVALID_PAYLOAD"

        try:
            res = requests.post(self.api_url, headers=self.headers, json=[payload])
            res.raise_for_status()

            result = res.json()

            if (
                result
                and isinstance(result, list)
                and result[0].get("code") == "success"
            ):
                return True, None

            # 에러 코드 파싱
            error_code = None
            if result and isinstance(result, list):
                msg = result[0].get("message", "")
                error_code = msg.split(":")[0] if ":" in msg else msg

            # K120(사용자 차단)인 경우 재시도 없이 즉시 종료
            if error_code == "K120":
                return False, "K120"

            if retry:
                return self.send(notification_data, tmpl_type, retry=False)
            return False, error_code
        except Exception as e:
            if retry:
                return self.send(notification_data, tmpl_type, retry=False)
            return False, "CONNECTION_ERROR"

    def send_bulk(self, bulk_data, tmpl_type="report"):
        valid_items = []
        for idx, item in enumerate(bulk_data):
            p = self._build_payload(item, tmpl_type)
            if p:
                valid_items.append({"idx": idx, "payload": p, "data": item})

        success_count = 0
        failed_items = []
        temp_failed_details = []

        # 1차 전송 (100건 단위)
        for i in range(0, len(valid_items), 100):
            chunk = valid_items[i : i + 100]
            success_count += self._post_chunk(chunk, temp_failed_details)

        # K120(차단) 항목은 재시도 대상에서 제외하고 즉시 실패 처리
        retry_items = []
        for d in temp_failed_details:
            if d["code"] == "K120":
                item_data = bulk_data[d["idx"]].copy()
                item_data["error_code"] = "K120"
                failed_items.append(item_data)
            else:
                retry_items.append(
                    {
                        "idx": d["idx"],
                        "payload": self._build_payload(bulk_data[d["idx"]], tmpl_type),
                        "data": bulk_data[d["idx"]],
                    }
                )

        # K120이 아닌 실패 건 재시도
        if retry_items:
            final_failed_details = []
            for i in range(0, len(retry_items), 100):
                success_count += self._post_chunk(
                    retry_items[i : i + 100], final_failed_details
                )

            # 최종 실패 항목 정리
            for d in final_failed_details:
                item_data = bulk_data[d["idx"]].copy()
                item_data["error_code"] = d["code"]
                failed_items.append(item_data)

        return success_count, failed_items

    def _post_chunk(self, chunk, failed_details):
        payload_chunk = [c["payload"] for c in chunk]

        try:
            res = requests.post(self.api_url, headers=self.headers, json=payload_chunk)
            res.raise_for_status()

            result = res.json()

            chunk_success = 0
            for r, c in zip(result, chunk):
                if r.get("code") == "success":
                    chunk_success += 1
                else:
                    msg = r.get("message", "")
                    code = msg.split(":")[0] if ":" in msg else msg
                    failed_details.append({"idx": c["idx"], "code": code})
            return chunk_success
        except Exception as e:
            for c in chunk:
                failed_details.append({"idx": c["idx"], "code": "CONNECTION_ERROR"})
            return 0

    def _build_payload(self, data, tmpl_type="report"):
        if tmpl_type == "report":
            phone = self._format_phone(data["student"]["parent_phone"])
            template_id = self.report_template_id
            msg = self._generate_report_msg(data)
        elif tmpl_type == "supplementary":
            phone = self._format_phone(data["parent_phone"])
            template_id = self.supp_template_id
            msg = self._generate_supp_msg(data)
        else:
            return None

        if not phone:
            return None

        return {
            "message_type": "AT",
            "phn": phone,
            "profile": self.profile_key,
            "tmplId": template_id,
            "msg": msg,
            "smsKind": "N",
        }

    def _format_phone(self, phone):
        if not phone:
            return ""
        cleaned = phone.replace("-", "").replace(" ", "")
        return "82" + cleaned[1:] if cleaned.startswith("010") else cleaned

    def _generate_supp_msg(self, data):
        st_name = data["student_name"]
        date = data["supplementary_date"]
        content = data["supplementary_content"]

        return f"""{st_name} 학생 보강 수업 안내

■ 보강 일시: {date}

■ 보강 내용:
{content}

늦지 않게 보내주세요"""

    def _generate_report_msg(self, data):
        st_name = data["student"]["name"]
        att = data["attendance"]

        # 과목명 - 수업종류 (예: 화학 - 정규)
        subject_name = att.get("subject_display", "미지정")
        class_type_info = f"{subject_name} - {att['class_type_display']}"

        exam_lines = []
        for e in data["exams"]:
            line = ""
            if e.get("is_unsubmitted"):
                line = f"- {e['name']}: 미제출"
            elif e["score"] is not None:
                avg = round(e["class_average"], 1) if e.get("class_average") else "-"
                high = e["class_max_score"] if e.get("class_max_score") else "-"
                avg_label = e.get("average_label", "반 평균")
                line = f"- {e['name']}: {e['score']}점 / {e['max_score']}점\n  ({avg_label}: {avg}점 / 최고: {high}점)"
            elif e["grade"]:
                line = f"- {e['name']}: {e['grade']} 등급"
            else:
                line = f"- {e['name']}: 평가 완료"

            if e.get("comment"):
                line += f"\n  (코멘트: {e['comment']})"

            exam_lines.append(line)

        exam_details = (
            "\n".join(exam_lines) if exam_lines else "진행된 테스트가 없습니다."
        )

        return f"""{st_name} 학생 수업 결과 보고서

■ 수업 일시: {att['date']}
■ 수업 종류: {class_type_info}
■ 출석 상태: {'지각' if att['is_late'] else '출석'}
■ 숙제 이행도: {att['homework_completion']}%
■ 숙제 정확도: {att['homework_accuracy']}%

■ 수업 내용:
{att['content'] or '내용 없음'}

■ 테스트 상세 결과:
{exam_details}"""


class KakaoNotificationView(APIView):
    """
    카카오 알림톡 발송 뷰 (단건/일괄/보강)
    """

    permission_classes = [permissions.IsAuthenticated]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.alimtalk = AlimtalkService()

    def post(self, request):
        mode = request.data.get("type")
        try:
            if mode == "single":
                return self._handle_single(request)
            if mode == "bulk":
                return self._handle_bulk(request)
            if mode == "supplementary":
                return self._handle_supplementary(request)
            return Response({"detail": "유효하지 않은 유형입니다."}, status=400)
        except Exception as e:
            return Response({"detail": str(e)}, status=500)

    def _handle_single(self, request):
        s_id, a_id = request.data.get("student_id"), request.data.get("attendance_id")
        use_subject_average = request.data.get("use_subject_average", False)
        preview = request.data.get("preview", False)
        if not s_id or not a_id:
            return Response({"detail": "필수 ID가 누락되었습니다."}, status=400)

        try:
            student = Student.objects.get(id=s_id)
            attendance = Attendance.objects.get(id=a_id, student=student)
        except (Student.DoesNotExist, Attendance.DoesNotExist):
            return Response({"detail": "데이터를 찾을 수 없습니다."}, status=404)

        # 권한 체크
        if request.user.role in [User.Role.TEACHER, User.Role.ASSISTANT]:
            if attendance.class_info:
                if not request.user.subjects.filter(
                    id=attendance.class_info.subject_id
                ).exists():
                    return Response({"detail": "권한이 없습니다."}, status=403)
            elif attendance.class_info and attendance.class_info.name != "퇴원":
                return Response({"detail": "권한이 없습니다."}, status=403)

        data = self._prepare_notification_data(student, attendance, use_subject_average=use_subject_average)
        if preview:
            return Response(data)
        success, error_code = self.alimtalk.send(data)
        
        # 발송 기록 저장
        payload = self.alimtalk._build_payload(data, tmpl_type="report")
        NotificationLog.objects.create(
            sender=request.user,
            student=student,
            type=NotificationLog.Type.REPORT,
            content=payload["msg"] if payload else "메시지 생성 실패",
            status="SUCCESS" if success else "FAILED",
            error_code=error_code
        )

        if success:
            return Response({"message": f"{student.name} 학생 전송 성공", "data": data})

        detail = "발송 실패"
        if error_code == "K120":
            detail = "사용자가 알림톡을 차단했습니다."

        return Response(
            {"detail": detail, "error_code": error_code, "data": data},
            status=status.HTTP_400_BAD_REQUEST,
        )

    def _handle_bulk(self, request):
        student_ids = request.data.get("student_ids", [])
        target_date = request.data.get("target_date")
        use_subject_average = request.data.get("use_subject_average", False)
        if not student_ids or not target_date:
            return Response({"detail": "데이터가 누락되었습니다."}, status=400)

        students = Student.objects.filter(id__in=student_ids)
        if request.user.role in [User.Role.TEACHER, User.Role.ASSISTANT]:
            from django.db.models import Q

            students = students.filter(
                Q(classes__subject__in=request.user.subjects.all())
                | Q(classes__name="퇴원")
            ).distinct()

        bulk_data = []
        for st in students:
            # 해당 날짜의 출석 기록 찾기
            att = Attendance.objects.filter(student=st, date=target_date).first()
            if att and request.user.role in [User.Role.TEACHER, User.Role.ASSISTANT]:
                if (
                    att.class_info
                    and not request.user.subjects.filter(
                        id=att.class_info.subject_id
                    ).exists()
                    and att.class_info.name != "퇴원"
                ):
                    continue

            if att:
                bulk_data.append(self._prepare_notification_data(st, att, use_subject_average=use_subject_average))

        if not bulk_data:
            return Response({"detail": "전송할 출석 기록이 없습니다."}, status=400)

        if request.data.get("preview"):
            return Response(bulk_data)

        success_count, failed_items = self.alimtalk.send_bulk(bulk_data)
        
        # 발송 기록 저장
        failed_att_ids = {item["attendance"]["id"] for item in failed_items}
        for data in bulk_data:
            att_id = data["attendance"]["id"]
            is_failed = att_id in failed_att_ids
            error_code = next((item.get("error_code") for item in failed_items if item["attendance"]["id"] == att_id), None) if is_failed else None
            
            payload = self.alimtalk._build_payload(data, tmpl_type="report")
            NotificationLog.objects.create(
                sender=request.user,
                student_id=data["student"]["id"],
                type=NotificationLog.Type.REPORT,
                content=payload["msg"] if payload else "메시지 생성 실패",
                status="SUCCESS" if not is_failed else "FAILED",
                error_code=error_code
            )

        message = f"{success_count}명 전송 성공"

        blocked_count = sum(
            1 for item in failed_items if item.get("error_code") == "K120"
        )
        if blocked_count > 0:
            message += f" (차단된 사용자 {blocked_count}명 제외)"

        return Response(
            {
                "message": message,
                "total": len(bulk_data),
                "success": success_count,
                "failed_items": failed_items,
            }
        )

    def _handle_supplementary(self, request):
        s_id = request.data.get("student_id")
        date = request.data.get("supplementary_date")
        content = request.data.get("supplementary_content")

        if not all([s_id, date, content]):
            return Response({"detail": "필수 데이터가 누락되었습니다."}, status=400)

        try:
            student = Student.objects.get(id=s_id)
        except Student.DoesNotExist:
            return Response({"detail": "학생을 찾을 수 없습니다."}, status=404)

        data = {
            "student_name": student.name,
            "parent_phone": student.parent_phone,
            "supplementary_date": date,
            "supplementary_content": content,
        }

        success, error_code = self.alimtalk.send(data, tmpl_type="supplementary")
        
        # 발송 기록 저장
        payload = self.alimtalk._build_payload(data, tmpl_type="supplementary")
        NotificationLog.objects.create(
            sender=request.user,
            student=student,
            type=NotificationLog.Type.SUPPLEMENTARY,
            content=payload["msg"] if payload else "메시지 생성 실패",
            status="SUCCESS" if success else "FAILED",
            error_code=error_code
        )

        if success:
            # 보강 안내 기록 저장
            SupplementaryRecord.objects.create(
                student=student, date_info=date, content=content
            )
            return Response(
                {"message": f"{student.name} 학생 보강 안내 전송 성공", "data": data}
            )

        detail = "발송 실패"
        if error_code == "K120":
            detail = "사용자가 알림톡을 차단했습니다."

        return Response(
            {"detail": detail, "error_code": error_code, "data": data},
            status=status.HTTP_400_BAD_REQUEST,
        )

    def _prepare_notification_data(self, student, attendance, use_subject_average=False):
        related_exams = Exam.objects.filter(attendance=attendance)

        # 반 평균 및 최고점 계산 (원점수 기반, 이름+만점+시험종류 기준)
        exam_stats_map = {}
        if attendance.class_info:
            for e in related_exams:
                if e.score is not None and e.max_score:
                    if use_subject_average and attendance.class_info.subject:
                        # 같은 과목 모든 반에서 이름, 만점, 시험 종류가 동일한 시험들 필터링
                        class_exams = Exam.objects.filter(
                            attendance__class_info__subject=attendance.class_info.subject,
                            name=e.name,
                            max_score=e.max_score,
                            category=e.category
                        ).exclude(score__isnull=True)
                    else:
                        # 같은 반에서 이름, 만점, 시험 종류가 동일한 시험들 필터링
                        class_exams = Exam.objects.filter(
                            attendance__class_info=attendance.class_info,
                            name=e.name,
                            max_score=e.max_score,
                            category=e.category
                        ).exclude(score__isnull=True)
                    
                    stats = class_exams.aggregate(avg=Avg("score"), high=Max("score"))
                    exam_stats_map[(e.name, e.max_score, e.category)] = {
                        "avg": stats["avg"] or 0,
                        "high": stats["high"] or 0
                    }
            
        exams = []
        for e in related_exams:
            s = exam_stats_map.get((e.name, e.max_score, e.category), {}) if attendance.class_info else {}
            exams.append(
                {
                    "name": e.name,
                    "score": e.score,
                    "max_score": e.max_score,
                    "grade": e.grade,
                    "comment": e.comment,
                    "is_unsubmitted": e.is_unsubmitted,
                    "class_average": s.get("avg", 0),
                    "class_max_score": s.get("high", 0),
                    "average_label": "전체 평균" if use_subject_average else "반 평균",
                    "category_display": e.get_category_display(),
                }
            )

        return {
            "student": {
                "id": student.id,
                "name": student.name,
                "parent_phone": student.parent_phone,
            },
            "attendance": {
                "id": attendance.id,
                "date": attendance.date.strftime("%Y-%m-%d"),
                "class_type_display": attendance.get_class_type_display(),
                "subject_display": (
                    attendance.class_info.subject.name
                    if attendance.class_info and attendance.class_info.subject
                    else "미지정"
                ),
                "content": attendance.content,
                "is_late": attendance.is_late,
                "homework_completion": attendance.homework_completion,
                "homework_accuracy": attendance.homework_accuracy,
            },
            "exams": exams,
        }
