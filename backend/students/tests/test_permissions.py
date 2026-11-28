"""권한 검사 테스트 (점검 보고서 H2, H3, M3, M4, L6 등)."""

from students.models import Attendance, Exam, NotificationLog, Student, User

from .base import STRONG_PASSWORD, BaseAPITestCase


class UserManagementPermissionTests(BaseAPITestCase):
    """H2: 선생님 권한 상승 / 다른 선생님 계정 조작 방지."""

    def test_teacher_cannot_grant_self_subjects_via_profile(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            "/api/users/update_profile/",
            {"subjects": [self.chem.id, self.bio.id]},
            format="json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(set(self.teacher_chem.subjects.values_list("id", flat=True)), {self.chem.id})

    def test_teacher_can_change_own_name_via_profile(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch("/api/users/update_profile/", {"name": "새이름"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.teacher_chem.refresh_from_db()
        self.assertEqual(self.teacher_chem.name, "새이름")

    def test_teacher_profile_with_unchanged_role_and_subjects_allowed(self):
        # 예전 화면은 이름과 함께 현재 역할/과목을 그대로 보낸다
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            "/api/users/update_profile/",
            {"name": "이름만변경", "role": "TEACHER", "subjects": [self.chem.id]},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)

    def test_teacher_cannot_create_teacher(self):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/users/",
            {
                "username": "new_teacher",
                "password": STRONG_PASSWORD,
                "confirm_password": STRONG_PASSWORD,
                "name": "새선생",
                "role": "TEACHER",
                "subjects": [self.chem.id, self.bio.id],
            },
            format="json",
        )
        self.assertEqual(res.status_code, 403)
        self.assertFalse(User.objects.filter(username="new_teacher").exists())

    def test_teacher_can_create_assistant_only_with_own_subjects(self):
        client = self.login_as(self.teacher_chem)
        payload = {
            "username": "new_asst",
            "password": STRONG_PASSWORD,
            "confirm_password": STRONG_PASSWORD,
            "name": "새조교",
            "role": "ASSISTANT",
        }
        res = client.post("/api/users/", {**payload, "subjects": [self.bio.id]}, format="json")
        self.assertEqual(res.status_code, 403)

        res = client.post("/api/users/", {**payload, "subjects": [self.chem.id]}, format="json")
        self.assertEqual(res.status_code, 201, res.content)

    def test_weak_password_rejected_on_create(self):
        client = self.login_as(self.admin)
        res = client.post(
            "/api/users/",
            {
                "username": "weakpw",
                "password": "12345678",
                "confirm_password": "12345678",
                "name": "약한비번",
                "role": "ASSISTANT",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_teacher_cannot_modify_or_delete_other_teacher(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/users/{self.teacher_bio.id}/", {"role": "ASSISTANT"}, format="json"
        )
        self.assertEqual(res.status_code, 403)
        res = client.delete(f"/api/users/{self.teacher_bio.id}/")
        self.assertEqual(res.status_code, 403)
        self.assertTrue(User.objects.filter(id=self.teacher_bio.id, role="TEACHER").exists())

    def test_teacher_cannot_edit_own_account_through_user_endpoint(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/users/{self.teacher_chem.id}/",
            {"subjects": [self.chem.id, self.bio.id]},
            format="json",
        )
        self.assertEqual(res.status_code, 403)

    def test_teacher_cannot_promote_assistant_or_add_other_subject(self):
        client = self.login_as(self.teacher_chem)
        url = f"/api/users/{self.assistant_chem.id}/"
        self.assertEqual(client.patch(url, {"role": "TEACHER"}, format="json").status_code, 403)
        res = client.patch(url, {"subjects": [self.chem.id, self.bio.id]}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_teacher_keeps_other_teachers_subject_on_assistant(self):
        # 조교가 생명 과목도 가지고 있을 때, 화학 선생님이 화면 그대로 저장해도 통과해야 한다
        self.assistant_chem.subjects.add(self.bio)
        client = self.login_as(self.teacher_chem)
        res = client.put(
            f"/api/users/{self.assistant_chem.id}/",
            {"name": "조교 이름", "role": "ASSISTANT", "subjects": [self.chem.id, self.bio.id]},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)

    def test_teacher_resets_assistant_password(self):
        client = self.login_as(self.teacher_chem)
        url = f"/api/users/{self.assistant_chem.id}/"
        res = client.patch(url, {"new_password": "1234"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assistant_chem.refresh_from_db()
        self.assertTrue(self.assistant_chem.check_password(STRONG_PASSWORD))

        res = client.patch(url, {"new_password": "Another-Strong-Pw-77"}, format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assistant_chem.refresh_from_db()
        self.assertTrue(self.assistant_chem.check_password("Another-Strong-Pw-77"))

    def test_password_not_changed_when_other_fields_invalid(self):
        client = self.login_as(self.admin)
        res = client.patch(
            f"/api/users/{self.assistant_chem.id}/",
            {"new_password": "Another-Strong-Pw-77", "name": ""},
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assistant_chem.refresh_from_db()
        self.assertTrue(self.assistant_chem.check_password(STRONG_PASSWORD))

    def test_admin_can_manage_teacher(self):
        client = self.login_as(self.admin)
        res = client.patch(
            f"/api/users/{self.teacher_bio.id}/", {"subjects": [self.chem.id]}, format="json"
        )
        self.assertEqual(res.status_code, 200)


class StudentPermissionTests(BaseAPITestCase):
    """H3 / M4: 학생 수정·삭제."""

    def test_teacher_edit_keeps_other_subject_classes(self):
        client = self.login_as(self.teacher_chem)
        detail = client.get(f"/api/students/{self.s_both.id}/").json()
        self.assertEqual([c["id"] for c in detail["classes"]], [self.chem_class.id])

        res = client.put(
            f"/api/students/{self.s_both.id}/",
            {
                "name": "둘다학생",
                "parent_phone": "010-1111-9999",
                "classes": [self.chem_class.id],
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(
            set(self.s_both.classes.values_list("id", flat=True)),
            {self.chem_class.id, self.bio_class.id},
        )

    def test_teacher_cannot_assign_other_subject_class(self):
        client = self.login_as(self.teacher_chem)
        res = client.put(
            f"/api/students/{self.s_chem.id}/",
            {
                "name": "화학학생",
                "parent_phone": "010-3333-3333",
                "classes": [self.chem_class.id, self.bio_class.id],
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertFalse(self.bio_class.students.filter(id=self.s_chem.id).exists())

    def test_teacher_can_remove_student_from_own_class(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/students/{self.s_both.id}/", {"classes": []}, format="json"
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            set(self.s_both.classes.values_list("id", flat=True)), {self.bio_class.id}
        )

    def test_teacher_cannot_see_other_subject_student(self):
        client = self.login_as(self.teacher_chem)
        ids = {s["id"] for s in client.get("/api/students/").json()}
        self.assertIn(self.s_both.id, ids)
        self.assertIn(self.s_none.id, ids)
        self.assertNotIn(self.s_bio.id, ids)
        self.assertEqual(client.get(f"/api/students/{self.s_bio.id}/").status_code, 404)

    def test_teacher_cannot_delete_shared_student(self):
        client = self.login_as(self.teacher_chem)
        res = client.delete(f"/api/students/{self.s_both.id}/")
        self.assertEqual(res.status_code, 403)
        self.assertTrue(Student.objects.filter(id=self.s_both.id).exists())
        self.assertTrue(Attendance.objects.filter(id=self.att_bio.id).exists())

    def test_teacher_can_delete_own_only_student(self):
        client = self.login_as(self.teacher_chem)
        self.assertEqual(client.delete(f"/api/students/{self.s_chem.id}/").status_code, 200)
        self.assertEqual(client.delete(f"/api/students/{self.s_none.id}/").status_code, 200)

    def test_admin_can_delete_shared_student(self):
        client = self.login_as(self.admin)
        self.assertEqual(client.delete(f"/api/students/{self.s_both.id}/").status_code, 200)
        self.assertFalse(Exam.objects.filter(id=self.exam_bio.id).exists())

    def test_assistant_sees_masked_phone_and_cannot_edit(self):
        client = self.login_as(self.assistant_chem)
        data = client.get(f"/api/students/{self.s_both.id}/").json()
        self.assertEqual(data["parent_phone"], "010-****-****")
        res = client.patch(f"/api/students/{self.s_both.id}/", {"name": "바꿈"}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_teacher_cannot_add_hidden_student_to_own_class(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/classes/{self.chem_class.id}/",
            {"students": [self.s_both.id, self.s_chem.id, self.s_bio.id]},
            format="json",
        )
        self.assertEqual(res.status_code, 400)


class RecordPermissionTests(BaseAPITestCase):
    """M3: 출석/시험 기록을 다른 과목으로 만들거나 옮기지 못하게."""

    def _attendance_payload(self, **extra):
        payload = {
            "student": self.s_chem.id,
            "class_info": self.chem_class.id,
            "date": "2026-03-09",
            "class_type": "REGULAR",
            "content": "내용",
            "is_late": False,
            "homework_completion": 100,
            "homework_accuracy": 100,
        }
        payload.update(extra)
        return payload

    def test_assistant_can_create_own_subject_attendance(self):
        client = self.login_as(self.assistant_chem)
        res = client.post("/api/attendances/", self._attendance_payload(), format="json")
        self.assertEqual(res.status_code, 201, res.content)

    def test_cannot_create_attendance_without_class(self):
        client = self.login_as(self.assistant_chem)
        res = client.post(
            "/api/attendances/",
            self._attendance_payload(class_info=None, student=self.s_bio.id),
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_cannot_create_attendance_in_other_subject_class(self):
        client = self.login_as(self.assistant_chem)
        res = client.post(
            "/api/attendances/",
            self._attendance_payload(class_info=self.bio_class.id, student=self.s_bio.id),
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_cannot_create_attendance_for_hidden_student(self):
        client = self.login_as(self.assistant_chem)
        res = client.post(
            "/api/attendances/",
            self._attendance_payload(student=self.s_bio.id),
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_cannot_move_attendance_to_other_subject(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/attendances/{self.att_chem.id}/",
            {"class_info": self.bio_class.id},
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_cannot_touch_other_subject_attendance(self):
        client = self.login_as(self.teacher_chem)
        self.assertEqual(client.delete(f"/api/attendances/{self.att_bio.id}/").status_code, 404)
        self.assertTrue(Attendance.objects.filter(id=self.att_bio.id).exists())

    def test_cannot_move_exam_to_other_subject_attendance(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/exams/{self.exam_chem.id}/", {"attendance": self.att_bio.id}, format="json"
        )
        self.assertEqual(res.status_code, 400)

    def test_cannot_create_exam_on_other_subject_attendance(self):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/exams/",
            {
                "attendance": self.att_bio_only.id,
                "name": "시험",
                "category": "REVIEW",
                "score": 10,
                "max_score": 20,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_exam_partial_update_uses_existing_values(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/exams/{self.exam_chem.id}/", {"comment": "잘했음"}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.content)

    def test_exam_list_scoped(self):
        client = self.login_as(self.teacher_chem)
        ids = {e["id"] for e in client.get("/api/exams/").json()}
        self.assertEqual(ids, {self.exam_chem.id})

    def test_invalid_query_param_returns_400(self):
        client = self.login_as(self.teacher_chem)
        self.assertEqual(client.get("/api/students/?class_id=abc").status_code, 400)
        self.assertEqual(client.get("/api/attendances/?student_id=x").status_code, 400)
        self.assertEqual(client.get("/api/dashboard/?class_id=x").status_code, 400)

    def test_exam_averages_for_student(self):
        client = self.login_as(self.admin)
        rows = client.get(f"/api/exams/exam_averages/?student_id={self.s_both.id}").json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["count"], 2)
        self.assertAlmostEqual(rows[0]["average_score"], 75)


class NotificationLogPermissionTests(BaseAPITestCase):
    """L6: 발송 이력 조회 범위."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.log_chem = NotificationLog.objects.create(
            sender=cls.teacher_chem, student=cls.s_chem, type="REPORT", content="화학"
        )
        cls.log_bio = NotificationLog.objects.create(
            sender=cls.teacher_bio, student=cls.s_bio, type="REPORT", content="생명"
        )

    def _ids(self, client, query=""):
        return {r["id"] for r in client.get(f"/api/notification-logs/{query}").json()["results"]}

    def test_teacher_sees_only_related_logs(self):
        client = self.login_as(self.teacher_bio)
        self.assertEqual(self._ids(client), {self.log_bio.id})
        self.assertEqual(self._ids(client, f"?user_id={self.teacher_chem.id}"), set())

    def test_admin_sees_all(self):
        client = self.login_as(self.admin)
        self.assertEqual(self._ids(client), {self.log_chem.id, self.log_bio.id})

    def test_assistant_sees_own(self):
        client = self.login_as(self.assistant_chem)
        self.assertEqual(self._ids(client), set())

    def test_only_admin_clears_logs(self):
        client = self.login_as(self.teacher_chem)
        self.assertEqual(client.delete("/api/notification-logs/clear_logs/").status_code, 403)


class ClassPermissionTests(BaseAPITestCase):
    def test_teacher_updates_own_class(self):
        client = self.login_as(self.teacher_chem)
        res = client.put(
            f"/api/classes/{self.chem_class.id}/",
            {
                "name": "화학 심화반2",
                "subject": self.chem.id,
                "day_of_week": "MONDAY",
                "start_time": "18:00",
                "students": [self.s_both.id, self.s_chem.id],
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["student_count"], 2)

    def test_teacher_cannot_touch_other_subject_class(self):
        client = self.login_as(self.teacher_chem)
        self.assertEqual(
            client.patch(f"/api/classes/{self.bio_class.id}/", {"name": "x반"}, format="json").status_code,
            404,
        )
        self.assertEqual(client.delete(f"/api/classes/{self.bio_class.id}/").status_code, 404)

    def test_teacher_cannot_move_class_to_other_subject(self):
        client = self.login_as(self.teacher_chem)
        res = client.patch(
            f"/api/classes/{self.chem_class.id}/", {"subject": self.bio.id}, format="json"
        )
        self.assertEqual(res.status_code, 403)

    def test_discharged_class_protected(self):
        client = self.login_as(self.admin)
        res = client.patch(f"/api/classes/{self.discharged.id}/", {"name": "이름변경"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(client.delete(f"/api/classes/{self.discharged.id}/").status_code, 400)

    def test_assistant_cannot_create_class(self):
        client = self.login_as(self.assistant_chem)
        res = client.post(
            "/api/classes/",
            {"name": "새반", "subject": self.chem.id, "day_of_week": "MONDAY", "start_time": "10:00"},
            format="json",
        )
        self.assertEqual(res.status_code, 403)

    def test_class_list_scoped_with_counts(self):
        client = self.login_as(self.teacher_chem)
        rows = {c["id"]: c for c in client.get("/api/classes/").json()}
        self.assertEqual(set(rows), {self.chem_class.id, self.discharged.id})
        self.assertEqual(rows[self.chem_class.id]["student_count"], 2)

    def test_dashboard(self):
        client = self.login_as(self.teacher_chem)
        res = client.get(f"/api/dashboard/?class_id={self.chem_class.id}&month=2026-03")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual({c["id"] for c in data["class_stats"]}, {self.chem_class.id, self.discharged.id})
        self.assertEqual(data["attendance_stats"][0]["absent"], 1)
        self.assertEqual(data["grade_stats"][0]["average"], 80)
        # 다른 과목 반은 통계를 주지 않음
        res = client.get(f"/api/dashboard/?class_id={self.bio_class.id}&month=2026-03")
        self.assertEqual(res.json()["attendance_stats"], [])
