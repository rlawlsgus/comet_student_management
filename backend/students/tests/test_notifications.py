"""알림톡 권한 / 마스킹 / 재시도 테스트 (점검 보고서 H1, M1, M2, M5, M6)."""

from unittest import mock

import requests

from students.models import NotificationLog, SupplementaryRecord
from students.services.alimtalk import AlimtalkService

from .base import BaseAPITestCase

def _ok_response(payload_count=1):
    res = mock.Mock(status_code=200)
    res.json.return_value = [{"code": "success"}] * payload_count
    return res


@mock.patch("students.services.alimtalk.requests.post")
class SupplementaryNotificationTests(BaseAPITestCase):
    def _send(self, client, student, content="보강 내용"):
        return client.post(
            "/api/notifications/",
            {
                "type": "supplementary",
                "student_id": student.id,
                "supplementary_date": "3/10 18시",
                "supplementary_content": content,
            },
            format="json",
        )

    def test_assistant_cannot_send_to_other_subject_student(self, post):
        client = self.login_as(self.assistant_chem)
        res = self._send(client, self.s_bio)
        self.assertEqual(res.status_code, 404)
        post.assert_not_called()
        self.assertFalse(NotificationLog.objects.exists())

    def test_assistant_send_masks_phone(self, post):
        post.return_value = _ok_response()
        client = self.login_as(self.assistant_chem)
        res = self._send(client, self.s_both)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["data"]["parent_phone"], "010-****-****")
        # 실제 발송에는 진짜 번호가 들어가야 한다
        sent_payload = post.call_args.kwargs["json"][0]
        self.assertEqual(sent_payload["phn"], "821011111111")
        self.assertTrue(SupplementaryRecord.objects.filter(student=self.s_both).exists())

    def test_content_length_limited(self, post):
        client = self.login_as(self.admin)
        res = self._send(client, self.s_both, content="가" * 1001)
        self.assertEqual(res.status_code, 400)
        post.assert_not_called()


@mock.patch("students.services.alimtalk.requests.post")
class ReportNotificationTests(BaseAPITestCase):
    def test_single_preview_masked_for_assistant(self, post):
        client = self.login_as(self.assistant_chem)
        res = client.post(
            "/api/notifications/",
            {
                "type": "single",
                "student_id": self.s_both.id,
                "attendance_id": self.att_chem.id,
                "preview": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["student"]["parent_phone"], "010-****-****")
        post.assert_not_called()

    def test_single_preview_shows_phone_to_teacher(self, post):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/notifications/",
            {"type": "single", "student_id": self.s_both.id, "attendance_id": self.att_chem.id, "preview": True},
            format="json",
        )
        self.assertEqual(res.json()["student"]["parent_phone"], "010-1111-1111")
        exam = res.json()["exams"][0]
        self.assertEqual(exam["class_average"], 80)

    def test_single_other_subject_attendance_denied(self, post):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/notifications/",
            {"type": "single", "student_id": self.s_both.id, "attendance_id": self.att_bio.id},
            format="json",
        )
        self.assertEqual(res.status_code, 404)
        post.assert_not_called()

    def test_single_attendance_without_class_admin_only(self, post):
        att = self._attendance(self.s_none, None)
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/notifications/",
            {"type": "single", "student_id": self.s_none.id, "attendance_id": att.id, "preview": True},
            format="json",
        )
        self.assertEqual(res.status_code, 404)

    def test_bulk_skips_inaccessible_and_uses_own_attendance(self, post):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/notifications/",
            {
                "type": "bulk",
                "student_ids": [self.s_both.id, self.s_bio.id],
                "target_date": self.day.isoformat(),
                "preview": True,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["attendance"]["id"], self.att_chem.id)

    def test_bulk_send_logs_each_student(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.admin)
        res = client.post(
            "/api/notifications/",
            {
                "type": "bulk",
                "student_ids": [self.s_both.id, self.s_bio.id],
                "target_date": self.day.isoformat(),
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(NotificationLog.objects.filter(status="SUCCESS").count(), 2)

    def test_bulk_invalid_date(self, post):
        client = self.login_as(self.admin)
        res = client.post(
            "/api/notifications/",
            {"type": "bulk", "student_ids": [self.s_both.id], "target_date": "not-a-date"},
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_unexpected_error_not_leaked(self, post):
        client = self.login_as(self.admin)
        with mock.patch(
            "students.services.notifications.build_report_data",
            side_effect=RuntimeError("SECRET internal detail"),
        ):
            with self.assertLogs("students", level="ERROR"):
                res = client.post(
                    "/api/notifications/",
                    {"type": "single", "student_id": self.s_both.id, "attendance_id": self.att_chem.id},
                    format="json",
                )
        self.assertEqual(res.status_code, 500)
        self.assertNotIn("SECRET", res.content.decode())


class AlimtalkRetryTests(BaseAPITestCase):
    def _payload(self):
        return AlimtalkService().make_payload("010-1234-5678", "TPL", "내용")

    @mock.patch("students.services.alimtalk.requests.post")
    def test_read_timeout_is_not_retried(self, post):
        post.side_effect = requests.exceptions.ReadTimeout()
        [code] = AlimtalkService().send_payloads([self._payload()])
        self.assertEqual(code, "UNKNOWN")
        self.assertEqual(post.call_count, 1)
        self.assertIn("timeout", post.call_args.kwargs)

    @mock.patch("students.services.alimtalk.requests.post")
    def test_connect_timeout_is_retried_once(self, post):
        post.side_effect = [requests.exceptions.ConnectTimeout(), _ok_response()]
        [code] = AlimtalkService().send_payloads([self._payload()])
        self.assertIsNone(code)
        self.assertEqual(post.call_count, 2)

    @mock.patch("students.services.alimtalk.requests.post")
    def test_blocked_user_not_retried(self, post):
        res = mock.Mock(status_code=200)
        res.json.return_value = [{"code": "fail", "message": "K120:blocked"}]
        post.return_value = res
        [code] = AlimtalkService().send_payloads([self._payload()])
        self.assertEqual(code, "K120")
        self.assertEqual(post.call_count, 1)

    def test_payload_phone_format(self):
        self.assertEqual(self._payload()["phn"], "821012345678")
        self.assertIsNone(AlimtalkService().make_payload("", "TPL", "x"))

    def test_error_codes_fit_column(self):
        from students.services import alimtalk

        for code in (alimtalk.CONNECTION_ERROR, alimtalk.UNKNOWN_RESULT, alimtalk.INVALID_PAYLOAD):
            self.assertLessEqual(len(code), 10)


@mock.patch("students.services.alimtalk.requests.post")
class DuplicateSendTests(BaseAPITestCase):
    """같은 내용으로 이미 성공 발송한 알림은 다시 보내지 않는다."""

    def _single(self, client, **extra):
        return client.post(
            "/api/notifications/",
            {"type": "single", "student_id": self.s_both.id, "attendance_id": self.att_chem.id, **extra},
            format="json",
        )

    def test_single_second_send_blocked_until_resend(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        self.assertEqual(self._single(client).status_code, 200)
        res = self._single(client)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["code"], "ALREADY_SENT")
        self.assertEqual(post.call_count, 1)

        preview = self._single(client, preview=True).json()
        self.assertEqual(preview["already_sent"]["status"], "SUCCESS")

        self.assertEqual(self._single(client, resend=True).status_code, 200)
        self.assertEqual(post.call_count, 2)

    def test_class_average_change_is_still_duplicate(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        self.assertEqual(self._single(client).status_code, 200)
        # 같은 반 다른 학생 점수가 들어와 반 평균이 바뀜
        att = self._attendance(self.s_chem, self.chem_class)
        from students.models import Exam

        Exam.objects.create(attendance=att, name="1주차 복습", category="REVIEW", score=40, max_score=100)
        self.assertEqual(self._single(client).status_code, 409)

    def test_changed_own_score_can_be_sent(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        self.assertEqual(self._single(client).status_code, 200)
        self.exam_chem.score = 90
        self.exam_chem.save()
        self.assertEqual(self._single(client).status_code, 200)

    def test_failed_send_can_be_retried(self, post):
        res = mock.Mock(status_code=200)
        res.json.return_value = [{"code": "fail", "message": "K101:fail"}]
        post.return_value = res
        client = self.login_as(self.teacher_chem)
        self.assertEqual(self._single(client).status_code, 400)
        post.return_value = _ok_response()
        post.side_effect = None
        self.assertEqual(self._single(client).status_code, 200)

    def test_unknown_result_is_treated_as_possibly_sent(self, post):
        import requests

        post.side_effect = requests.exceptions.ReadTimeout()
        client = self.login_as(self.teacher_chem)
        self.assertEqual(self._single(client).status_code, 400)
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        res = self._single(client)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["already_sent"]["status"], "UNKNOWN")

    def test_bulk_skips_already_sent(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.admin)
        self.assertEqual(self._single(client).status_code, 200)
        res = client.post(
            "/api/notifications/",
            {"type": "bulk", "student_ids": [self.s_both.id, self.s_bio.id], "target_date": self.day.isoformat()},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertEqual((data["total"], data["sent"], data["success"]), (2, 1, 1))
        self.assertEqual(len(data["skipped_items"]), 1)
        self.assertEqual(data["skipped_items"][0]["student"]["id"], self.s_both.id)

        preview = client.post(
            "/api/notifications/",
            {"type": "bulk", "student_ids": [self.s_both.id, self.s_bio.id],
             "target_date": self.day.isoformat(), "preview": True},
            format="json",
        ).json()
        self.assertTrue(all(item["already_sent"] for item in preview))

    def test_supplementary_duplicate(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        body = {"type": "supplementary", "student_id": self.s_both.id,
                "supplementary_date": "3/10", "supplementary_content": "보강"}
        self.assertEqual(client.post("/api/notifications/", body, format="json").status_code, 200)
        self.assertEqual(client.post("/api/notifications/", body, format="json").status_code, 409)
        other = {**body, "supplementary_content": "다른 내용"}
        self.assertEqual(client.post("/api/notifications/", other, format="json").status_code, 200)

    def test_in_flight_lock(self, post):
        from students.services import notification_dedup as dedup

        client = self.login_as(self.teacher_chem)
        preview = self._single(client, preview=True).json()
        self.assertTrue(dedup.acquire(self.s_both.id, "REPORT", preview["fingerprint"]))
        res = self._single(client)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["code"], "SENDING")
        post.assert_not_called()


@mock.patch("students.services.alimtalk.requests.post")
class PreviewMatchesSendTests(BaseAPITestCase):
    """미리보기에 보인 문자 = 실제로 나가는 문자, 그리고 미리보기 이후 바뀐 건은 보내지 않음."""

    def _single(self, client, **extra):
        return client.post(
            "/api/notifications/",
            {"type": "single", "student_id": self.s_both.id, "attendance_id": self.att_chem.id, **extra},
            format="json",
        )

    def test_preview_message_is_exactly_what_is_sent(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        preview = self._single(client, preview=True).json()
        self.assertIn("1주차 복습: 80점 / 100점", preview["message"])
        self.assertIn("(반 평균: 80점 / 최고: 80점)", preview["message"])
        self.assertEqual(preview["key"], str(self.att_chem.id))

        res = self._single(client, expected_fingerprints={preview["key"]: preview["fingerprint"]})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(post.call_args.kwargs["json"][0]["msg"], preview["message"])

    def test_changed_after_preview_is_not_sent(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        preview = self._single(client, preview=True).json()
        self.exam_chem.score = 60
        self.exam_chem.save()

        res = self._single(client, expected_fingerprints={preview["key"]: preview["fingerprint"]})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["code"], "CHANGED")
        self.assertIn("60점", res.json()["preview"]["message"])
        post.assert_not_called()

    def test_class_average_change_after_preview_still_sends(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.teacher_chem)
        preview = self._single(client, preview=True).json()
        att = self._attendance(self.s_chem, self.chem_class)
        from students.models import Exam

        Exam.objects.create(attendance=att, name="1주차 복습", category="REVIEW", score=40, max_score=100)
        res = self._single(client, expected_fingerprints={preview["key"]: preview["fingerprint"]})
        self.assertEqual(res.status_code, 200, res.content)

    def test_bulk_skips_changed_and_unpreviewed(self, post):
        post.side_effect = lambda *a, **kw: _ok_response(len(kw["json"]))
        client = self.login_as(self.admin)
        body = {"type": "bulk", "student_ids": [self.s_both.id, self.s_bio.id], "target_date": self.day.isoformat()}
        preview = client.post("/api/notifications/", {**body, "preview": True}, format="json").json()
        expected = {item["key"]: item["fingerprint"] for item in preview}
        # s_bio 의 보고서만 미리보기에 있었다고 가정하고, s_both 는 내용 변경
        del expected[str(self.att_chem.id)]
        res = client.post("/api/notifications/", {**body, "expected_fingerprints": expected}, format="json")
        data = res.json()
        self.assertEqual((data["success"], len(data["skipped_items"])), (1, 1))
        self.assertEqual(data["skipped_items"][0]["code"], "CHANGED")

    def test_supplementary_preview(self, post):
        client = self.login_as(self.teacher_chem)
        res = client.post(
            "/api/notifications/",
            {"type": "supplementary", "student_id": self.s_both.id, "supplementary_date": "3/10 18시",
             "supplementary_content": "1단원 보충", "preview": True},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("■ 보강 일시: 3/10 18시", res.json()["message"])
        post.assert_not_called()

    def test_old_style_log_counts_as_same_content(self, post):
        """배포 전 "80.0점" 형식으로 보낸 기록도 같은 내용으로 인식해 다시 보내지 않는다."""
        from students.models import NotificationLog

        client = self.login_as(self.teacher_chem)
        preview = self._single(client, preview=True).json()
        old_text = preview["message"].replace("80점 / 100점", "80.0점 / 100.0점")
        self.assertNotEqual(old_text, preview["message"])
        NotificationLog.objects.create(
            sender=self.teacher_chem, student=self.s_both, type="REPORT", content=old_text, status="SUCCESS"
        )
        res = self._single(client)
        self.assertEqual(res.status_code, 409)
        post.assert_not_called()

    def test_score_formatting(self, post):
        from students.services.notifications import _num

        self.assertEqual([_num(80.0), _num(17.5), _num(72.3333), _num(None)], ["80", "17.5", "72.3", "-"])

    def test_kind_registry(self, post):
        from students.services import notifications as notif

        self.assertEqual(set(notif.KINDS), {"REPORT", "SUPPLEMENTARY"})
        self.assertEqual(notif.KINDS["REPORT"].template_setting, "BIZM_REPORT_TEMPLATE_ID")
