"""
역할별 데이터 접근 범위를 한 곳에 모은 모듈.

규칙 (기존 동작 유지):
- ADMIN(또는 TEACHER/ASSISTANT 가 아닌 사용자): 모든 데이터
- TEACHER / ASSISTANT: 자기 과목 반 + "퇴원" 반의 데이터
  - 학생은 위 반에 속했거나, 아직 어느 반에도 속하지 않은 학생까지
  - 출석/시험은 반(class_info)이 위 반인 기록만 (반이 비어 있는 기록은 관리자만)

새 기능을 붙일 때도 뷰에서 직접 Q(...) 를 만들지 말고 여기 함수를 쓰면
권한 규칙이 화면마다 달라지는 문제를 막을 수 있다.
"""

from django.db.models import Q

from .models import Attendance, Class, Exam, NotificationLog, Student, User

DISCHARGED_CLASS_NAME = "퇴원"


# ---------------------------------------------------------------------------
# 역할 판별
# ---------------------------------------------------------------------------


def is_admin(user) -> bool:
    return bool(user and (user.is_superuser or user.role == User.Role.ADMIN))


def is_teacher(user) -> bool:
    return bool(user and user.role == User.Role.TEACHER)


def is_assistant(user) -> bool:
    return bool(user and user.role == User.Role.ASSISTANT)


def is_subject_scoped(user) -> bool:
    """과목 단위로 데이터가 제한되는 사용자(선생님/조교)인가."""
    return user.role in (User.Role.TEACHER, User.Role.ASSISTANT)


def subject_ids(user) -> frozenset:
    """사용자의 과목 ID 집합. 요청 하나 안에서는 한 번만 조회하도록 user 객체에 캐시."""
    cached = getattr(user, "_access_subject_ids", None)
    if cached is None:
        cached = frozenset(user.subjects.values_list("id", flat=True))
        try:
            user._access_subject_ids = cached
        except AttributeError:  # pragma: no cover - 일부 래퍼 객체
            pass
    return cached


# ---------------------------------------------------------------------------
# 반
# ---------------------------------------------------------------------------


def class_q(user, prefix: str = "") -> Q:
    """`prefix` 는 Class 까지의 경로. 예: "class_info__", "attendance__class_info__"."""
    return Q(**{f"{prefix}subject_id__in": subject_ids(user)}) | Q(
        **{f"{prefix}name": DISCHARGED_CLASS_NAME}
    )


def accessible_classes(user, queryset=None):
    queryset = Class.objects.all() if queryset is None else queryset
    if not is_subject_scoped(user):
        return queryset
    return queryset.filter(class_q(user))


def can_access_class(user, class_obj) -> bool:
    if class_obj is None:
        return not is_subject_scoped(user)
    if not is_subject_scoped(user):
        return True
    return (
        class_obj.name == DISCHARGED_CLASS_NAME
        or class_obj.subject_id in subject_ids(user)
    )


def can_manage_class(user, class_obj) -> bool:
    """반 생성/수정/삭제 권한 (조교는 불가)."""
    if is_assistant(user):
        return False
    return can_access_class(user, class_obj)


# ---------------------------------------------------------------------------
# 학생
# ---------------------------------------------------------------------------


def student_q(user, prefix: str = "") -> Q:
    return (
        Q(**{f"{prefix}classes__subject_id__in": subject_ids(user)})
        | Q(**{f"{prefix}classes__name": DISCHARGED_CLASS_NAME})
        | Q(**{f"{prefix}classes__isnull": True})
    )


def accessible_students(user, queryset=None):
    queryset = Student.objects.all() if queryset is None else queryset
    if not is_subject_scoped(user):
        return queryset
    return queryset.filter(student_q(user)).distinct()


def can_access_student(user, student) -> bool:
    if not is_subject_scoped(user):
        return True
    return accessible_students(user).filter(pk=student.pk).exists()


def inaccessible_class_ids(user, student) -> set:
    """학생이 속한 반 중 이 사용자가 볼 수 없는(다른 과목) 반 ID."""
    if not is_subject_scoped(user):
        return set()
    return {c.id for c in student.classes.all() if not can_access_class(user, c)}


def can_delete_student(user, student) -> bool:
    """
    학생 삭제는 출석/시험 기록까지 지우므로,
    선생님은 다른 과목 반에도 다니는 학생을 삭제할 수 없다(자기 반에서 빼기만 가능).
    """
    if is_assistant(user):
        return False
    if not is_subject_scoped(user):
        return True
    if not can_access_student(user, student) or inaccessible_class_ids(user, student):
        return False
    # 지금은 퇴원/무소속이어도 예전에 다른 과목 반에서 쌓인 출석 기록이 있으면,
    # 삭제하면 그 기록까지 지워지므로 관리자만 삭제할 수 있다.
    return not (
        Attendance.objects.filter(student=student)
        .exclude(id__in=accessible_attendances(user).values("id"))
        .exists()
    )


# ---------------------------------------------------------------------------
# 출석 / 시험
# ---------------------------------------------------------------------------


def accessible_attendances(user, queryset=None):
    queryset = Attendance.objects.all() if queryset is None else queryset
    if not is_subject_scoped(user):
        return queryset
    return queryset.filter(class_q(user, "class_info__"))


def can_access_attendance(user, attendance) -> bool:
    return can_access_class(user, attendance.class_info)


def accessible_exams(user, queryset=None):
    queryset = Exam.objects.all() if queryset is None else queryset
    if not is_subject_scoped(user):
        return queryset
    return queryset.filter(class_q(user, "attendance__class_info__"))


# ---------------------------------------------------------------------------
# 알림톡 발송 이력
# ---------------------------------------------------------------------------


def accessible_notification_logs(user, queryset=None):
    queryset = NotificationLog.objects.all() if queryset is None else queryset
    if is_admin(user) or not is_subject_scoped(user):
        return queryset
    if is_teacher(user):
        # 자기가 보낸 기록 + 자기 과목(또는 퇴원/반 없음) 학생에게 간 기록
        return queryset.filter(
            Q(sender=user) | Q(student__in=accessible_students(user).values("pk"))
        ).distinct()
    return queryset.filter(sender=user)


# ---------------------------------------------------------------------------
# 사용자 관리
# ---------------------------------------------------------------------------


def can_manage_user(actor, target) -> bool:
    """
    회원 정보(이름·과목) 수정 권한.
    선생님: 과목이 없거나 자기 과목과 겹치는 조교만 (과목 변경은 자기 과목 범위만 — 뷰에서 검사).
    """
    if is_admin(actor):
        return True
    if is_teacher(actor) and target.role == User.Role.ASSISTANT:
        target_subjects = set(target.subjects.values_list("id", flat=True))
        return not target_subjects or bool(target_subjects & subject_ids(actor))
    return False


def can_take_over_user(actor, target) -> bool:
    """
    비밀번호 초기화·계정 삭제 권한.
    비밀번호를 바꾸면 그 계정으로 로그인할 수 있으므로, 선생님은 조교의 과목이
    모두 자기 과목 안에 있을 때만 허용한다 (다른 과목 데이터에 접근하는 길을 막음).
    """
    if is_admin(actor):
        return True
    if is_teacher(actor) and target.role == User.Role.ASSISTANT:
        return set(target.subjects.values_list("id", flat=True)) <= subject_ids(actor)
    return False


def mask_phone(value):
    return "010-****-****" if value else value
