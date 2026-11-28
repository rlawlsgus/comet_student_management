"""
학생 엑셀 일괄 등록.

흐름
1) 양식 내려받기: build_template(user)
   - "학생등록" 시트: 이름*, 학교, 학부모 연락처*, 수강반1~3 (수강반은 현재 반 목록 드롭다운)
   - 연락처 칸은 "텍스트" 서식이라 010 앞의 0 이 사라지지 않는다.
   - 드롭다운에는 이 사용자가 학생을 넣을 수 있는 반만 나온다 (선생님: 자기 과목 반).
2) 업로드 → 미리보기: parse_workbook(...) 이 행마다 상태를 돌려준다.
   - create  : 새 학생으로 등록
   - update  : 이미 있는 학생(이름+학부모 연락처 동일) → 엑셀의 반만 추가로 배정
   - skip    : 이미 있는 학생이고 추가할 반도 없음
   - error   : 필수값 누락, 연락처 형식 오류, 없는 반, 파일 안 중복 등 → 등록하지 않음
3) 확정: commit(...) — error/skip 행은 건너뛰고 나머지만 한 트랜잭션으로 저장.
"""

import io
import re
from dataclasses import dataclass, field

from django.db import transaction
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .. import access
from ..models import Class, Student

SHEET_NAME = "학생등록"
LIST_SHEET_NAME = "반목록"
CLASS_COLUMNS = 3
TEMPLATE_ROWS = 500
MAX_ROWS = 500
MAX_FILE_BYTES = 2 * 1024 * 1024

HEADERS = ["이름*", "학교", "학부모 연락처*"] + [f"수강반{i}" for i in range(1, CLASS_COLUMNS + 1)]

DAY_LABELS = {
    "MONDAY": "월",
    "TUESDAY": "화",
    "WEDNESDAY": "수",
    "THURSDAY": "목",
    "FRIDAY": "금",
    "SATURDAY": "토",
    "SUNDAY": "일",
}


class ImportFileError(Exception):
    """파일 자체를 읽을 수 없는 경우 (행 단위 오류가 아님)."""


# ---------------------------------------------------------------------------
# 반 표시 이름
# ---------------------------------------------------------------------------


def assignable_classes(user):
    """엑셀로 학생을 넣을 수 있는 반 (퇴원 반 제외)."""
    return (
        access.accessible_classes(user, Class.objects.select_related("subject"))
        .exclude(name=access.DISCHARGED_CLASS_NAME)
        .order_by("subject__name", "name", "id")
    )


def class_labels(classes):
    """
    반 → 드롭다운에 보일 이름. 기본은 "반이름 (과목)".
    같은 이름이 겹치면 요일/시간, 그래도 겹치면 #ID 를 붙여 항상 구별되게 한다.
    """
    classes = list(classes)

    def base(c):
        return f"{c.name} ({c.subject.name if c.subject else '과목없음'})"

    def with_time(c):
        day = DAY_LABELS.get(c.day_of_week or "", "")
        t = c.start_time.strftime("%H:%M") if c.start_time else ""
        return f"{base(c)} {day} {t}".rstrip()

    labels = {}
    counts = {}
    for c in classes:
        counts[base(c)] = counts.get(base(c), 0) + 1
    time_counts = {}
    for c in classes:
        if counts[base(c)] > 1:
            time_counts[with_time(c)] = time_counts.get(with_time(c), 0) + 1
    for c in classes:
        if counts[base(c)] == 1:
            labels[c.id] = base(c)
        elif time_counts[with_time(c)] == 1:
            labels[c.id] = with_time(c)
        else:
            labels[c.id] = f"{with_time(c)} #{c.id}"
    return labels


def _set_text(cell, value):
    """문자열을 항상 '글자'로 넣는다 (= 로 시작해도 수식으로 해석되지 않게)."""
    cell.value = value
    cell.data_type = "s"


# ---------------------------------------------------------------------------
# 1) 양식 만들기
# ---------------------------------------------------------------------------


def build_template(user) -> bytes:
    classes = list(assignable_classes(user))
    labels = class_labels(classes)

    wb = Workbook()
    ws = wb.active
    ws.title = SHEET_NAME

    header_fill = PatternFill("solid", fgColor="1976D2")
    for col, title in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=col)
        _set_text(cell, title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")
    ws.freeze_panes = "A2"

    widths = [14, 18, 18] + [28] * CLASS_COLUMNS
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width

    # 연락처: 텍스트 서식 (앞자리 0 보존)
    for row in range(2, TEMPLATE_ROWS + 2):
        ws.cell(row=row, column=3).number_format = "@"

    # 반 목록 시트 (숨김) + 수강반 드롭다운
    list_ws = wb.create_sheet(LIST_SHEET_NAME)
    _set_text(list_ws.cell(row=1, column=1), "반 목록 (수정하지 마세요)")
    for i, c in enumerate(classes, start=2):
        _set_text(list_ws.cell(row=i, column=1), labels[c.id])
    list_ws.column_dimensions["A"].width = 40
    list_ws.sheet_state = "hidden"

    if classes:
        first_class_col = get_column_letter(4)
        last_class_col = get_column_letter(3 + CLASS_COLUMNS)
        dv = DataValidation(
            type="list",
            formula1=f"='{LIST_SHEET_NAME}'!$A$2:$A${len(classes) + 1}",
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="수강반",
            error="목록에 있는 반만 선택할 수 있습니다.",
            promptTitle="수강반",
            prompt="목록에서 반을 선택하세요. 여러 반이면 수강반1~3 에 나눠 입력.",
            showInputMessage=True,
        )
        ws.add_data_validation(dv)
        dv.add(f"{first_class_col}2:{last_class_col}{TEMPLATE_ROWS + 1}")

    # 안내 시트
    guide = wb.create_sheet("안내")
    lines = [
        "학생 일괄 등록 양식 안내",
        "",
        "1. '학생등록' 시트의 2행부터 학생을 한 줄에 한 명씩 입력합니다. (최대 500명)",
        "2. 이름*, 학부모 연락처* 는 필수입니다. 연락처는 010-1234-5678 또는 01012345678 형식.",
        "3. 수강반은 칸을 누르면 나오는 목록에서 고릅니다. 여러 반을 들으면 수강반1~3 에 나눠 입력하세요.",
        "4. 이미 등록된 학생(이름+학부모 연락처가 같음)은 새로 만들지 않고, 적은 반만 추가로 배정합니다.",
        "5. 업로드하면 먼저 미리보기가 나오고, '등록' 을 눌러야 실제로 저장됩니다.",
        "6. 이 양식은 내려받은 시점의 반 목록을 담고 있습니다. 반이 바뀌었으면 양식을 다시 받으세요.",
    ]
    for i, line in enumerate(lines, start=1):
        _set_text(guide.cell(row=i, column=1), line)
    guide["A1"].font = Font(bold=True, size=13)
    guide.column_dimensions["A"].width = 100

    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 2) 읽기 + 검사
# ---------------------------------------------------------------------------


@dataclass
class RowResult:
    row: int
    name: str = ""
    school: str = ""
    parent_phone: str = ""
    class_ids: list = field(default_factory=list)
    class_names: list = field(default_factory=list)
    status: str = "create"  # create | update | skip | error
    messages: list = field(default_factory=list)
    student_id: int | None = None
    new_class_ids: list = field(default_factory=list)

    def error(self, message):
        self.status = "error"
        self.messages.append(message)

    def as_dict(self):
        return {
            "row": self.row,
            "name": self.name,
            "school": self.school,
            "parent_phone": self.parent_phone,
            "classes": self.class_names,
            "status": self.status,
            "messages": self.messages,
            "student_id": self.student_id,
        }


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def normalize_phone(value):
    """엑셀에서 읽은 연락처 → 010-0000-0000. 형식이 틀리면 None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        # 숫자 서식으로 입력돼 앞자리 0 이 사라진 경우 (1012345678 → 01012345678)
        digits = str(int(value))
    else:
        digits = re.sub(r"\D", "", str(value))
    if len(digits) == 10 and digits.startswith("10"):
        digits = "0" + digits
    if len(digits) != 11 or not digits.startswith("010"):
        return None
    return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"


def _header_key(text):
    t = re.sub(r"[\s*]", "", _cell_text(text))
    if t == "이름":
        return "name"
    if t == "학교":
        return "school"
    if t in ("학부모연락처", "학부모전화번호", "부모님연락처", "부모님전화번호", "연락처"):
        return "parent_phone"
    if t.startswith("수강반") or t == "반":
        return "class"
    return None


def _open_sheet(uploaded_file):
    if uploaded_file is None:
        raise ImportFileError("엑셀 파일을 선택해주세요.")
    name = (getattr(uploaded_file, "name", "") or "").lower()
    if not name.endswith(".xlsx"):
        raise ImportFileError("엑셀(.xlsx) 파일만 업로드할 수 있습니다.")
    if uploaded_file.size > MAX_FILE_BYTES:
        raise ImportFileError("파일이 너무 큽니다. (최대 2MB)")
    try:
        wb = load_workbook(uploaded_file, read_only=True, data_only=True)
    except Exception:
        raise ImportFileError("엑셀 파일을 읽을 수 없습니다. 양식 파일(.xlsx)이 맞는지 확인해주세요.")
    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.worksheets[0]
    return wb, ws


def parse_workbook(uploaded_file, user):
    """엑셀 → (행 결과 목록, 요약). 저장하지 않는다."""
    wb, ws = _open_sheet(uploaded_file)
    try:
        rows = ws.iter_rows(values_only=True)
        header = next(rows, None)
        if not header:
            raise ImportFileError("첫 줄(제목 줄)이 비어 있습니다. 양식 파일을 사용해주세요.")

        columns = {}
        class_cols = []
        for idx, title in enumerate(header):
            key = _header_key(title)
            if key == "class":
                class_cols.append(idx)
            elif key and key not in columns:
                columns[key] = idx
        if "name" not in columns or "parent_phone" not in columns:
            raise ImportFileError("'이름', '학부모 연락처' 제목 줄을 찾을 수 없습니다. 양식 파일을 사용해주세요.")

        def get(values, key):
            idx = columns.get(key)
            return values[idx] if idx is not None and idx < len(values) else None

        classes = list(assignable_classes(user))
        labels = class_labels(classes)
        by_label = {label: cid for cid, label in labels.items()}
        # 사용자가 직접 입력한 경우: 반 이름이 하나뿐이면 이름만으로도 인정
        name_counts = {}
        for c in classes:
            name_counts[c.name] = name_counts.get(c.name, 0) + 1
        by_plain_name = {c.name: c.id for c in classes if name_counts[c.name] == 1}

        results = []
        seen = {}
        data_rows = 0
        for row_number, values in enumerate(rows, start=2):
            values = values or ()
            if all(_cell_text(v) == "" for v in values):
                continue
            data_rows += 1
            if data_rows > MAX_ROWS:
                raise ImportFileError(f"한 번에 최대 {MAX_ROWS}명까지 등록할 수 있습니다.")

            r = RowResult(row=row_number)
            r.name = _cell_text(get(values, "name"))
            r.school = _cell_text(get(values, "school"))
            raw_phone = get(values, "parent_phone")

            if not r.name:
                r.error("이름이 비어 있습니다.")
            elif len(r.name) < 2 or len(r.name) > 100:
                r.error("이름은 2~100자여야 합니다.")
            if len(r.school) > 100:
                r.error("학교 이름은 100자 이하여야 합니다.")

            phone = normalize_phone(raw_phone)
            if not _cell_text(raw_phone):
                r.error("학부모 연락처가 비어 있습니다.")
            elif phone is None:
                r.error(f"학부모 연락처 형식이 올바르지 않습니다: {_cell_text(raw_phone)}")
            r.parent_phone = phone or _cell_text(raw_phone)

            for idx in class_cols:
                label = _cell_text(values[idx]) if idx < len(values) else ""
                if not label:
                    continue
                cid = by_label.get(label) or by_plain_name.get(label)
                if cid is None:
                    r.error(f"수강반 '{label}' 을(를) 찾을 수 없거나 배정 권한이 없습니다.")
                    continue
                if cid not in r.class_ids:
                    r.class_ids.append(cid)
                    r.class_names.append(labels[cid])

            if r.status != "error":
                key = (r.name, r.parent_phone)
                if key in seen:
                    r.error(f"파일 안에서 {seen[key]}행과 중복됩니다.")
                else:
                    seen[key] = row_number
            results.append(r)

        _mark_existing(results, user)
        summary = {
            "total": len(results),
            "create": sum(r.status == "create" for r in results),
            "update": sum(r.status == "update" for r in results),
            "skip": sum(r.status == "skip" for r in results),
            "error": sum(r.status == "error" for r in results),
        }
        return results, summary
    finally:
        wb.close()


def _mark_existing(results, user):
    """
    이미 있는 학생(이름+연락처)은 새로 만들지 않고 반만 추가.
    단, 선생님이 볼 수 없는(다른 과목 전용) 학생이면 자기 반에 끌어올 수 없으므로 오류.
    """
    candidates = [r for r in results if r.status == "create"]
    if not candidates:
        return
    existing = {
        (s.name, s.parent_phone): s
        for s in Student.objects.filter(
            name__in={r.name for r in candidates},
            parent_phone__in={r.parent_phone for r in candidates},
        ).prefetch_related("classes")
    }
    visible = set(
        access.accessible_students(user)
        .filter(id__in=[s.id for s in existing.values()])
        .values_list("id", flat=True)
    )
    for r in candidates:
        student = existing.get((r.name, r.parent_phone))
        if student is None:
            continue
        if student.id not in visible:
            r.error("이미 다른 과목에 등록된 학생입니다. 반 배정은 관리자에게 요청해주세요.")
            continue
        r.student_id = student.id
        current = {c.id for c in student.classes.all()}
        r.new_class_ids = [cid for cid in r.class_ids if cid not in current]
        if r.new_class_ids:
            r.status = "update"
            r.messages.append("이미 등록된 학생입니다. 적은 반만 추가로 배정합니다.")
        else:
            r.status = "skip"
            r.messages.append("이미 등록된 학생이고 추가할 반이 없습니다.")


# ---------------------------------------------------------------------------
# 3) 저장
# ---------------------------------------------------------------------------


def commit(results):
    """error/skip 이 아닌 행을 저장한다. 결과 요약을 돌려준다."""
    created = updated = 0
    with transaction.atomic():
        for r in results:
            if r.status == "create":
                student = Student.objects.create(
                    name=r.name, parent_phone=r.parent_phone, school=r.school or None
                )
                if r.class_ids:
                    student.classes.set(r.class_ids)
                r.student_id = student.id
                created += 1
            elif r.status == "update":
                Student.objects.get(id=r.student_id).classes.add(*r.new_class_ids)
                updated += 1
    return {"created": created, "updated": updated}
