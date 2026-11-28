from django.db import transaction
from django.db.models import Avg, Count, Max
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .. import access
from ..models import Attendance, Exam
from ..serializers import AttendanceSerializer, ExamSerializer
from ..services import bulk_records
from ..utils import int_param


def _forbidden(message):
    return Response({"detail": message}, status=status.HTTP_403_FORBIDDEN)


class AttendanceViewSet(viewsets.ModelViewSet):
    """
    출석 기록. 조회 범위와 "새로 넣는 값"(반/학생)의 권한 검사는
    access 모듈 + AttendanceSerializer.validate 에서 처리한다.
    """

    queryset = Attendance.objects.all()
    serializer_class = AttendanceSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = access.accessible_attendances(
            self.request.user,
            Attendance.objects.select_related("student", "class_info"),
        )

        student_id = int_param(self.request, "student_id")
        class_id = int_param(self.request, "class_id")
        date = self.request.query_params.get("date")

        if student_id:
            queryset = queryset.filter(student_id=student_id)
        if class_id:
            queryset = queryset.filter(class_info_id=class_id)
        if date:
            queryset = queryset.filter(date=date)

        return queryset.order_by("-date", "-id")

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """
        출석·시험 일괄 입력 (형식과 경우별 처리는 services/bulk_records.py 참고).
        dry_run=true 면 저장하지 않고 결과만 미리 보여준다.
        """
        try:
            result, has_error = bulk_records.bulk_record(request.data, request)
        except bulk_records.BulkInputError as exc:
            detail = exc.detail
            return Response(
                {"detail": detail if isinstance(detail, str) else " ".join(detail), "errors": detail},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if has_error:
            return Response(
                {**result, "detail": "오류가 있는 학생이 있어 아무것도 저장하지 않았습니다."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(result, status=status.HTTP_200_OK if result["dry_run"] else status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        # get_object() 는 접근 가능한 기록만 찾으므로 남의 과목 기록은 404
        instance = self.get_object()
        with transaction.atomic():
            exam_count = instance.exam_set.count()
            instance.exam_set.all().delete()
            instance.delete()

        return Response(
            {
                "message": f"출석 기록과 함께 {exam_count}개의 시험 기록이 성공적으로 삭제되었습니다."
            },
            status=status.HTTP_200_OK,
        )


class ExamViewSet(viewsets.ModelViewSet):
    queryset = Exam.objects.all()
    serializer_class = ExamSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = access.accessible_exams(
            self.request.user,
            Exam.objects.select_related("attendance__student"),
        )

        student_id = int_param(self.request, "student_id")
        class_id = int_param(self.request, "class_id")

        if student_id:
            queryset = queryset.filter(attendance__student_id=student_id)
        if class_id:
            queryset = queryset.filter(attendance__class_info_id=class_id)

        return queryset.order_by("-attendance__date", "-id")

    @action(detail=False, methods=["get"])
    def exam_averages(self, request):
        """
        시험(이름+만점+종류)별 평균/최고점.
        student_id 를 주면 그 학생이 본 시험 종류만 계산한다 (숫자는 기존과 같고, 계산량만 줄어듦).
        """
        class_id = int_param(request, "class_id")
        student_id = int_param(request, "student_id")

        queryset = access.accessible_exams(request.user)

        if class_id:
            queryset = queryset.filter(attendance__class_info_id=class_id)

        if student_id:
            student_exam_names = (
                access.accessible_exams(request.user)
                .filter(attendance__student_id=student_id)
                .values_list("name", flat=True)
                .distinct()
            )
            queryset = queryset.filter(name__in=list(student_exam_names))

        # 점수 기반 시험 필터링
        queryset = queryset.exclude(score__isnull=True).exclude(max_score__isnull=True).exclude(max_score=0)

        exam_stats = (
            queryset.values("name", "max_score", "category")
            .annotate(
                average_score=Avg("score"),
                highest_score=Max("score"),
                count=Count("id"),
            )
            .order_by("name", "max_score", "category")
        )

        return Response(exam_stats)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.delete()
        return Response(
            {"message": "시험 기록이 성공적으로 삭제되었습니다."},
            status=status.HTTP_200_OK,
        )
