from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from . import access
from .models import (
    Attendance,
    Class,
    Exam,
    NotificationLog,
    Student,
    Subject,
    SupplementaryRecord,
    User,
)


def _request_user(serializer):
    request = serializer.context.get("request")
    return getattr(request, "user", None) if request else None


def check_password_strength(password, user=None):
    """Django 기본 비밀번호 규칙(8자 이상, 흔한 비밀번호/숫자만/아이디와 비슷한 비밀번호 금지)."""
    try:
        validate_password(password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages))


class NotificationLogSerializer(serializers.ModelSerializer):
    sender_name = serializers.CharField(source="sender.name", read_only=True)
    student_name = serializers.CharField(source="student.name", read_only=True)
    type_display = serializers.CharField(source="get_type_display", read_only=True)

    class Meta:
        model = NotificationLog
        fields = [
            "id",
            "sender",
            "sender_name",
            "student",
            "student_name",
            "type",
            "type_display",
            "content",
            "status",
            "error_code",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class SubjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ["id", "name"]


class UserSerializer(serializers.ModelSerializer):
    subjects = SubjectSerializer(many=True, read_only=True)
    subject_ids = serializers.PrimaryKeyRelatedField(
        many=True, write_only=True, queryset=Subject.objects.all(), source="subjects"
    )

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "name",
            "role",
            "subjects",
            "subject_ids",
            "date_joined",
        ]
        read_only_fields = ["id", "date_joined"]


def _validate_person_name(value):
    if not value or not value.strip():
        raise serializers.ValidationError("이름은 필수 입력 항목입니다.")
    if len(value.strip()) < 2:
        raise serializers.ValidationError("이름은 최소 2자 이상이어야 합니다.")
    if len(value.strip()) > 50:
        raise serializers.ValidationError("이름은 최대 50자까지 입력 가능합니다.")
    return value.strip()


def _validate_role(value):
    if value not in User.Role.values:
        raise serializers.ValidationError("유효하지 않은 역할입니다.")
    return value


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    subjects = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Subject.objects.all(), required=False
    )

    class Meta:
        model = User
        fields = [
            "username",
            "password",
            "confirm_password",
            "name",
            "role",
            "subjects",
        ]

    def validate_username(self, value):
        """아이디 검증"""
        if not value or not value.strip():
            raise serializers.ValidationError("아이디는 필수 입력 항목입니다.")

        if len(value.strip()) < 2:
            raise serializers.ValidationError("아이디는 최소 2자 이상이어야 합니다.")

        if len(value.strip()) > 30:
            raise serializers.ValidationError("아이디는 최대 30자까지 입력 가능합니다.")

        if User.objects.filter(username=value.strip()).exists():
            raise serializers.ValidationError("이미 사용 중인 아이디입니다.")

        return value.strip()

    def validate_password(self, value):
        if not value:
            raise serializers.ValidationError("비밀번호는 필수 입력 항목입니다.")
        return value

    def validate_name(self, value):
        return _validate_person_name(value)

    def validate_role(self, value):
        return _validate_role(value)

    def validate(self, attrs):
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError("비밀번호가 일치하지 않습니다.")
        candidate = User(username=attrs.get("username", ""), name=attrs.get("name", ""))
        try:
            check_password_strength(attrs["password"], user=candidate)
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"password": exc.detail})
        return attrs

    def create(self, validated_data):
        validated_data.pop("confirm_password")
        subjects = validated_data.pop("subjects", [])
        user = User.objects.create_user(**validated_data)
        user.subjects.set(subjects)
        return user


class UserUpdateSerializer(serializers.ModelSerializer):
    subjects = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Subject.objects.all(), required=False
    )

    class Meta:
        model = User
        fields = ["name", "role", "subjects"]

    def validate_name(self, value):
        return _validate_person_name(value)

    def validate_role(self, value):
        return _validate_role(value)


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """관리자가 아닌 사용자가 자기 프로필에서 바꿀 수 있는 항목(이름만)."""

    class Meta:
        model = User
        fields = ["name"]

    def validate_name(self, value):
        return _validate_person_name(value)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField()

    def validate(self, attrs):
        username = attrs.get("username")
        password = attrs.get("password")

        if username and password:
            user = authenticate(
                request=self.context.get("request"), username=username, password=password
            )
            if not user:
                raise serializers.ValidationError(
                    "아이디 또는 비밀번호가 올바르지 않습니다."
                )
            attrs["user"] = user
        else:
            raise serializers.ValidationError("아이디와 비밀번호를 입력해주세요.")

        return attrs


class ClassSerializer(serializers.ModelSerializer):
    student_count = serializers.SerializerMethodField()
    students = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Student.objects.all(), required=False
    )
    # Read-only field for display
    subject_detail = SubjectSerializer(source="subject", read_only=True)
    # Field for writing (inputting ID)
    subject = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(), required=False, allow_null=True
    )

    class Meta:
        model = Class
        fields = [
            "id",
            "name",
            "subject",
            "subject_detail",
            "start_time",
            "day_of_week",
            "student_count",
            "students",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_student_count(self, obj):
        # 목록 조회 시 뷰에서 annotate 한 값 사용 (반마다 COUNT 쿼리 방지)
        annotated = getattr(obj, "num_students", None)
        if annotated is not None:
            return annotated
        return obj.students.count()

    def validate_name(self, value):
        """반 이름 검증"""
        if not value or not value.strip():
            raise serializers.ValidationError("반 이름은 필수 입력 항목입니다.")

        if len(value.strip()) < 2:
            raise serializers.ValidationError("반 이름은 최소 2자 이상이어야 합니다.")

        if len(value.strip()) > 100:
            raise serializers.ValidationError(
                "반 이름은 최대 100자까지 입력 가능합니다."
            )

        return value.strip()

    def validate_subject(self, value):
        """과목 검증"""
        # "퇴원" 반일 경우 null 허용
        if self.initial_data.get("name") == access.DISCHARGED_CLASS_NAME:
            return value

        if value is None:
            raise serializers.ValidationError("과목은 필수 입력 항목입니다.")
        return value

    def validate_day_of_week(self, value):
        """요일 검증"""
        if self.initial_data.get("name") == access.DISCHARGED_CLASS_NAME:
            return value

        if value not in Class.DayOfWeek.values:
            raise serializers.ValidationError("유효하지 않은 요일입니다.")
        return value

    def validate_start_time(self, value):
        """시작 시간 검증"""
        if self.initial_data.get("name") == access.DISCHARGED_CLASS_NAME:
            return value

        if not value:
            raise serializers.ValidationError("시작 시간은 필수 입력 항목입니다.")
        return value

    def validate_students(self, value):
        """선생님은 자신이 볼 수 있는 학생만 반에 새로 넣을 수 있다."""
        user = _request_user(self)
        if user is None or not access.is_subject_scoped(user):
            return value
        existing = set(self.instance.students.values_list("id", flat=True)) if self.instance else set()
        added = {s.id for s in value} - existing
        if added:
            allowed = set(
                access.accessible_students(user).filter(id__in=added).values_list("id", flat=True)
            )
            if added - allowed:
                raise serializers.ValidationError("접근 권한이 없는 학생이 포함되어 있습니다.")
        return value

    def validate(self, attrs):
        """전체 데이터 검증"""
        name = attrs.get("name")
        subject = attrs.get("subject")
        day_of_week = attrs.get("day_of_week")
        start_time = attrs.get("start_time")

        if name == access.DISCHARGED_CLASS_NAME:
            # "퇴원" 반은 중복 검사 생략 (이미 create 뷰에서 처리함)
            return attrs

        # subject 를 아예 빼고 보내도 과목 없는 반이 만들어지지 않게 (최종 값 기준으로 검사)
        instance = getattr(self, "instance", None)
        final_name = name if name is not None else getattr(instance, "name", None)
        final_subject = attrs["subject"] if "subject" in attrs else getattr(instance, "subject", None)
        if final_name != access.DISCHARGED_CLASS_NAME and final_subject is None:
            raise serializers.ValidationError({"subject": "과목은 필수 입력 항목입니다."})

        # 같은 과목, 같은 요일, 같은 시간에 중복된 반이 있는지 확인
        if all([name, subject, day_of_week, start_time]):
            instance = getattr(self, "instance", None)
            queryset = Class.objects.filter(
                subject=subject, day_of_week=day_of_week, start_time=start_time
            )

            if instance:
                queryset = queryset.exclude(id=instance.id)

            if queryset.exists():
                raise serializers.ValidationError(
                    "같은 과목, 같은 요일, 같은 시간에 이미 반이 존재합니다."
                )

        return attrs


def _mask_student_phones(ret, user):
    """조교(ASSISTANT)에게는 전화번호를 가려서 보낸다 (개인정보 보호)."""
    if user is not None and access.is_assistant(user):
        if "parent_phone" in ret:
            ret["parent_phone"] = access.mask_phone(ret["parent_phone"])
        if ret.get("student_phone"):
            ret["student_phone"] = access.mask_phone(ret["student_phone"])
    return ret


class StudentSerializer(serializers.ModelSerializer):
    classes = serializers.PrimaryKeyRelatedField(
        many=True, queryset=Class.objects.all(), required=False
    )

    class Meta:
        model = Student
        fields = [
            "id",
            "name",
            "classes",
            "parent_phone",
            "student_phone",
            "school",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def to_representation(self, instance):
        ret = super().to_representation(instance)
        user = _request_user(self)
        _mask_student_phones(ret, user)

        # 선생님이나 조교인 경우 접근 가능한 반만 보여준다.
        # (subject_ids 는 요청당 한 번만 조회, 반 목록은 뷰에서 prefetch)
        if user is not None and access.is_subject_scoped(user):
            ret["classes"] = [
                c.id for c in instance.classes.all() if access.can_access_class(user, c)
            ]
        return ret

    def validate_classes(self, value):
        """선생님/조교는 자기 과목 반(또는 퇴원 반)에만 학생을 넣을 수 있다."""
        user = _request_user(self)
        if user is not None and access.is_subject_scoped(user):
            denied = [c for c in value if not access.can_access_class(user, c)]
            if denied:
                raise serializers.ValidationError("자신의 과목 반에만 학생을 배정할 수 있습니다.")
        return value

    def update(self, instance, validated_data):
        # 화면에는 내 과목 반만 보이므로, 그대로 저장하면 다른 과목 반 소속이 지워진다.
        # → 내가 볼 수 없는 기존 반은 유지한 채로 합쳐서 저장.
        classes = validated_data.get("classes")
        user = _request_user(self)
        if classes is not None and user is not None:
            hidden_ids = access.inaccessible_class_ids(user, instance)
            if hidden_ids:
                validated_data["classes"] = list(classes) + list(
                    Class.objects.filter(id__in=hidden_ids)
                )
        return super().update(instance, validated_data)

    def validate_name(self, value):
        """학생 이름 검증"""
        if not value or not value.strip():
            raise serializers.ValidationError("학생 이름은 필수 입력 항목입니다.")

        if len(value.strip()) < 2:
            raise serializers.ValidationError("학생 이름은 최소 2자 이상이어야 합니다.")

        if len(value.strip()) > 100:
            raise serializers.ValidationError(
                "학생 이름은 최대 100자까지 입력 가능합니다."
            )

        return value.strip()

    @staticmethod
    def _normalize_phone(value):
        digits = "".join(filter(str.isdigit, value))
        if not digits.startswith("010") or len(digits) != 11:
            raise serializers.ValidationError(
                "올바른 휴대전화 번호 형식이 아닙니다. (예: 010-0000-0000)"
            )
        return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"

    def validate_parent_phone(self, value):
        """부모님 전화번호 검증"""
        if not value or not value.strip():
            raise serializers.ValidationError("부모님 전화번호는 필수 입력 항목입니다.")
        return self._normalize_phone(value)

    def validate_student_phone(self, value):
        """학생 전화번호 검증 (선택사항)"""
        if not value or not value.strip():
            return ""
        return self._normalize_phone(value)

    def validate(self, attrs):
        """전체 데이터 검증 (중복 등록 방지)"""
        name = attrs.get("name")
        parent_phone = attrs.get("parent_phone")

        if name and parent_phone:
            instance = getattr(self, "instance", None)
            queryset = Student.objects.filter(name=name, parent_phone=parent_phone)

            if instance:
                queryset = queryset.exclude(id=instance.id)

            if queryset.exists():
                raise serializers.ValidationError(
                    "이미 동일한 이름과 학부모 전화번호로 등록된 학생이 존재합니다."
                )

        return attrs


class AttendanceSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.name", read_only=True)
    class_info_name = serializers.CharField(
        source="class_info.name", read_only=True, allow_null=True
    )
    class_type_display = serializers.SerializerMethodField()

    class Meta:
        model = Attendance
        fields = [
            "id",
            "student",
            "student_name",
            "class_info",
            "class_info_name",
            "date",
            "class_type",
            "class_type_display",
            "content",
            "is_late",
            "homework_completion",
            "homework_accuracy",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_class_type_display(self, obj):
        return obj.get_class_type_display()

    def validate(self, attrs):
        """선생님/조교: 반은 필수이고 자기 과목(또는 퇴원) 반이어야 하며, 학생도 접근 가능한 학생이어야 한다."""
        user = _request_user(self)
        if user is None or not access.is_subject_scoped(user):
            return attrs

        instance = getattr(self, "instance", None)
        class_info = attrs["class_info"] if "class_info" in attrs else getattr(instance, "class_info", None)
        student = attrs["student"] if "student" in attrs else getattr(instance, "student", None)

        if class_info is None:
            raise serializers.ValidationError({"class_info": "반을 선택해주세요."})
        if not access.can_access_class(user, class_info):
            raise serializers.ValidationError(
                {"class_info": "자신의 과목의 반에 대한 출석 기록만 작성할 수 있습니다."}
            )
        if student is not None and not access.can_access_student(user, student):
            raise serializers.ValidationError({"student": "접근 권한이 없는 학생입니다."})
        return attrs


class SupplementaryRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplementaryRecord
        fields = ["id", "student", "date_info", "content", "created_at"]
        read_only_fields = ["id", "created_at"]


class ExamSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(
        source="attendance.student.name", read_only=True
    )
    exam_date = serializers.DateField(source="attendance.date", read_only=True)
    category_display = serializers.CharField(
        source="get_category_display", read_only=True
    )
    class_info = serializers.IntegerField(
        source="attendance.class_info_id", read_only=True, allow_null=True
    )

    class Meta:
        model = Exam
        fields = [
            "id",
            "attendance",
            "student_name",
            "exam_date",
            "name",
            "category",
            "category_display",
            "score",
            "max_score",
            "grade",
            "comment",
            "is_unsubmitted",
            "class_info",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_attendance(self, value):
        user = _request_user(self)
        if user is not None and access.is_subject_scoped(user):
            if not access.can_access_attendance(user, value):
                raise serializers.ValidationError(
                    "자신의 과목의 학생의 시험 기록만 작성할 수 있습니다."
                )
        return value

    def validate(self, data):
        # 부분 수정(PATCH)일 때는 기존 값과 합쳐서 검사한다
        # (예전에는 PATCH 로 점수만 바꿔도 모델 검사에서 500 오류가 날 수 있었음)
        instance = getattr(self, "instance", None)

        def current(field, default=None):
            if field in data:
                return data[field]
            if instance is not None:
                return getattr(instance, field)
            return default

        category = current("category", Exam.Category.REVIEW)
        score = current("score")
        max_score = current("max_score")
        grade = current("grade")

        if category in [Exam.Category.REVIEW, Exam.Category.SCHOOL]:
            if score is None or max_score is None:
                raise serializers.ValidationError(
                    "복습/학교기출 테스트에는 점수와 만점이 모두 필요합니다."
                )
            if grade is not None:
                raise serializers.ValidationError(
                    "점수 기반 시험에는 등급을 입력할 수 없습니다."
                )
            if score > max_score:
                raise serializers.ValidationError("점수는 만점을 초과할 수 없습니다.")

        elif category in [Exam.Category.ESSAY, Exam.Category.ORAL]:
            if grade is None:
                raise serializers.ValidationError(
                    "서술/구술 테스트에는 등급이 필요합니다."
                )
            if ("score" in data and score is not None) or (
                "max_score" in data and max_score is not None
            ):
                raise serializers.ValidationError(
                    "등급 기반 시험에는 점수나 만점을 입력할 수 없습니다."
                )
            # Clear score and max_score for grade-based exams
            data["score"] = None
            data["max_score"] = None

        elif category == Exam.Category.MOCK:
            if score is None:
                raise serializers.ValidationError("모의고사에는 점수가 필요합니다.")
            if grade is not None:
                raise serializers.ValidationError(
                    "모의고사에는 등급을 입력할 수 없습니다."
                )
            if not max_score:
                data["max_score"] = max_score = 50
            if score > max_score:
                raise serializers.ValidationError("점수는 만점을 초과할 수 없습니다.")

        return data


class ClassForStudentDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = Class
        fields = ("id", "name", "subject", "day_of_week", "start_time")


class StudentDetailSerializer(StudentSerializer):
    classes = ClassForStudentDetailSerializer(many=True, read_only=True)
    attendance_records = serializers.SerializerMethodField()
    exam_records = serializers.SerializerMethodField()

    class Meta(StudentSerializer.Meta):
        fields = StudentSerializer.Meta.fields + ["attendance_records", "exam_records"]

    def get_attendance_records(self, obj):
        user = _request_user(self)
        attendances = obj.attendance_set.select_related("student", "class_info").order_by("-date")
        if user is not None:
            attendances = access.accessible_attendances(user, attendances)
        return AttendanceSerializer(attendances, many=True, context=self.context).data

    def get_exam_records(self, obj):
        user = _request_user(self)
        exams = (
            Exam.objects.filter(attendance__student=obj)
            .select_related("attendance__student")
            .order_by("-attendance__date")
        )
        if user is not None:
            exams = access.accessible_exams(user, exams)
        return ExamSerializer(exams, many=True, context=self.context).data

    def to_representation(self, instance):
        # StudentSerializer 의 classes(ID 목록) 처리 대신 반 상세 정보로 내려준다.
        ret = super(StudentSerializer, self).to_representation(instance)
        user = _request_user(self)
        _mask_student_phones(ret, user)

        classes = instance.classes.all()
        if user is not None and access.is_subject_scoped(user):
            classes = [c for c in classes if access.can_access_class(user, c)]
        ret["classes"] = ClassForStudentDetailSerializer(classes, many=True).data
        return ret
