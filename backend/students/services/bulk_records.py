"""
출석·시험 일괄 입력.

요청 형식 (POST /api/attendances/bulk/):
{
  "class_info": 3, "date": "2026-03-02", "class_type": "REGULAR", "content": "수업 내용",
  "on_conflict": "skip" | "overwrite",   # 같은 학생·같은 반·같은 날 출석이 이미 있을 때
  "dry_run": true | false,               # true 면 결과만 계산하고 저장하지 않음 (미리보기)
  "exams": [ {"key": "e1", "name": "1주차 복습", "category": "REVIEW", "max_score": 100}, ... ],
  "records": [
    {"student": 10, "status": "present" | "late" | "absent",
     "homework_completion": 100, "homework_accuracy": 90,
     "exams": {"e1": {"result": "scored" | "unsubmitted" | "not_taken",
                      "score": 85, "grade": "A", "comment": "..."}}}
  ]
}

경우별 처리
- 결석(absent): 출석·시험 기록을 만들지 않는다. 이미 있는 기록도 지우지 않는다.
- 출석/지각: 출석 기록 생성 (지각은 is_late=True)
- 시험별
  - scored      : 점수(또는 등급) 기록
  - unsubmitted : 미제출로 기록 (기존 화면과 같은 규칙: 점수형 0점, 등급형 F, is_unsubmitted=True)
  - not_taken   : 이 시험은 안 봄 → 기록하지 않음
- 이미 출석 기록이 있을 때
  - skip      : 그 학생은 출석·시험 모두 건드리지 않음
  - overwrite : 출석 내용을 새 값으로 바꾸고, 같은 이름+종류 시험은 새 점수로 바꾸며, 없던 시험은 추가.
                not_taken 인 시험은 기존 기록을 그대로 둔다 (지우지 않음).
- 선택한 반에 다니지 않는 학생은 기본적으로 오류. (보강 등으로 일부러 넣을 때는
  그 학생 줄에 "allow_not_enrolled": true — 화면에서는 반 밖 학생의 출석을 직접 고르면 붙는다)
- 한 학생이라도 오류가 있으면 아무것도 저장하지 않고 학생별 오류를 돌려준다.
"""

from datetime import date

from django.db import transaction
from rest_framework import serializers

from .. import access
from ..models import Attendance, Class, Exam, Student
from ..serializers import AttendanceSerializer, ExamSerializer

MAX_RECORDS = 300
MAX_EXAMS = 10
STATUSES = ("present", "late", "absent")
RESULTS = ("scored", "unsubmitted", "not_taken")
SCORE_CATEGORIES = (Exam.Category.REVIEW, Exam.Category.SCHOOL, Exam.Category.MOCK)
GRADE_CATEGORIES = (Exam.Category.ESSAY, Exam.Category.ORAL)


class BulkInputError(Exception):
    def __init__(self, detail):
        super().__init__(str(detail))
        self.detail = detail


class _Rollback(Exception):
    pass


def _flatten_errors(detail):
    if isinstance(detail, dict):
        out = []
        for key, value in detail.items():
            for msg in _flatten_errors(value):
                out.append(msg if key in ("non_field_errors", "detail") else f"{key}: {msg}")
        return out
    if isinstance(detail, (list, tuple)):
        out = []
        for v in detail:
            out.extend(_flatten_errors(v))
        return out
    return [str(detail)]


def _validate_header(data, user):
    errors = []
    try:
        class_obj = Class.objects.select_related("subject").get(id=int(data.get("class_info")))
    except (Class.DoesNotExist, TypeError, ValueError):
        raise BulkInputError("반을 선택해주세요.")
    if not access.can_access_class(user, class_obj):
        raise BulkInputError("자신의 과목 반에만 일괄 입력할 수 있습니다.")

    if data.get("class_type") not in Attendance.ClassType.values:
        errors.append("수업 종류가 올바르지 않습니다.")
    try:
        date.fromisoformat(str(data.get("date")))
    except ValueError:
        errors.append("날짜를 YYYY-MM-DD 형식으로 입력해주세요.")
    if not str(data.get("content") or "").strip():
        errors.append("수업 내용을 입력해주세요.")
    on_conflict = data.get("on_conflict", "skip")
    if on_conflict not in ("skip", "overwrite"):
        errors.append("on_conflict 는 skip 또는 overwrite 여야 합니다.")

    exams = data.get("exams") or []
    records = data.get("records") or []
    if not isinstance(exams, list) or len(exams) > MAX_EXAMS:
        errors.append(f"시험은 최대 {MAX_EXAMS}개까지 입력할 수 있습니다.")
        exams = []
    if not isinstance(records, list) or not records:
        errors.append("입력할 학생이 없습니다.")
        records = []
    elif len(records) > MAX_RECORDS:
        errors.append(f"한 번에 최대 {MAX_RECORDS}명까지 입력할 수 있습니다.")
    # 형식이 틀린 요청은 500 이 아니라 400 으로
    if any(not isinstance(e, dict) for e in exams):
        errors.append("시험 정보 형식이 올바르지 않습니다.")
        exams = []
    if any(not isinstance(r, dict) or not isinstance(r.get("exams") or {}, dict) for r in records):
        errors.append("학생별 입력 형식이 올바르지 않습니다.")
        records = []

    exam_defs = {}
    for i, e in enumerate(exams, start=1):
        key = str(e.get("key") or i)
        name = (e.get("name") or "").strip()
        category = e.get("category")
        if not name:
            errors.append(f"{i}번째 시험의 이름을 입력해주세요.")
        if category not in Exam.Category.values:
            errors.append(f"{i}번째 시험의 종류가 올바르지 않습니다.")
        if key in exam_defs:
            errors.append(f"시험 key '{key}' 가 중복됩니다.")
        if any(d["name"] == name and d["category"] == category for d in exam_defs.values()):
            errors.append(f"같은 시험('{name}')이 두 번 들어 있습니다.")
        max_score = e.get("max_score")
        if category in SCORE_CATEGORIES:
            try:
                max_score = float(max_score) if max_score not in (None, "") else (50 if category == Exam.Category.MOCK else None)
            except (TypeError, ValueError):
                max_score = None
            if not max_score or max_score <= 0:
                errors.append(f"'{name}' 의 만점을 입력해주세요.")
        else:
            max_score = None
        exam_defs[key] = {"name": name, "category": category, "max_score": max_score}

    if errors:
        raise BulkInputError(errors)
    return class_obj, on_conflict, exam_defs, records


def _exam_payload(exam_def, entry):
    """시험 한 칸 → ExamSerializer 입력 (None 이면 기록 안 함)."""
    if entry is not None and not isinstance(entry, dict):
        raise serializers.ValidationError(f"'{exam_def['name']}' 입력 형식이 올바르지 않습니다.")
    entry = entry or {}
    result = entry.get("result", "not_taken")
    if result not in RESULTS:
        raise serializers.ValidationError(f"'{exam_def['name']}' 결과 값이 올바르지 않습니다.")
    if result == "not_taken":
        return None

    category = exam_def["category"]
    payload = {
        "name": exam_def["name"],
        "category": category,
        "comment": (entry.get("comment") or "").strip() or None,
        "is_unsubmitted": result == "unsubmitted",
    }
    if category in SCORE_CATEGORIES:
        payload["max_score"] = exam_def["max_score"]
        payload["score"] = 0 if result == "unsubmitted" else entry.get("score")
        if payload["score"] in (None, ""):
            raise serializers.ValidationError(f"'{exam_def['name']}' 점수를 입력하거나 미응시/미제출을 선택해주세요.")
        payload["grade"] = None
    else:
        payload["grade"] = "F" if result == "unsubmitted" else entry.get("grade")
        if not payload["grade"]:
            raise serializers.ValidationError(f"'{exam_def['name']}' 등급을 입력하거나 미응시/미제출을 선택해주세요.")
        payload["score"] = None
        payload["max_score"] = None
    return payload


def bulk_record(data, request):
    """
    일괄 입력 실행. (결과 dict, 오류 여부) 를 돌려준다.
    오류가 있거나 dry_run 이면 저장하지 않는다.
    """
    user = request.user
    class_obj, on_conflict, exam_defs, records = _validate_header(data, user)
    dry_run = str(data.get("dry_run", "")).lower() in ("1", "true", "yes")
    context = {"request": request}

    try:
        student_ids = [int(r.get("student")) for r in records]
    except (TypeError, ValueError):
        raise BulkInputError("학생 ID 형식이 올바르지 않습니다.")
    if len(set(student_ids)) != len(student_ids):
        raise BulkInputError("같은 학생이 두 번 들어 있습니다.")

    students = {s.id: s for s in access.accessible_students(user).filter(id__in=student_ids)}
    # 선택한 반에 다니는 학생 (다니지 않는 학생은 "allow_not_enrolled" 를 명시해야 입력됨)
    enrolled = set(class_obj.students.filter(id__in=student_ids).values_list("id", flat=True))
    existing = {
        a.student_id: a
        for a in Attendance.objects.filter(
            class_info=class_obj, date=data.get("date"), student_id__in=student_ids
        ).order_by("id")
    }
    existing_exams = {}
    for e in Exam.objects.filter(attendance__in=list(existing.values())):
        existing_exams.setdefault((e.attendance_id, e.name, e.category), e)

    summary = {
        "attendance_created": 0,
        "attendance_updated": 0,
        "skipped_existing": 0,
        "absent": 0,
        "exams_created": 0,
        "exams_updated": 0,
        "exams_not_taken": 0,
    }
    rows = []
    has_error = False

    try:
        with transaction.atomic():
            for rec, sid in zip(records, student_ids):
                row = {"student": sid, "name": "", "action": "", "exams": {}, "errors": []}
                rows.append(row)
                student = students.get(sid)
                if student is None:
                    row["errors"].append("접근 권한이 없거나 없는 학생입니다.")
                    has_error = True
                    continue
                row["name"] = student.name

                status_value = rec.get("status", "present")
                if status_value not in STATUSES:
                    row["errors"].append("출석 상태가 올바르지 않습니다.")
                    has_error = True
                    continue
                if status_value == "absent":
                    row["action"] = "absent"
                    summary["absent"] += 1
                    continue

                if sid not in enrolled and not rec.get("allow_not_enrolled"):
                    row["errors"].append(
                        "선택한 반 학생이 아닙니다. 결석으로 두거나, 반 밖 학생도 입력하려면 직접 출석을 골라주세요."
                    )
                    has_error = True
                    continue

                attendance = existing.get(sid)
                if attendance is not None and on_conflict == "skip":
                    row["action"] = "skipped_existing"
                    summary["skipped_existing"] += 1
                    continue

                att_data = {
                    "student": sid,
                    "class_info": class_obj.id,
                    "date": data.get("date"),
                    "class_type": data.get("class_type"),
                    "content": data.get("content") or "",
                    "is_late": status_value == "late",
                    "homework_completion": rec.get("homework_completion", 100),
                    "homework_accuracy": rec.get("homework_accuracy", 100),
                }
                att_serializer = AttendanceSerializer(attendance, data=att_data, context=context)
                if not att_serializer.is_valid():
                    row["errors"].extend(_flatten_errors(att_serializer.errors))
                    has_error = True
                    continue
                attendance_was_new = attendance is None
                attendance = att_serializer.save()
                row["action"] = "created" if attendance_was_new else "updated"
                summary["attendance_created" if attendance_was_new else "attendance_updated"] += 1

                entries = rec.get("exams") or {}
                for key, exam_def in exam_defs.items():
                    try:
                        payload = _exam_payload(exam_def, entries.get(key))
                    except serializers.ValidationError as exc:
                        row["errors"].extend(_flatten_errors(exc.detail))
                        has_error = True
                        continue
                    if payload is None:
                        row["exams"][key] = "not_taken"
                        summary["exams_not_taken"] += 1
                        continue
                    payload["attendance"] = attendance.id
                    current = (
                        None
                        if attendance_was_new
                        else existing_exams.get((attendance.id, exam_def["name"], exam_def["category"]))
                    )
                    exam_serializer = ExamSerializer(current, data=payload, context=context)
                    if not exam_serializer.is_valid():
                        row["errors"].extend(
                            f"{exam_def['name']}: {m}" for m in _flatten_errors(exam_serializer.errors)
                        )
                        has_error = True
                        continue
                    exam_serializer.save()
                    row["exams"][key] = "created" if current is None else "updated"
                    summary["exams_created" if current is None else "exams_updated"] += 1

            if has_error or dry_run:
                raise _Rollback()
    except _Rollback:
        pass

    return {
        "summary": summary,
        "rows": rows,
        "saved": not (has_error or dry_run),
        "dry_run": dry_run,
    }, has_error
