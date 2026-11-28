"""
[스키마 변경 — 선택 사항, 운영 DB 백업 후 적용]

자주 쓰는 조회(학생+날짜, 반+날짜 범위, 발송 이력 정렬)에 인덱스를 추가한다.
- 데이터를 바꾸거나 지우지 않고 인덱스만 추가한다.
- 모델(models.py)은 바꾸지 않는 "DB 전용" 작업이라 이후 makemigrations 에 영향이 없다.

적용 방법 (docs/DEPLOY.md 의 "선택: 인덱스 추가" 참고):
  1) 운영 DB 백업
  2) 이 파일을 backend/students/migrations/ 로 복사
  3) python manage.py migrate students
되돌리기:
  python manage.py migrate students 0017
"""

from django.db import migrations

INDEXES = [
    ("idx_att_student_date", "students_attendance", "student_id, date"),
    ("idx_att_class_date", "students_attendance", "class_info_id, date"),
    ("idx_notilog_created", "students_notificationlog", "created_at"),
    ("idx_notilog_sender_created", "students_notificationlog", "sender_id, created_at"),
]


def create_indexes(apps, schema_editor):
    for name, table, columns in INDEXES:
        schema_editor.execute(f"CREATE INDEX {name} ON {table} ({columns})")


def drop_indexes(apps, schema_editor):
    for name, table, _ in INDEXES:
        if schema_editor.connection.vendor == "mysql":
            schema_editor.execute(f"DROP INDEX {name} ON {table}")
        else:
            schema_editor.execute(f"DROP INDEX {name}")


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("students", "0017_fix_supplementary_record_encoding"),
    ]

    operations = [
        migrations.RunPython(create_indexes, reverse_code=drop_indexes),
    ]
