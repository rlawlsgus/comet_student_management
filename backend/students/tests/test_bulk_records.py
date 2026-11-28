"""출석·시험 일괄 입력."""

from students.models import Attendance, Exam

from .base import BaseAPITestCase


class BulkRecordTests(BaseAPITestCase):
    URL = "/api/attendances/bulk/"

    def _payload(self, records, **extra):
        payload = {
            "class_info": self.chem_class.id,
            "date": "2026-03-09",
            "class_type": "REGULAR",
            "content": "3주차 수업",
            "on_conflict": "skip",
            "exams": [
                {"key": "r", "name": "3주차 복습", "category": "REVIEW", "max_score": 20},
                {"key": "o", "name": "3주차 구술", "category": "ORAL"},
            ],
            "records": records,
        }
        payload.update(extra)
        return payload

    def test_mixed_cases(self):
        client = self.login_as(self.assistant_chem)
        records = [
            # 출석 + 두 시험 응시
            {"student": self.s_both.id, "status": "present", "homework_completion": 90, "homework_accuracy": 80,
             "exams": {"r": {"result": "scored", "score": 18}, "o": {"result": "scored", "grade": "A", "comment": "좋음"}}},
            # 지각 + 복습만 보고 구술은 안 봄
            {"student": self.s_chem.id, "status": "late",
             "exams": {"r": {"result": "scored", "score": 12}, "o": {"result": "not_taken"}}},
            # 결석
            {"student": self.s_none.id, "status": "absent",
             "exams": {"r": {"result": "scored", "score": 20}}},
        ]
        res = client.post(self.URL, self._payload(records), format="json")
        self.assertEqual(res.status_code, 201, res.content)
        summary = res.json()["summary"]
        self.assertEqual(summary["attendance_created"], 2)
        self.assertEqual(summary["absent"], 1)
        self.assertEqual(summary["exams_created"], 3)
        self.assertEqual(summary["exams_not_taken"], 1)

        late = Attendance.objects.get(student=self.s_chem, date="2026-03-09")
        self.assertTrue(late.is_late)
        self.assertEqual(late.homework_completion, 100)
        self.assertEqual(list(late.exam_set.values_list("name", flat=True)), ["3주차 복습"])
        self.assertFalse(Attendance.objects.filter(student=self.s_none, date="2026-03-09").exists())
        oral = Exam.objects.get(attendance__student=self.s_both, name="3주차 구술")
        self.assertEqual((oral.grade, oral.comment, oral.score), ("A", "좋음", None))

    def test_unsubmitted(self):
        client = self.login_as(self.teacher_chem)
        records = [{"student": self.s_chem.id, "status": "present",
                    "exams": {"r": {"result": "unsubmitted"}, "o": {"result": "unsubmitted"}}}]
        res = client.post(self.URL, self._payload(records), format="json")
        self.assertEqual(res.status_code, 201, res.content)
        r = Exam.objects.get(attendance__student=self.s_chem, name="3주차 복습")
        o = Exam.objects.get(attendance__student=self.s_chem, name="3주차 구술")
        self.assertEqual((r.is_unsubmitted, r.score, r.max_score), (True, 0, 20))
        self.assertEqual((o.is_unsubmitted, o.grade), (True, "F"))

    def test_dry_run_saves_nothing(self):
        client = self.login_as(self.teacher_chem)
        records = [{"student": self.s_chem.id, "status": "present", "exams": {"r": {"result": "scored", "score": 10}}}]
        res = client.post(self.URL, self._payload(records, dry_run=True), format="json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertFalse(res.json()["saved"])
        self.assertEqual(res.json()["summary"]["attendance_created"], 1)
        self.assertFalse(Attendance.objects.filter(date="2026-03-09").exists())

    def test_any_error_saves_nothing(self):
        client = self.login_as(self.teacher_chem)
        records = [
            {"student": self.s_chem.id, "status": "present", "exams": {"r": {"result": "scored", "score": 10}}},
            {"student": self.s_both.id, "status": "present", "exams": {"r": {"result": "scored", "score": 99}}},
        ]
        res = client.post(self.URL, self._payload(records), format="json")
        self.assertEqual(res.status_code, 400)
        rows = res.json()["rows"]
        self.assertEqual(rows[0]["errors"], [])
        self.assertTrue(rows[1]["errors"])
        self.assertFalse(Attendance.objects.filter(date="2026-03-09").exists())

    def test_missing_score_is_error(self):
        client = self.login_as(self.teacher_chem)
        records = [{"student": self.s_chem.id, "status": "present", "exams": {"r": {"result": "scored"}}}]
        res = client.post(self.URL, self._payload(records), format="json")
        self.assertEqual(res.status_code, 400)

    def test_conflict_skip_and_overwrite(self):
        # 기존: s_both 의 3/2 화학 출석 + "1주차 복습" 80점
        client = self.login_as(self.teacher_chem)
        exams = [{"key": "r", "name": "1주차 복습", "category": "REVIEW", "max_score": 100},
                 {"key": "n", "name": "새시험", "category": "REVIEW", "max_score": 10}]
        records = [{"student": self.s_both.id, "status": "late", "homework_completion": 50,
                    "exams": {"r": {"result": "scored", "score": 95}, "n": {"result": "scored", "score": 7}}}]

        res = client.post(self.URL, self._payload(records, date="2026-03-02", exams=exams), format="json")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["summary"]["skipped_existing"], 1)
        self.exam_chem.refresh_from_db()
        self.assertEqual(self.exam_chem.score, 80)

        res = client.post(
            self.URL, self._payload(records, date="2026-03-02", exams=exams, on_conflict="overwrite"), format="json"
        )
        self.assertEqual(res.status_code, 201, res.content)
        summary = res.json()["summary"]
        self.assertEqual((summary["attendance_updated"], summary["exams_updated"], summary["exams_created"]), (1, 1, 1))
        self.att_chem.refresh_from_db()
        self.exam_chem.refresh_from_db()
        self.assertTrue(self.att_chem.is_late)
        self.assertEqual(self.att_chem.homework_completion, 50)
        self.assertEqual(self.exam_chem.score, 95)
        self.assertEqual(Attendance.objects.filter(student=self.s_both, date="2026-03-02", class_info=self.chem_class).count(), 1)

    def test_overwrite_keeps_not_taken_exam(self):
        client = self.login_as(self.teacher_chem)
        exams = [{"key": "r", "name": "1주차 복습", "category": "REVIEW", "max_score": 100}]
        records = [{"student": self.s_both.id, "status": "present", "exams": {"r": {"result": "not_taken"}}}]
        res = client.post(
            self.URL, self._payload(records, date="2026-03-02", exams=exams, on_conflict="overwrite"), format="json"
        )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertTrue(Exam.objects.filter(id=self.exam_chem.id, score=80).exists())

    def test_other_subject_class_denied(self):
        client = self.login_as(self.teacher_chem)
        records = [{"student": self.s_both.id, "status": "present", "exams": {}}]
        res = client.post(self.URL, self._payload(records, class_info=self.bio_class.id), format="json")
        self.assertEqual(res.status_code, 400)
        self.assertFalse(Attendance.objects.filter(date="2026-03-09").exists())

    def test_hidden_student_is_error(self):
        client = self.login_as(self.teacher_chem)
        records = [{"student": self.s_bio.id, "status": "present", "exams": {}}]
        res = client.post(self.URL, self._payload(records), format="json")
        self.assertEqual(res.status_code, 400)

    def test_validation_of_header(self):
        client = self.login_as(self.teacher_chem)
        res = client.post(self.URL, self._payload([], date="bad"), format="json")
        self.assertEqual(res.status_code, 400)
        res = client.post(
            self.URL, self._payload([{"student": self.s_chem.id, "status": "present"}], content=" "), format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("수업 내용", res.json()["detail"])
        res = client.post(
            self.URL,
            self._payload([{"student": self.s_chem.id, "status": "present"}],
                          exams=[{"key": "x", "name": "만점없음", "category": "REVIEW"}]),
            format="json",
        )
        self.assertEqual(res.status_code, 400)
