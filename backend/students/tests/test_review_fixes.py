"""전체 검토에서 나온 문제들이 다시 생기지 않는지 확인."""

import time
from unittest import mock

from django.test import override_settings

from students import security
from students.models import Attendance, Class, Exam, Student

from .base import STRONG_PASSWORD, BaseAPITestCase


class StudentDeleteHistoryTests(BaseAPITestCase):
    """#1 퇴원/무소속 학생이라도 다른 과목 기록이 있으면 선생님은 삭제할 수 없다."""

    def test_discharged_student_with_other_subject_history(self):
        self.s_both.classes.set([self.discharged])
        client = self.login_as(self.teacher_bio)
        res = client.delete(f"/api/students/{self.s_both.id}/")
        self.assertEqual(res.status_code, 403)
        self.assertTrue(Exam.objects.filter(id=self.exam_chem.id).exists())

    def test_discharged_student_with_only_own_history_can_be_deleted(self):
        self.s_bio.classes.set([self.discharged])
        client = self.login_as(self.teacher_bio)
        self.assertEqual(client.delete(f"/api/students/{self.s_bio.id}/").status_code, 200)

    def test_admin_can_still_delete(self):
        self.s_both.classes.set([self.discharged])
        client = self.login_as(self.admin)
        self.assertEqual(client.delete(f"/api/students/{self.s_both.id}/").status_code, 200)


class AssistantTakeoverTests(BaseAPITestCase):
    """#2 선생님이 다른 과목 조교의 비밀번호를 바꾸거나 삭제할 수 없다."""

    def setUp(self):
        super().setUp()
        self.assistant_bio = self._user("a_bio", "ASSISTANT", [self.bio])

    def test_cannot_reset_other_subject_assistant_password(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/users/{self.assistant_bio.id}/", {"password": "Another-Strong-Pw-77"}, format="json"
        )
        self.assertEqual(res.status_code, 403)
        self.assistant_bio.refresh_from_db()
        self.assertTrue(self.assistant_bio.check_password(STRONG_PASSWORD))
        self.assertEqual(client.patch(f"/api/users/{self.assistant_bio.id}/", {"name": "바꿈"}, format="json").status_code, 403)
        self.assertEqual(client.delete(f"/api/users/{self.assistant_bio.id}/").status_code, 403)

    def test_shared_assistant_password_admin_only(self):
        self.assistant_chem.subjects.add(self.bio)
        client = self.login_as(self.teacher_chem)
        url = f"/api/users/{self.assistant_chem.id}/"
        self.assertEqual(client.patch(url, {"new_password": "Another-Strong-Pw-77"}, format="json").status_code, 403)
        self.assertEqual(client.delete(url).status_code, 403)
        # 이름 수정은 가능 (자기 과목과 겹치는 조교)
        self.assertEqual(client.patch(url, {"name": "새이름"}, format="json").status_code, 200)

    def test_own_assistant_password_ok(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/users/{self.assistant_chem.id}/", {"new_password": "Another-Strong-Pw-77"}, format="json"
        )
        self.assertEqual(res.status_code, 200)


class ClassRuleTests(BaseAPITestCase):
    def test_cannot_rename_class_to_discharged(self):
        """#3"""
        client = self.login_as(self.teacher_chem)
        res = client.patch(f"/api/classes/{self.chem_class.id}/", {"name": "퇴원"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Class.objects.filter(name="퇴원").count(), 1)

    def test_class_without_subject_rejected(self):
        """#8"""
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/classes/", {"name": "과목없는반", "day_of_week": "MONDAY", "start_time": "10:00"}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Class.objects.filter(name="과목없는반").exists())

    def test_partial_update_keeps_existing_subject(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(f"/api/classes/{self.chem_class.id}/", {"name": "이름만바꿈"}, format="json")
        self.assertEqual(res.status_code, 200, res.content)


@mock.patch("students.services.alimtalk.requests.post")
class GatewayTimeoutTests(BaseAPITestCase):
    """#4 비즈엠이 504 를 주면 다시 보내지 않는다 (이미 갔을 수 있음)."""

    def test_504_not_retried(self, post):
        from students.services.alimtalk import AlimtalkService

        post.return_value = mock.Mock(status_code=504)
        payload = AlimtalkService().make_payload("010-1234-5678", "TPL", "x")
        [code] = AlimtalkService().send_payloads([payload])
        self.assertEqual(code, "UNKNOWN")
        self.assertEqual(post.call_count, 1)


class LoginWindowTests(BaseAPITestCase):
    """#5 로그인 차단은 첫 실패부터 정해진 시간이 지나면 풀린다 (실패할 때마다 늘어나지 않음)."""

    @override_settings(LOGIN_FAILURE_LIMIT=2, LOGIN_FAILURE_WINDOW_SECONDS=60)
    def test_block_expires_from_first_failure(self):
        request = mock.Mock(META={"REMOTE_ADDR": "1.2.3.4"})
        now = time.time()
        with mock.patch("students.security.time.time", return_value=now):
            security.register_login_failure(request)
        with mock.patch("students.security.time.time", return_value=now + 50):
            security.register_login_failure(request)
            self.assertTrue(security.is_login_blocked(request))
        with mock.patch("students.security.time.time", return_value=now + 61):
            self.assertFalse(security.is_login_blocked(request))

    def test_file_cache_settings(self):
        from django.conf import settings as dj_settings

        # 운영 설정(파일 캐시)은 항목 수 제한이 넉넉해야 한다
        from config import settings as project_settings

        self.assertGreaterEqual(project_settings.CACHES["default"]["OPTIONS"]["MAX_ENTRIES"], 10000)
        self.assertTrue(dj_settings.NOTIFICATION_LOCK_DIR)


class LockFileTests(BaseAPITestCase):
    def test_lock_is_exclusive_and_released(self):
        from students.services import notification_dedup as dedup

        self.assertTrue(dedup.acquire(1, "REPORT", "fp"))
        self.assertFalse(dedup.acquire(1, "REPORT", "fp"))
        dedup.release(1, "REPORT", "fp")
        self.assertTrue(dedup.acquire(1, "REPORT", "fp"))

    def test_stale_lock_is_ignored(self):
        from students.services import notification_dedup as dedup

        self.assertTrue(dedup.acquire(2, "REPORT", "fp"))
        with mock.patch("students.services.notification_dedup.time.time", return_value=time.time() + 1000):
            self.assertTrue(dedup.acquire(2, "REPORT", "fp"))


class BulkEnrollmentTests(BaseAPITestCase):
    """#6 / #7 일괄 입력: 반 밖 학생, 잘못된 형식."""

    URL = "/api/attendances/bulk/"

    def _payload(self, records, **extra):
        return {
            "class_info": self.chem_class.id,
            "date": "2026-03-16",
            "class_type": "REGULAR",
            "content": "수업",
            "exams": [],
            "records": records,
            **extra,
        }

    def test_not_enrolled_student_rejected_unless_explicit(self):
        client = self.login_as(self.teacher_chem)
        res = client.post(self.URL, self._payload([{"student": self.s_none.id, "status": "present"}]), format="json")
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Attendance.objects.filter(student=self.s_none, date="2026-03-16").exists())

        res = client.post(
            self.URL,
            self._payload([{"student": self.s_none.id, "status": "present", "allow_not_enrolled": True}]),
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.content)

    def test_not_enrolled_absent_is_fine(self):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            self.URL,
            self._payload([
                {"student": self.s_chem.id, "status": "present"},
                {"student": self.s_none.id, "status": "absent"},
            ]),
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.content)

    def test_malformed_payloads_return_400(self):
        client = self.login_as(self.teacher_chem)
        for bad in (
            self._payload([1]),
            self._payload([{"student": self.s_chem.id}], exams=["a"]),
            self._payload([{"student": self.s_chem.id, "exams": [1]}]),
            self._payload(
                [{"student": self.s_chem.id, "exams": {"e": "x"}}],
                exams=[{"key": "e", "name": "시험", "category": "ORAL"}],
            ),
        ):
            res = client.post(self.URL, bad, format="json")
            self.assertEqual(res.status_code, 400, (bad, res.content))


class BulkNotificationCapTests(BaseAPITestCase):
    """#12 필터 없이 많은 학생을 보내도 400 이 나지 않는다."""

    @mock.patch("students.services.alimtalk.requests.post")
    def test_many_student_ids_accepted(self, post):
        client = self.login_as(self.admin)
        ids = [self.s_both.id] + list(range(100000, 100500))
        res = client.post(
            "/api/notifications/",
            {"type": "bulk", "student_ids": ids, "target_date": self.day.isoformat(), "preview": True},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()), 1)
        self.assertFalse(Student.objects.filter(id=100000).exists())
