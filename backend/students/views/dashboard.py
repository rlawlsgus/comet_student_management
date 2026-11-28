import calendar
from datetime import date

from django.db.models import Count
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import access
from ..models import Attendance, Class, Exam
from ..utils import int_param


class DashboardView(APIView):
    """
    학원 대시보드 통계 뷰
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        class_id = int_param(request, "class_id")
        target_month = self._parse_target_month(request.query_params.get("month"))
        classes = access.accessible_classes(
            user,
            Class.objects.select_related("subject").annotate(
                num_students=Count("students", distinct=True)
            ),
        ).order_by("id")

        response_data = {
            "class_stats": self._get_class_list_stats(classes),
            "attendance_stats": [],
            "grade_stats": [],
        }

        if class_id:
            selected_class = next((c for c in classes if c.id == class_id), None)
            if selected_class:
                first_day, last_day = self._get_month_range(target_month)
                response_data["attendance_stats"] = self._get_attendance_stats(
                    selected_class, first_day, last_day
                )
                response_data["grade_stats"] = self._get_grade_stats(
                    selected_class, first_day, last_day
                )

        return Response(response_data)

    @staticmethod
    def _parse_target_month(month_param):
        if month_param:
            try:
                year, month = map(int, month_param.split("-"))
                return date(year, month, 1)
            except (ValueError, TypeError):
                pass
        return date.today().replace(day=1)

    @staticmethod
    def _get_class_list_stats(classes):
        return [
            {
                "id": c.id,
                "name": c.name,
                "subject": c.subject.name if c.subject else "과목없음",
                "student_count": c.num_students,
            }
            for c in classes
        ]

    @staticmethod
    def _get_month_range(target_month):
        first_day = target_month.replace(day=1)
        last_day = target_month.replace(
            day=calendar.monthrange(target_month.year, target_month.month)[1]
        )
        return first_day, last_day

    @staticmethod
    def _get_attendance_stats(selected_class, first_day, last_day):
        attendances = (
            Attendance.objects.filter(
                class_info=selected_class, date__range=(first_day, last_day)
            )
            .only("date", "class_type", "is_late")
            .order_by("date")
        )

        total_students = selected_class.num_students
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

            del counts["is_session_day"]
            result.append({"date": d_str, **counts})
        return result

    @staticmethod
    def _get_grade_stats(selected_class, first_day, last_day):
        recent_exams = (
            Exam.objects.filter(
                attendance__class_info=selected_class,
                attendance__date__range=(first_day, last_day),
            )
            .exclude(score__isnull=True)
            .exclude(max_score__isnull=True)
            .exclude(max_score=0)
            .only("name", "max_score", "category", "score")
        )

        exam_groups = {}
        for exam in recent_exams:
            # 시험 이름, 만점, 시험 종류가 모두 같아야 같은 시험으로 취급
            group_key = (exam.name, exam.max_score, exam.category, exam.get_category_display())
            exam_groups.setdefault(group_key, []).append(exam.score)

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
