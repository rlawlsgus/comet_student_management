from django.core.exceptions import ValidationError
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _


class Subject(models.Model):
    name = models.CharField(max_length=50, unique=True, verbose_name="과목명")

    class Meta:
        verbose_name = "과목"
        verbose_name_plural = "과목"

    def __str__(self):
        return self.name


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", _("관리자")
        TEACHER = "TEACHER", _("선생님")
        ASSISTANT = "ASSISTANT", _("조교")

    name = models.CharField(max_length=100, verbose_name="이름", default="")
    role = models.CharField(max_length=10, choices=Role.choices, verbose_name="권한")
    subjects = models.ManyToManyField(
        Subject, related_name="users", blank=True, verbose_name="권한 과목"
    )

    class Meta:
        verbose_name = "사용자"
        verbose_name_plural = "사용자"

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"


class Class(models.Model):
    class DayOfWeek(models.TextChoices):
        MONDAY = "MONDAY", _("월요일")
        TUESDAY = "TUESDAY", _("화요일")
        WEDNESDAY = "WEDNESDAY", _("수요일")
        THURSDAY = "THURSDAY", _("목요일")
        FRIDAY = "FRIDAY", _("금요일")
        SATURDAY = "SATURDAY", _("토요일")
        SUNDAY = "SUNDAY", _("일요일")

    name = models.CharField(max_length=100, verbose_name="반이름")
    subject = models.ForeignKey(
        Subject,
        on_delete=models.PROTECT,
        verbose_name="과목",
        null=True,
        blank=True,
    )
    start_time = models.TimeField(verbose_name="수업 시작시간", null=True, blank=True)
    day_of_week = models.CharField(
        max_length=10,
        choices=DayOfWeek.choices,
        verbose_name="요일",
        null=True,
        blank=True,
    )
    students = models.ManyToManyField(
        "Student", related_name="classes", blank=True, verbose_name="학생들"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="생성일")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="수정일")

    class Meta:
        verbose_name = "반"
        verbose_name_plural = "반"

    def __str__(self):
        subject_name = self.subject.name if self.subject else "과목없음"
        return f"{self.name} ({subject_name})"


class Student(models.Model):
    name = models.CharField(max_length=100, verbose_name="이름")
    parent_phone = models.CharField(max_length=15, verbose_name="부모님 전화번호")
    student_phone = models.CharField(
        max_length=15, null=True, blank=True, verbose_name="학생 전화번호"
    )
    school = models.CharField(
        max_length=100, null=True, blank=True, verbose_name="학교"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="생성일")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="수정일")

    class Meta:
        verbose_name = "학생"
        verbose_name_plural = "학생"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "parent_phone"], name="unique_student_parent_phone"
            )
        ]

    def __str__(self):
        return self.name


class Attendance(models.Model):
    class ClassType(models.TextChoices):
        REGULAR = "REGULAR", _("정규")
        MAKEUP = "MAKEUP", _("대체")
        EXTRA = "EXTRA", _("보강")
        ADDITIONAL = "ADDITIONAL", _("추가")

    student = models.ForeignKey(Student, on_delete=models.CASCADE, verbose_name="학생")
    class_info = models.ForeignKey(
        Class, on_delete=models.CASCADE, verbose_name="반", null=True
    )
    date = models.DateField(verbose_name="출석일")
    class_type = models.CharField(
        max_length=10, choices=ClassType.choices, verbose_name="수업종류"
    )
    content = models.TextField(verbose_name="수업내용")
    is_late = models.BooleanField(default=False, verbose_name="지각여부")
    homework_completion = models.PositiveIntegerField(verbose_name="숙제이행도")
    homework_accuracy = models.PositiveIntegerField(verbose_name="숙제정답률")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="생성일")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="수정일")

    class Meta:
        verbose_name = "출석"
        verbose_name_plural = "출석"

    def __str__(self):
        return f"{self.student.name} - {self.date} ({self.get_class_type_display()})"


class Exam(models.Model):
    class Category(models.TextChoices):
        REVIEW = "REVIEW", _("복습테스트")
        ESSAY = "ESSAY", _("서술테스트")
        ORAL = "ORAL", _("구술테스트")
        MOCK = "MOCK", _("모의고사")
        SCHOOL = "SCHOOL", _("학교기출")

    class Grade(models.TextChoices):
        A_PLUS = "A+", "A+"
        A = "A", "A"
        A_MINUS = "A-", "A-"
        B_PLUS = "B+", "B+"
        B = "B", "B"
        B_MINUS = "B-", "B-"
        C_PLUS = "C+", "C+"
        C = "C", "C"
        C_MINUS = "C-", "C-"
        D = "D", "D"
        F = "F", "F"

    attendance = models.ForeignKey(
        Attendance, on_delete=models.CASCADE, verbose_name="출석"
    )
    name = models.CharField(max_length=100, verbose_name="시험이름")
    category = models.CharField(
        max_length=10,
        choices=Category.choices,
        default=Category.REVIEW,
        verbose_name="시험종류",
    )
    score = models.FloatField(null=True, blank=True, verbose_name="점수")
    max_score = models.FloatField(null=True, blank=True, verbose_name="만점")
    grade = models.CharField(
        max_length=2, choices=Grade.choices, null=True, blank=True, verbose_name="등급"
    )
    comment = models.TextField(null=True, blank=True, verbose_name="코멘트")
    is_unsubmitted = models.BooleanField(default=False, verbose_name="미제출 여부")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="생성일")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="수정일")

    class Meta:
        verbose_name = "시험"
        verbose_name_plural = "시험"

    def __str__(self):
        return f"{self.attendance.student.name} - {self.name} ({self.score}점)"

    def clean(self):
        super().clean()
        if self.category in [self.Category.REVIEW, self.Category.SCHOOL]:
            if self.score is None or self.max_score is None:
                raise ValidationError("점수와 만점은 필수입니다.")
            if self.grade is not None:
                raise ValidationError("점수 기반 시험에는 등급을 입력할 수 없습니다.")
        elif self.category in [self.Category.ESSAY, self.Category.ORAL]:
            if self.grade is None:
                raise ValidationError("등급은 필수입니다.")
            if self.score is not None or self.max_score is not None:
                raise ValidationError("등급 기반 시험에는 점수나 만점을 입력할 수 없습니다.")
        elif self.category == self.Category.MOCK:
            if self.score is None:
                raise ValidationError("점수는 필수입니다.")
            if self.max_score is None:
                self.max_score = 50
            if self.grade is not None:
                raise ValidationError("모의고사에는 등급을 입력할 수 없습니다.")

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class SupplementaryRecord(models.Model):
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, verbose_name="학생", related_name="supplementary_records"
    )
    date_info = models.CharField(max_length=100, verbose_name="보강 일시")
    content = models.TextField(verbose_name="보강 내용")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="발송 일시")

    class Meta:
        verbose_name = "보강 안내 기록"
        verbose_name_plural = "보강 안내 기록"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.student.name} - {self.date_info}"


class NotificationLog(models.Model):
    class Type(models.TextChoices):
        REPORT = "REPORT", "정규 보고서"
        SUPPLEMENTARY = "SUPPLEMENTARY", "보강 안내"

    sender = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, verbose_name="발송자", related_name="sent_notifications"
    )
    student = models.ForeignKey(
        Student, on_delete=models.CASCADE, verbose_name="학생", related_name="notification_logs"
    )
    type = models.CharField(
        max_length=20, choices=Type.choices, verbose_name="알림 종류"
    )
    content = models.TextField(verbose_name="전송 내용")
    status = models.CharField(max_length=20, default="SUCCESS", verbose_name="상태")
    error_code = models.CharField(max_length=10, null=True, blank=True, verbose_name="에러 코드")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="발송 일시")

    class Meta:
        verbose_name = "알림톡 발송 기록"
        verbose_name_plural = "알림톡 발송 기록"
        ordering = ["-created_at"]

    def __str__(self):
        sender_name = self.sender.name if self.sender else "Unknown"
        return f"{sender_name} -> {self.student.name} ({self.created_at})"
