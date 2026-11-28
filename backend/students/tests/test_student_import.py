"""학생 엑셀 일괄 등록."""

import io

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from students.models import Class, Student
from students.services.student_import import class_labels, normalize_phone

from .base import BaseAPITestCase

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def make_xlsx(rows, headers=("이름*", "학교", "학부모 연락처*", "수강반1", "수강반2", "수강반3")):
    wb = Workbook()
    ws = wb.active
    ws.title = "학생등록"
    ws.append(list(headers))
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return SimpleUploadedFile("students.xlsx", buf.getvalue(), content_type=XLSX)


class TemplateTests(BaseAPITestCase):
    def test_teacher_template_has_only_own_classes_as_dropdown(self):
        client = self.login_as(self.teacher_chem)
        res = client.get("/api/students/import-template/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], XLSX)

        wb = load_workbook(io.BytesIO(res.content))
        ws = wb["학생등록"]
        self.assertEqual([c.value for c in ws[1]][:3], ["이름*", "학교", "학부모 연락처*"])
        self.assertEqual(ws["C2"].number_format, "@")  # 연락처 텍스트 서식

        options = [r[0].value for r in wb["반목록"].iter_rows(min_row=2)]
        self.assertEqual(options, ["화학 심화반 (화학)"])  # 생명 반, 퇴원 반 없음
        self.assertEqual(wb["반목록"].sheet_state, "hidden")

        validations = ws.data_validations.dataValidation
        self.assertEqual(len(validations), 1)
        self.assertIn("반목록", validations[0].formula1)
        self.assertIn("D2", str(validations[0].sqref))

    def test_admin_template_lists_all_classes(self):
        client = self.login_as(self.admin)
        wb = load_workbook(io.BytesIO(client.get("/api/students/import-template/").content))
        options = {r[0].value for r in wb["반목록"].iter_rows(min_row=2)}
        self.assertEqual(options, {"화학 심화반 (화학)", "생명 기본반 (생명과학)"})

    def test_assistant_cannot_download(self):
        client = self.login_as(self.assistant_chem)
        self.assertEqual(client.get("/api/students/import-template/").status_code, 403)

    def test_class_label_is_text_even_if_formula_like(self):
        Class.objects.create(name="=HYPERLINK(1)", subject=self.chem, day_of_week="SUNDAY")
        client = self.login_as(self.admin)
        wb = load_workbook(io.BytesIO(client.get("/api/students/import-template/").content))
        cells = [r[0] for r in wb["반목록"].iter_rows(min_row=2)]
        self.assertTrue(all(c.data_type == "s" for c in cells))


class ImportTests(BaseAPITestCase):
    def _upload(self, client, rows, commit=False, **kw):
        data = {"file": make_xlsx(rows, **kw)}
        if commit:
            data["commit"] = "true"
        return client.post("/api/students/import/", data, format="multipart")

    def test_preview_then_commit(self):
        client = self.login_as(self.teacher_chem)
        rows = [
            ("새학생", "혜성고", "010-5555-0001", "화학 심화반 (화학)", None, None),
            ("숫자연락처", None, 1055550002, None, None, None),  # 앞자리 0 이 사라진 숫자
            ("", None, "010-5555-0003", None, None, None),  # 이름 없음
            ("번호오류", None, "02-123-4567", None, None, None),
            ("생명반학생", None, "010-5555-0004", "생명 기본반 (생명과학)", None, None),  # 권한 없는 반
            ("새학생", None, "010-5555-0001", None, None, None),  # 파일 안 중복
            ("화학학생", None, "010-3333-3333", "화학 심화반 (화학)", None, None),  # 이미 있음, 반도 같음
            ("무소속학생", None, "010-4444-4444", "화학 심화반 (화학)", None, None),  # 이미 있음 → 반 추가
            ("생명학생", None, "010-2222-2222", "화학 심화반 (화학)", None, None),  # 다른 과목 전용 학생
        ]
        res = self._upload(client, rows)
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        statuses = [r["status"] for r in data["rows"]]
        self.assertEqual(
            statuses, ["create", "create", "error", "error", "error", "error", "skip", "update", "error"]
        )
        self.assertEqual(data["rows"][1]["parent_phone"], "010-5555-0002")
        self.assertIn("관리자", data["rows"][8]["messages"][0])
        self.assertEqual(data["summary"], {"total": 9, "create": 2, "update": 1, "skip": 1, "error": 5})
        self.assertFalse(Student.objects.filter(name="새학생").exists())  # 미리보기는 저장 안 함

        res = self._upload(client, rows, commit=True)
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["saved"], {"created": 2, "updated": 1})
        new = Student.objects.get(name="새학생")
        self.assertEqual(new.school, "혜성고")
        self.assertEqual(list(new.classes.values_list("id", flat=True)), [self.chem_class.id])
        self.assertTrue(self.chem_class.students.filter(id=self.s_none.id).exists())
        # 다른 과목 전용 학생은 화학 반에 들어가지 않음
        self.assertFalse(self.chem_class.students.filter(id=self.s_bio.id).exists())

    def test_admin_adds_class_to_existing_student(self):
        client = self.login_as(self.admin)
        rows = [("생명학생", None, "010-2222-2222", "화학 심화반 (화학)", None, None)]
        res = self._upload(client, rows, commit=True)
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["saved"], {"created": 0, "updated": 1})
        self.assertTrue(self.chem_class.students.filter(id=self.s_bio.id).exists())
        # 기존 생명 반 소속은 유지
        self.assertTrue(self.bio_class.students.filter(id=self.s_bio.id).exists())

    def test_multiple_classes_and_plain_name(self):
        client = self.login_as(self.admin)
        rows = [("두반학생", None, "01055550010", "화학 심화반 (화학)", "생명 기본반", None)]
        res = self._upload(client, rows, commit=True)
        self.assertEqual(res.status_code, 201, res.content)
        s = Student.objects.get(name="두반학생")
        self.assertEqual(set(s.classes.values_list("id", flat=True)), {self.chem_class.id, self.bio_class.id})

    def test_commit_with_nothing_valid(self):
        client = self.login_as(self.admin)
        res = self._upload(client, [("", None, "", None, None, None)], commit=True)
        self.assertEqual(res.status_code, 400)

    def test_rejects_non_xlsx(self):
        client = self.login_as(self.admin)
        f = SimpleUploadedFile("students.csv", b"a,b,c", content_type="text/csv")
        res = client.post("/api/students/import/", {"file": f}, format="multipart")
        self.assertEqual(res.status_code, 400)

    def test_rejects_broken_xlsx(self):
        client = self.login_as(self.admin)
        f = SimpleUploadedFile("students.xlsx", b"not a zip", content_type=XLSX)
        res = client.post("/api/students/import/", {"file": f}, format="multipart")
        self.assertEqual(res.status_code, 400)

    def test_missing_headers(self):
        client = self.login_as(self.admin)
        res = self._upload(client, [("a", "b")], headers=("아무거나", "제목"))
        self.assertEqual(res.status_code, 400)

    def test_assistant_cannot_import(self):
        client = self.login_as(self.assistant_chem)
        res = self._upload(client, [("새학생", None, "010-5555-0001", None, None, None)])
        self.assertEqual(res.status_code, 403)

    def test_template_roundtrip(self):
        """내려받은 양식에 그대로 채워 올리면 등록된다."""
        client = self.login_as(self.teacher_chem)
        wb = load_workbook(io.BytesIO(client.get("/api/students/import-template/").content))
        ws = wb["학생등록"]
        ws["A2"], ws["B2"], ws["C2"], ws["D2"] = "양식학생", "혜성중", "010-7777-0001", "화학 심화반 (화학)"
        buf = io.BytesIO()
        wb.save(buf)
        f = SimpleUploadedFile("filled.xlsx", buf.getvalue(), content_type=XLSX)
        res = client.post("/api/students/import/", {"file": f, "commit": "true"}, format="multipart")
        self.assertEqual(res.status_code, 201, res.content)
        self.assertTrue(self.chem_class.students.filter(name="양식학생").exists())


class HelperTests(BaseAPITestCase):
    def test_normalize_phone(self):
        self.assertEqual(normalize_phone("010 1234 5678"), "010-1234-5678")
        self.assertEqual(normalize_phone(1012345678), "010-1234-5678")
        self.assertEqual(normalize_phone(1012345678.0), "010-1234-5678")
        self.assertIsNone(normalize_phone("011-123-4567"))

    def test_duplicate_class_names_get_distinct_labels(self):
        c2 = Class.objects.create(name="화학 심화반", subject=self.chem, day_of_week="FRIDAY")
        labels = class_labels([self.chem_class, c2])
        self.assertEqual(len(set(labels.values())), 2)
