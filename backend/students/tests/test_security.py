"""인증/세션/설정 관련 테스트 (점검 보고서 H4, L1, M9, P1)."""

import base64
from io import StringIO

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from students.models import Student

from .base import STRONG_PASSWORD, BaseAPITestCase


class LoginTests(BaseAPITestCase):
    def _csrf_client(self):
        client = APIClient(enforce_csrf_checks=True)
        res = client.get("/api/csrf/")
        self.assertEqual(res.status_code, 200)
        return client, client.cookies["csrftoken"].value

    def test_login_requires_csrf_token(self):
        client = APIClient(enforce_csrf_checks=True)
        res = client.post(
            "/api/login/", {"username": "t_chem", "password": STRONG_PASSWORD}, format="json"
        )
        self.assertEqual(res.status_code, 403)

    def test_login_with_csrf_token(self):
        client, token = self._csrf_client()
        res = client.post(
            "/api/login/",
            {"username": "t_chem", "password": STRONG_PASSWORD},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn("student_sessionid", res.cookies)
        self.assertEqual(client.get("/api/users/profile/").status_code, 200)

    @override_settings(LOGIN_FAILURE_LIMIT=3)
    def test_login_blocked_after_failures(self):
        client, token = self._csrf_client()
        for _ in range(3):
            res = client.post(
                "/api/login/",
                {"username": "t_chem", "password": "wrong"},
                format="json",
                HTTP_X_CSRFTOKEN=token,
            )
            self.assertEqual(res.status_code, 400)
        res = client.post(
            "/api/login/",
            {"username": "t_chem", "password": STRONG_PASSWORD},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )
        self.assertEqual(res.status_code, 429)

    def test_basic_auth_not_accepted(self):
        token = base64.b64encode(f"admin1:{STRONG_PASSWORD}".encode()).decode()
        client = APIClient()
        res = client.get("/api/students/", HTTP_AUTHORIZATION=f"Basic {token}")
        self.assertIn(res.status_code, (401, 403))

    def test_anonymous_cannot_access_api(self):
        client = APIClient()
        for url in ("/api/students/", "/api/users/", "/api/notification-logs/", "/api/dashboard/"):
            self.assertIn(client.get(url).status_code, (401, 403), url)
        res = client.post("/api/notifications/", {"type": "supplementary"}, format="json")
        self.assertIn(res.status_code, (401, 403))

    @override_settings(LOGIN_FAILURE_LIMIT=2)
    def test_admin_login_rate_limited(self):
        client = APIClient()
        for _ in range(2):
            client.post("/admin/login/", {"username": "admin1", "password": "wrong"})
        res = client.post("/admin/login/", {"username": "admin1", "password": STRONG_PASSWORD})
        self.assertEqual(res.status_code, 429)


class TestDataCommandTests(BaseAPITestCase):
    def test_refuses_without_confirmation_flag(self):
        with self.assertRaises(CommandError):
            call_command("create_test_data", stdout=StringIO())
        self.assertTrue(Student.objects.exists())

    @override_settings(DEBUG=False)
    def test_refuses_when_not_debug(self):
        with self.assertRaises(CommandError):
            call_command("create_test_data", "--yes-delete-everything", stdout=StringIO())
        self.assertTrue(Student.objects.exists())


class QueryCountTests(BaseAPITestCase):
    """P1: 학생 수가 늘어도 목록 조회 쿼리 수가 늘지 않아야 한다."""

    def _count(self, client):
        with CaptureQueriesContext(connection) as ctx:
            self.assertEqual(client.get("/api/students/").status_code, 200)
        return len(ctx.captured_queries)

    def test_student_list_query_count_constant(self):
        client = self.login_as(self.teacher_chem)
        before = self._count(client)
        for i in range(15):
            s = Student.objects.create(name=f"추가학생{i}", parent_phone=f"010-9000-{i:04d}")
            self.chem_class.students.add(s)
        after = self._count(client)
        self.assertEqual(before, after)

    def test_class_list_query_count_constant(self):
        client = self.login_as(self.teacher_chem)
        with CaptureQueriesContext(connection) as ctx:
            client.get("/api/classes/")
        before = len(ctx.captured_queries)
        from students.models import Class

        for i in range(5):
            Class.objects.create(name=f"화학반{i}", subject=self.chem, day_of_week="FRIDAY")
        with CaptureQueriesContext(connection) as ctx:
            client.get("/api/classes/")
        self.assertEqual(before, len(ctx.captured_queries))
