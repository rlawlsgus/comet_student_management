"""
카카오 알림톡: 알림 종류 정의 + 미리보기 + 발송 흐름.

구조
- NotificationKind: 알림 "종류" 하나를 정의한다.
    - code / template_setting : 발송 이력 종류, 비즈엠 템플릿 ID 설정 이름
    - render(data)            : 실제로 나갈 문자 (미리보기와 발송이 같은 함수를 쓴다)
    - build...(user, ...)     : 권한 확인 + 보낼 메시지 만들기
    - on_success(message)     : 발송 성공 후 처리 (예: 보강 안내 기록 저장)
  새 알림(예: 공지)은 NotificationKind 를 하나 더 만들고 KINDS 에 등록하면 된다.
- OutgoingMessage: 보낼 메시지 1건 (받는 학생, 실제 문자, 지문 등)
- preview_items(): 미리보기 응답 (실제 문자 + 지문 + 이미 보냈는지)
- deliver(): 중복 확인 → 미리보기와 같은지 확인 → 발송 → 이력 저장

"미리보기와 같은지" 확인
- 미리보기 응답의 fingerprint 를 발송 요청에 expected_fingerprints 로 같이 보내면,
  그 사이 점수·출석 등이 바뀌어 문자가 달라진 건은 보내지 않고 "다시 확인" 으로 돌려준다.
  (반 평균/최고점처럼 다른 학생 때문에 바뀌는 숫자는 지문에서 제외)
"""

from collections import defaultdict
from dataclasses import dataclass, field

from django.conf import settings
from django.db.models import Avg, Max

from .. import access
from ..models import Attendance, Exam, NotificationLog, Student, SupplementaryRecord
from . import notification_dedup as dedup
from .alimtalk import BLOCKED, INVALID_PAYLOAD, AlimtalkService

SUPPLEMENTARY_DATE_MAX = 100  # SupplementaryRecord.date_info max_length
SUPPLEMENTARY_CONTENT_MAX = 1000

# deliver() 결과 코드
SENT = "sent"
FAILED = "failed"
SKIPPED = "skipped"
ALREADY_SENT = "ALREADY_SENT"
CHANGED = "CHANGED"
SENDING = "SENDING"


class NotificationError(Exception):
    """요청을 처리할 수 없음 (400/404 등)."""

    def __init__(self, detail, status=400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


@dataclass
class OutgoingMessage:
    kind: "NotificationKind"
    key: str  # 화면과 주고받는 식별자 (보고서: 출석 ID, 보강: supp-학생ID)
    student_id: int
    student_name: str
    recipient: str  # 학부모 전화번호
    data: dict  # 미리보기 화면용 데이터 (기존 응답 형태 유지)
    text: str = ""
    fingerprint: str = ""
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.text:
            self.text = self.kind.render(self.data)
        self.fingerprint = dedup.fingerprint(self.text)


@dataclass
class Outcome:
    message: OutgoingMessage
    result: str  # sent | failed | skipped
    code: str | None = None  # 실패 코드 또는 건너뛴 이유 코드
    reason: str = ""
    previous: NotificationLog | None = None


# ---------------------------------------------------------------------------
# 알림 종류
# ---------------------------------------------------------------------------


class NotificationKind:
    code = ""
    label = ""
    template_setting = ""

    @property
    def template_id(self):
        return getattr(settings, self.template_setting, "")

    def render(self, data) -> str:
        raise NotImplementedError

    def on_success(self, message: OutgoingMessage):
        """발송 성공 후 처리 (기본: 없음)."""


class ReportKind(NotificationKind):
    """수업 결과 보고서 (출석 기록 1건 = 보고서 1건)."""

    code = NotificationLog.Type.REPORT
    label = "수업 결과 보고서"
    template_setting = "BIZM_REPORT_TEMPLATE_ID"

    def _messages(self, attendances, use_subject_average):
        data_by_att = build_report_data(attendances, use_subject_average)
        return [
            OutgoingMessage(
                kind=self,
                key=str(att.id),
                student_id=att.student_id,
                student_name=att.student.name,
                recipient=att.student.parent_phone,
                data=data_by_att[att.id],
            )
            for att in attendances
        ]

    def _attendances(self, user):
        return access.accessible_attendances(
            user, Attendance.objects.select_related("student", "class_info__subject")
        )

    def for_attendance(self, user, student_id, attendance_id, use_subject_average=False):
        try:
            att = self._attendances(user).get(id=int(attendance_id), student_id=int(student_id))
        except (Attendance.DoesNotExist, TypeError, ValueError):
            # 다른 과목 기록이거나 없는 기록 — 존재 여부를 구분해서 알려주지 않는다
            raise NotificationError("데이터를 찾을 수 없습니다.", 404)
        return self._messages([att], use_subject_average)[0]

    def for_date(self, user, student_ids, target_date, use_subject_average=False):
        """학생들의 그날 출석 기록 (학생당 첫 번째, 접근 가능한 반만) → 요청한 학생 순서대로."""
        allowed = access.accessible_students(user).filter(id__in=student_ids).values("id")
        first_by_student = {}
        for att in (
            self._attendances(user)
            .filter(student_id__in=allowed, date=target_date)
            .order_by("student_id", "id")
        ):
            first_by_student.setdefault(att.student_id, att)
        ordered = [first_by_student[s] for s in dict.fromkeys(student_ids) if s in first_by_student]
        return self._messages(ordered, use_subject_average)

    def render(self, data) -> str:
        st_name = data["student"]["name"]
        att = data["attendance"]
        class_type_info = f"{att.get('subject_display', '미지정')} - {att['class_type_display']}"

        exam_lines = []
        for e in data["exams"]:
            if e.get("is_unsubmitted"):
                line = f"- {e['name']}: 미제출"
            elif e["score"] is not None:
                avg = _num(e["class_average"]) if e.get("class_average") else "-"
                high = _num(e["class_max_score"]) if e.get("class_max_score") else "-"
                avg_label = e.get("average_label", "반 평균")
                line = (
                    f"- {e['name']}: {_num(e['score'])}점 / {_num(e['max_score'])}점\n"
                    f"  ({avg_label}: {avg}점 / 최고: {high}점)"
                )
            elif e["grade"]:
                line = f"- {e['name']}: {e['grade']} 등급"
            else:
                line = f"- {e['name']}: 평가 완료"
            if e.get("comment"):
                line += f"\n  (코멘트: {e['comment']})"
            exam_lines.append(line)

        exam_details = "\n".join(exam_lines) if exam_lines else "진행된 테스트가 없습니다."

        return f"""{st_name} 학생 수업 결과 보고서

■ 수업 일시: {att['date']}
■ 수업 종류: {class_type_info}
■ 출석 상태: {'지각' if att['is_late'] else '출석'}
■ 숙제 이행도: {att['homework_completion']}%
■ 숙제 정확도: {att['homework_accuracy']}%

■ 수업 내용:
{att['content'] or '내용 없음'}

■ 테스트 상세 결과:
{exam_details}"""


class SupplementaryKind(NotificationKind):
    """보강 수업 안내 (선생님이 직접 쓴 일시·내용)."""

    code = NotificationLog.Type.SUPPLEMENTARY
    label = "보강 안내"
    template_setting = "BIZM_SUPPLEMENTARY_TEMPLATE_ID"

    def for_student(self, user, student_id, date_info, content):
        date_info = (date_info or "").strip()
        content = (content or "").strip()
        if not all([student_id, date_info, content]):
            raise NotificationError("필수 데이터가 누락되었습니다.")
        if len(date_info) > SUPPLEMENTARY_DATE_MAX:
            raise NotificationError(f"보강 일시는 {SUPPLEMENTARY_DATE_MAX}자 이하로 입력해주세요.")
        if len(content) > SUPPLEMENTARY_CONTENT_MAX:
            raise NotificationError(f"보강 내용은 {SUPPLEMENTARY_CONTENT_MAX}자 이하로 입력해주세요.")
        try:
            student = access.accessible_students(user).get(id=int(student_id))
        except (Student.DoesNotExist, TypeError, ValueError):
            raise NotificationError("학생을 찾을 수 없습니다.", 404)

        return OutgoingMessage(
            kind=self,
            key=f"supp-{student.id}",
            student_id=student.id,
            student_name=student.name,
            recipient=student.parent_phone,
            data={
                "student_name": student.name,
                "parent_phone": student.parent_phone,
                "supplementary_date": date_info,
                "supplementary_content": content,
            },
            extra={"student": student},
        )

    def render(self, data) -> str:
        return f"""{data['student_name']} 학생 보강 수업 안내

■ 보강 일시: {data['supplementary_date']}

■ 보강 내용:
{data['supplementary_content']}

늦지 않게 보내주세요"""

    def on_success(self, message):
        SupplementaryRecord.objects.create(
            student=message.extra["student"],
            date_info=message.data["supplementary_date"],
            content=message.data["supplementary_content"],
        )


def _num(value):
    """점수 표기: 80.0 → 80, 17.5 → 17.5, 72.333 → 72.3"""
    if value is None:
        return "-"
    value = round(float(value), 1)
    return str(int(value)) if value.is_integer() else str(value)


REPORT = ReportKind()
SUPPLEMENTARY = SupplementaryKind()
KINDS = {kind.code: kind for kind in (REPORT, SUPPLEMENTARY)}


# ---------------------------------------------------------------------------
# 미리보기 / 발송
# ---------------------------------------------------------------------------


def _previous(messages):
    """{(학생ID, 지문): 이전 발송 로그} — 종류별로 한 번씩 조회."""
    found = {}
    by_kind = defaultdict(list)
    for m in messages:
        by_kind[m.kind.code].append(m)
    for code, items in by_kind.items():
        prev = dedup.previous_sends({m.student_id for m in items}, code)
        for m in items:
            log = prev.get((m.student_id, m.fingerprint))
            if log is not None:
                found[(code, m.student_id, m.fingerprint)] = log
    return found


def previous_for(previous, message):
    return previous.get((message.kind.code, message.student_id, message.fingerprint))


def preview_items(messages):
    """미리보기 응답: 기존 데이터 + 실제 문자 + 지문 + 이미 보냈는지."""
    previous = _previous(messages)
    return [
        {
            **m.data,
            "key": m.key,
            "message": m.text,
            "fingerprint": m.fingerprint,
            "already_sent": dedup.describe(previous_for(previous, m)),
        }
        for m in messages
    ]


def deliver(user, messages, resend=False, expected=None, client=None):
    """
    메시지들을 보낸다. 메시지마다 Outcome 을 돌려준다.
    - expected: {key: fingerprint} (미리보기 때 받은 값). 주어지면 다른 건/없던 건은 보내지 않음.
    - resend: True 면 같은 내용으로 이미 보낸 건도 보냄.
    """
    client = client or AlimtalkService()
    previous = _previous(messages)
    outcomes = {}
    to_send = []
    locked = []

    for m in messages:
        prev = previous_for(previous, m)
        if expected is not None and expected.get(m.key) != m.fingerprint:
            outcomes[m.key] = Outcome(
                m, SKIPPED, CHANGED, "미리보기 이후 내용이 바뀌었습니다. 다시 확인해주세요."
            )
        elif prev is not None and not resend:
            outcomes[m.key] = Outcome(m, SKIPPED, ALREADY_SENT, dedup.duplicate_message(prev), prev)
        elif not dedup.acquire(m.student_id, m.kind.code, m.fingerprint):
            outcomes[m.key] = Outcome(m, SKIPPED, SENDING, "지금 다른 요청에서 보내는 중입니다.")
        else:
            locked.append(m)
            payload = client.make_payload(m.recipient, m.kind.template_id, m.text)
            if payload is None:
                outcomes[m.key] = Outcome(m, FAILED, INVALID_PAYLOAD, "학부모 전화번호가 없습니다.")
            else:
                to_send.append((m, payload))

    try:
        codes = client.send_payloads([p for _, p in to_send]) if to_send else []
        for (m, _), code in zip(to_send, codes):
            outcomes[m.key] = Outcome(m, SENT) if code is None else Outcome(
                m, FAILED, code, failure_detail(code)
            )

        logs = []
        for m in locked:
            o = outcomes[m.key]
            logs.append(
                NotificationLog(
                    sender=user,
                    student_id=m.student_id,
                    type=m.kind.code,
                    content=m.text,
                    status="SUCCESS" if o.result == SENT else "FAILED",
                    error_code=(o.code or None) and str(o.code)[:10],
                )
            )
        NotificationLog.objects.bulk_create(logs)
        for m in locked:
            if outcomes[m.key].result == SENT:
                m.kind.on_success(m)
    finally:
        for m in locked:
            dedup.release(m.student_id, m.kind.code, m.fingerprint)

    return [outcomes[m.key] for m in messages]


def failure_detail(code):
    if code == BLOCKED:
        return "사용자가 알림톡을 차단했습니다."
    if code == INVALID_PAYLOAD:
        return "학부모 전화번호가 없습니다."
    return "발송 실패"


# ---------------------------------------------------------------------------
# 수업 결과 보고서 데이터 (출석 여러 건을 쿼리 몇 번으로 처리)
# ---------------------------------------------------------------------------


def build_report_data(attendances, use_subject_average=False):
    """
    출석 기록 목록 → {attendance_id: 알림톡 데이터}.
    attendances 는 student, class_info__subject 가 select_related 된 상태여야 한다.

    시험 평균/최고점은 시험(이름+만점+종류) 기준으로
    - use_subject_average=False: 같은 반 안에서
    - use_subject_average=True : 같은 과목의 모든 반에서
    """
    att_ids = [a.id for a in attendances]
    exams_by_att = defaultdict(list)
    for e in Exam.objects.filter(attendance_id__in=att_ids).order_by("id"):
        exams_by_att[e.attendance_id].append(e)

    def group_key(att):
        if use_subject_average and att.class_info and att.class_info.subject_id:
            return ("subject", att.class_info.subject_id)
        if att.class_info_id:
            return ("class", att.class_info_id)
        return None

    needed = defaultdict(set)
    for att in attendances:
        key = group_key(att)
        if key is None:
            continue
        for e in exams_by_att[att.id]:
            if e.score is not None and e.max_score:
                needed[key].add((e.name, e.max_score, e.category))

    stats = {}
    for kind in ("class", "subject"):
        group_ids = [gid for (k, gid) in needed if k == kind]
        if not group_ids:
            continue
        names = {name for (k, gid), exams in needed.items() if k == kind for (name, _, _) in exams}
        field_name = (
            "attendance__class_info_id" if kind == "class" else "attendance__class_info__subject_id"
        )
        rows = (
            Exam.objects.filter(**{f"{field_name}__in": group_ids}, name__in=names)
            .exclude(score__isnull=True)
            .values(field_name, "name", "max_score", "category")
            .annotate(avg=Avg("score"), high=Max("score"))
        )
        for r in rows:
            stats[((kind, r[field_name]), r["name"], r["max_score"], r["category"])] = {
                "avg": r["avg"] or 0,
                "high": r["high"] or 0,
            }

    result = {}
    for att in attendances:
        key = group_key(att)
        exams = []
        for e in exams_by_att[att.id]:
            s = stats.get((key, e.name, e.max_score, e.category), {}) if key else {}
            exams.append(
                {
                    "name": e.name,
                    "score": e.score,
                    "max_score": e.max_score,
                    "grade": e.grade,
                    "comment": e.comment,
                    "is_unsubmitted": e.is_unsubmitted,
                    "class_average": s.get("avg", 0),
                    "class_max_score": s.get("high", 0),
                    "average_label": "전체 평균" if use_subject_average else "반 평균",
                    "category_display": e.get_category_display(),
                }
            )

        student = att.student
        result[att.id] = {
            "student": {"id": student.id, "name": student.name, "parent_phone": student.parent_phone},
            "attendance": {
                "id": att.id,
                "date": att.date.strftime("%Y-%m-%d"),
                "class_type_display": att.get_class_type_display(),
                "subject_display": (
                    att.class_info.subject.name
                    if att.class_info and att.class_info.subject
                    else "미지정"
                ),
                "content": att.content,
                "is_late": att.is_late,
                "homework_completion": att.homework_completion,
                "homework_accuracy": att.homework_accuracy,
            },
            "exams": exams,
        }
    return result
