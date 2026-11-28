import shutil
import tempfile
from datetime import date, time

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from students.models import Attendance, Class, Exam, Student, Subject, User

TEST_CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
TEST_LOCK_DIR = tempfile.mkdtemp(prefix="comet-test-locks-")
STRONG_PASSWORD = "Comet-Science-2026!"


@override_settings(CACHES=TEST_CACHES, NOTIFICATION_LOCK_DIR=TEST_LOCK_DIR)
class BaseAPITestCase(TestCase):
    """
    공통 데이터
    - 과목: 화학(chem), 생명(bio)
    - 반: chem_class(화학), bio_class(생명), 퇴원(자동 생성)
    - 학생: s_both(화학+생명 반), s_bio(생명 반만), s_chem(화학 반만), s_none(반 없음)
    - 사용자: admin, teacher_chem, teacher_bio, assistant_chem
    """

    @classmethod
    def setUpTestData(cls):
        cls.chem = Subject.objects.create(name="화학")
        cls.bio = Subject.objects.create(name="생명과학")

        cls.chem_class = Class.objects.create(
            name="화학 심화반", subject=cls.chem, day_of_week="MONDAY", start_time=time(18, 0)
        )
        cls.bio_class = Class.objects.create(
            name="생명 기본반", subject=cls.bio, day_of_week="TUESDAY", start_time=time(18, 0)
        )
        cls.discharged = Class.objects.get_or_create(name="퇴원")[0]

        cls.admin = cls._user("admin1", User.Role.ADMIN)
        cls.teacher_chem = cls._user("t_chem", User.Role.TEACHER, [cls.chem])
        cls.teacher_bio = cls._user("t_bio", User.Role.TEACHER, [cls.bio])
        cls.assistant_chem = cls._user("a_chem", User.Role.ASSISTANT, [cls.chem])

        cls.s_both = Student.objects.create(name="둘다학생", parent_phone="010-1111-1111")
        cls.s_bio = Student.objects.create(name="생명학생", parent_phone="010-2222-2222")
        cls.s_chem = Student.objects.create(name="화학학생", parent_phone="010-3333-3333")
        cls.s_none = Student.objects.create(name="무소속학생", parent_phone="010-4444-4444")
        cls.chem_class.students.set([cls.s_both, cls.s_chem])
        cls.bio_class.students.set([cls.s_both, cls.s_bio])

        cls.day = date(2026, 3, 2)
        cls.att_chem = cls._attendance(cls.s_both, cls.chem_class)
        cls.att_bio = cls._attendance(cls.s_both, cls.bio_class)
        cls.att_bio_only = cls._attendance(cls.s_bio, cls.bio_class)
        cls.exam_chem = Exam.objects.create(
            attendance=cls.att_chem, name="1주차 복습", category="REVIEW", score=80, max_score=100
        )
        cls.exam_bio = Exam.objects.create(
            attendance=cls.att_bio, name="1주차 복습", category="REVIEW", score=70, max_score=100
        )

    @staticmethod
    def _user(username, role, subjects=()):
        user = User.objects.create_user(
            username=username, password=STRONG_PASSWORD, name=f"{username} 이름", role=role
        )
        user.subjects.set(subjects)
        return user

    @classmethod
    def _attendance(cls, student, class_obj, **extra):
        values = dict(
            student=student,
            class_info=class_obj,
            date=cls.day,
            class_type="REGULAR",
            content="수업 내용",
            homework_completion=100,
            homework_accuracy=90,
        )
        values.update(extra)
        return Attendance.objects.create(**values)

    def setUp(self):
        cache.clear()
        shutil.rmtree(TEST_LOCK_DIR, ignore_errors=True)
        self.client = APIClient()

    def login_as(self, user):
        self.client.force_login(user)
        return self.client
