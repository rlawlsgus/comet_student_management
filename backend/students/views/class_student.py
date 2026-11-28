from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .. import access
from ..models import Class, Exam, Student
from ..serializers import (
    AttendanceSerializer,
    ClassSerializer,
    ExamSerializer,
    StudentDetailSerializer,
    StudentSerializer,
    SupplementaryRecordSerializer,
)
from ..services import student_import
from ..utils import int_param


def _forbidden(message):
    return Response({"detail": message}, status=status.HTTP_403_FORBIDDEN)


class ClassViewSet(viewsets.ModelViewSet):
    queryset = Class.objects.all()
    serializer_class = ClassSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        queryset = access.accessible_classes(
            user,
            Class.objects.select_related("subject")
            .prefetch_related("students")
            .annotate(num_students=Count("students", distinct=True)),
        )

        subject = int_param(self.request, "subject")
        if subject:
            # 특정 과목 필터링 시에도 "퇴원" 반은 함께 보여준다
            queryset = queryset.filter(
                Q(subject_id=subject) | Q(name=access.DISCHARGED_CLASS_NAME)
            )
        return queryset.order_by("id")

    def _check_subject_change(self, request, final_name):
        """선생님은 자기 과목으로만 반을 만들거나 옮길 수 있다."""
        if not access.is_teacher(request.user) or access.is_admin(request.user):
            return None
        subject_id = request.data.get("subject")
        if not subject_id or final_name == access.DISCHARGED_CLASS_NAME:
            return None
        try:
            subject_id = int(subject_id)
        except (TypeError, ValueError):
            return None  # 형식 오류는 serializer 가 400 으로 처리
        if subject_id not in access.subject_ids(request.user):
            return _forbidden("자신의 과목의 반만 생성/변경할 수 있습니다.")
        return None

    def create(self, request, *args, **kwargs):
        if access.is_assistant(request.user):
            return _forbidden("조교는 반을 생성할 수 없습니다.")

        name = request.data.get("name")
        if name == access.DISCHARGED_CLASS_NAME:
            if Class.objects.filter(name=access.DISCHARGED_CLASS_NAME).exists():
                return Response(
                    {"detail": '"퇴원" 반은 이미 존재합니다.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            denied = self._check_subject_change(request, name)
            if denied:
                return denied

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def _update(self, request, partial, *args, **kwargs):
        if access.is_assistant(request.user):
            return _forbidden("조교는 반을 수정할 수 없습니다.")

        instance = self.get_object()
        new_name = request.data.get("name")

        if instance.name == access.DISCHARGED_CLASS_NAME and (
            (not partial and new_name != access.DISCHARGED_CLASS_NAME)
            or (partial and new_name and new_name != access.DISCHARGED_CLASS_NAME)
        ):
            return Response(
                {"detail": '"퇴원" 반의 이름은 변경할 수 없습니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # "퇴원" 반은 이름으로 구별하므로 다른 반을 "퇴원" 으로 바꾸면 과목 구분이 사라진다
        if new_name == access.DISCHARGED_CLASS_NAME and instance.name != access.DISCHARGED_CLASS_NAME:
            return Response(
                {"detail": '다른 반의 이름을 "퇴원" 으로 바꿀 수 없습니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not access.can_manage_class(request.user, instance):
            return _forbidden("자신의 과목의 반만 수정할 수 있습니다.")

        denied = self._check_subject_change(request, new_name or instance.name)
        if denied:
            return denied

        return viewsets.ModelViewSet.update(self, request, *args, partial=partial, **kwargs)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        return self._update(request, partial, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        return self._update(request, True, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()

        if instance.name == access.DISCHARGED_CLASS_NAME:
            return Response(
                {"detail": '"퇴원" 반은 삭제할 수 없습니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if access.is_assistant(request.user):
            return _forbidden("조교는 반을 삭제할 수 없습니다.")

        if not access.can_manage_class(request.user, instance):
            return _forbidden("자신의 과목의 반만 삭제할 수 있습니다.")

        instance.delete()
        return Response(
            {"message": "반이 성공적으로 삭제되었습니다."},
            status=status.HTTP_200_OK,
        )


class StudentViewSet(viewsets.ModelViewSet):
    queryset = Student.objects.all()
    serializer_class = StudentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return StudentDetailSerializer
        return StudentSerializer

    def get_queryset(self):
        user = self.request.user
        # 반 정보는 미리 한 번에 불러온다 (학생마다 반 조회 쿼리 방지)
        queryset = access.accessible_students(
            user, Student.objects.prefetch_related("classes", "classes__subject")
        )

        class_id = int_param(self.request, "class_id")
        if class_id:
            queryset = queryset.filter(classes__id=class_id)

        return queryset.distinct().order_by("id")

    def create(self, request, *args, **kwargs):
        if access.is_assistant(request.user):
            return _forbidden("조교는 학생을 생성할 수 없습니다.")
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if access.is_assistant(request.user):
            return _forbidden("조교는 학생을 수정할 수 없습니다.")
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if access.is_assistant(request.user):
            return _forbidden("조교는 학생을 수정할 수 없습니다.")
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if access.is_assistant(request.user):
            return _forbidden("조교는 학생을 삭제할 수 없습니다.")

        instance = self.get_object()
        if not access.can_delete_student(request.user, instance):
            return _forbidden(
                "다른 과목 반에도 다니는 학생은 삭제할 수 없습니다. 자신의 반에서 학생을 빼주세요."
            )

        with transaction.atomic():
            exams = Exam.objects.filter(attendance__student=instance)
            exam_count = exams.count()
            attendance_count = instance.attendance_set.count()
            exams.delete()
            instance.attendance_set.all().delete()
            instance.delete()

        if attendance_count:
            message = (
                f"학생과 함께 {attendance_count}개의 출석 기록, "
                f"{exam_count}개의 시험 기록이 성공적으로 삭제되었습니다."
            )
        else:
            message = "학생이 성공적으로 삭제되었습니다."
        return Response({"message": message}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def attendance_records(self, request, pk=None):
        student = self.get_object()
        attendances = access.accessible_attendances(
            request.user,
            student.attendance_set.select_related("student", "class_info").order_by("-date"),
        )
        serializer = AttendanceSerializer(attendances, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["get"])
    def exam_records(self, request, pk=None):
        student = self.get_object()
        exams = access.accessible_exams(
            request.user,
            Exam.objects.filter(attendance__student=student)
            .select_related("attendance__student")
            .order_by("-attendance__date"),
        )
        serializer = ExamSerializer(exams, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["get"])
    def supplementary_records(self, request, pk=None):
        # get_object() 가 이미 접근 가능한 학생인지 확인한다 (아니면 404)
        student = self.get_object()
        records = student.supplementary_records.all().order_by("-created_at")
        serializer = SupplementaryRecordSerializer(records, many=True)
        return Response(serializer.data)

    # ------------------------------------------------------------------
    # 엑셀 일괄 등록
    # ------------------------------------------------------------------
    @action(detail=False, methods=["get"], url_path="import-template")
    def import_template(self, request):
        """학생 등록 엑셀 양식 (수강반 드롭다운 = 이 사용자가 배정할 수 있는 반)."""
        if access.is_assistant(request.user):
            return _forbidden("조교는 학생을 등록할 수 없습니다.")
        content = student_import.build_template(request.user)
        response = HttpResponse(
            content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = (
            "attachment; filename=\"student_import_template.xlsx\"; "
            "filename*=UTF-8''%ED%95%99%EC%83%9D%EB%93%B1%EB%A1%9D_%EC%96%91%EC%8B%9D.xlsx"
        )
        response["Cache-Control"] = "no-store"
        return response

    @action(
        detail=False,
        methods=["post"],
        url_path="import",
        parser_classes=[MultiPartParser, FormParser],
    )
    def import_excel(self, request):
        """
        엑셀 업로드. commit 이 참이 아니면 미리보기만 돌려준다.
        commit=true 이면 오류/건너뜀 행을 빼고 저장한다 (파일을 다시 읽어 최신 상태로 판단).
        """
        if access.is_assistant(request.user):
            return _forbidden("조교는 학생을 등록할 수 없습니다.")

        try:
            results, summary = student_import.parse_workbook(request.FILES.get("file"), request.user)
        except student_import.ImportFileError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        commit = str(request.data.get("commit", "")).lower() in ("1", "true", "yes")
        payload = {"summary": summary, "rows": [r.as_dict() for r in results], "committed": False}
        if not commit:
            return Response(payload)

        if summary["create"] + summary["update"] == 0:
            return Response(
                {**payload, "detail": "등록할 학생이 없습니다."}, status=status.HTTP_400_BAD_REQUEST
            )
        try:
            saved = student_import.commit(results)
        except IntegrityError:
            return Response(
                {"detail": "그 사이 다른 사람이 같은 학생을 등록했습니다. 다시 업로드해 미리보기를 확인해주세요."},
                status=status.HTTP_409_CONFLICT,
            )
        payload.update(committed=True, saved=saved, rows=[r.as_dict() for r in results])
        return Response(payload, status=status.HTTP_201_CREATED)
