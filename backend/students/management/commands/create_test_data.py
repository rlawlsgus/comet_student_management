import random
from datetime import date, time, timedelta
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from students.models import User, Class, Student, Attendance, Exam, Subject


class Command(BaseCommand):
    help = (
        "Generates test data for the student management system. "
        "DELETES existing data, so it only runs on a local DEBUG sqlite database."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--yes-delete-everything",
            action="store_true",
            help="Required confirmation flag: existing data will be deleted.",
        )

    def _assert_safe_database(self, options):
        # 운영 DB 에서 실수로 실행하면 전체 데이터가 삭제되고 admin/password 계정이 생기므로 막는다.
        if not settings.DEBUG or connection.vendor != "sqlite":
            raise CommandError(
                "create_test_data 는 DEBUG=True + 로컬 sqlite DB 에서만 실행할 수 있습니다. "
                f"(현재 DEBUG={settings.DEBUG}, DB={connection.vendor})"
            )
        if not options.get("yes_delete_everything"):
            raise CommandError(
                "기존 데이터를 모두 삭제합니다. 계속하려면 --yes-delete-everything 옵션을 붙이세요."
            )

    def handle(self, *args, **options):
        self._assert_safe_database(options)
        with transaction.atomic():
            self._generate()

    def _generate(self):
        self.stdout.write("Deleting old data...")
        self._clean_db()

        self.stdout.write("Creating new data...")
        
        # 0. Create Subjects
        subjects = self._create_subjects()

        # 1. Create Users
        users = self._create_users(subjects)

        # 2. Create Classes
        classes = self._create_classes(subjects)

        # 3. Create Students
        students = self._create_students()

        # 4. Enroll students in classes
        self._enroll_students(classes, students)

        # 5. Create Attendance and Exam records
        self._create_records(classes)

        self.stdout.write(self.style.SUCCESS("Successfully created test data."))

    def _clean_db(self):
        """Deletes all data from the relevant models."""
        Exam.objects.all().delete()
        Attendance.objects.all().delete()
        Student.objects.all().delete()
        Class.objects.all().delete()
        User.objects.filter(is_superuser=False).delete()
        Subject.objects.all().delete()

    def _create_subjects(self):
        """Creates initial subjects."""
        subject_names = ["화학", "생명과학", "지구과학"]
        subjects = {name: Subject.objects.create(name=name) for name in subject_names}
        self.stdout.write(f"  - Created {len(subjects)} subjects.")
        return subjects

    def _create_users(self, subjects):
        """Creates Admin, Teacher, and Assistant users."""
        users = {}
        users['admin'] = User.objects.create_superuser(
            username="admin", password="password", email="admin@test.com", name="관리자"
        )
        
        teacher_chem = User.objects.create_user(
            username="teacher_chem", password="password", name="김화학", role=User.Role.TEACHER
        )
        teacher_chem.subjects.add(subjects["화학"])
        users['teacher_chem'] = teacher_chem

        teacher_bio = User.objects.create_user(
            username="teacher_bio", password="password", name="박생명", role=User.Role.TEACHER
        )
        teacher_bio.subjects.add(subjects["생명과학"])
        users['teacher_bio'] = teacher_bio

        teacher_geo = User.objects.create_user(
            username="teacher_geo", password="password", name="이과학", role=User.Role.TEACHER
        )
        teacher_geo.subjects.add(subjects["지구과학"])
        users['teacher_geo'] = teacher_geo

        self.stdout.write(f"  - Created {len(users)} users.")
        return users

    def _create_classes(self, subjects):
        """Creates classes for each subject."""
        classes_to_create = [
            {'name': '화학1 심화반', 'subject': subjects["화학"], 'day_of_week': Class.DayOfWeek.MONDAY, 'start_time': time(18, 0)},
            {'name': '화학2 기본반', 'subject': subjects["화학"], 'day_of_week': Class.DayOfWeek.WEDNESDAY, 'start_time': time(19, 30)},
            {'name': '생명1 심화반', 'subject': subjects["생명과학"], 'day_of_week': Class.DayOfWeek.TUESDAY, 'start_time': time(18, 0)},
            {'name': '생명2 기본반', 'subject': subjects["생명과학"], 'day_of_week': Class.DayOfWeek.FRIDAY, 'start_time': time(19, 0)},
            {'name': '지구과학1', 'subject': subjects["지구과학"], 'day_of_week': Class.DayOfWeek.SATURDAY, 'start_time': time(14, 0)},
        ]
        classes = [Class.objects.create(**data) for data in classes_to_create]
        self.stdout.write(f"  - Created {len(classes)} classes.")
        return classes

    def _create_students(self):
        """Creates a pool of students."""
        first_names = ["김", "이", "박", "최", "정", "강", "조", "윤", "장", "임"]
        last_names = ["민준", "서준", "도윤", "예준", "시우", "하준", "지호", "서연", "서윤", "지우"]
        
        students_to_create = []
        for i in range(30):
            name = f"{random.choice(first_names)}{random.choice(last_names)}"
            parent_phone = f"010-{random.randint(1000, 9999)}-{random.randint(1000, 9999)}"
            student_phone = f"010-{random.randint(1000, 9999)}-{random.randint(1000, 9999)}"
            students_to_create.append({'name': name, 'parent_phone': parent_phone, 'student_phone': student_phone})

        students = [Student.objects.create(**data) for data in students_to_create]
        self.stdout.write(f"  - Created {len(students)} students.")
        return students

    def _enroll_students(self, classes, students):
        """Randomly enrolls students in classes."""
        for class_obj in classes:
            num_students_to_enroll = random.randint(10, 15)
            enrolled_students = random.sample(students, num_students_to_enroll)
            class_obj.students.set(enrolled_students)
        self.stdout.write("  - Enrolled students in classes.")

    def _create_records(self, classes):
        """Creates attendance and exam records for the past 3 months."""
        today = date.today()
        
        for class_obj in classes:
            class_day_map = {
                "MONDAY": 0, "TUESDAY": 1, "WEDNESDAY": 2, "THURSDAY": 3, 
                "FRIDAY": 4, "SATURDAY": 5, "SUNDAY": 6
            }
            class_weekday = class_day_map[class_obj.day_of_week]

            for student in class_obj.students.all():
                for i in range(12): # For the last 12 weeks
                    # Go back week by week
                    current_date = today - timedelta(weeks=i)
                    # Adjust to the correct day of the week
                    days_ago = (current_date.weekday() - class_weekday + 7) % 7
                    attendance_date = current_date - timedelta(days=days_ago)
                    
                    if attendance_date > today:
                        continue

                    # Create Attendance
                    attendance = Attendance.objects.create(
                        student=student,
                        class_info=class_obj,
                        date=attendance_date,
                        class_type=random.choices(
                            [c[0] for c in Attendance.ClassType.choices], [0.8, 0.05, 0.1, 0.05]
                        )[0],
                        content=f"Week {12-i} recap",
                        is_late=random.random() < 0.1, # 10% chance of being late
                        homework_completion=random.choice([80, 90, 100, 100, 100]),
                        homework_accuracy=random.randint(70, 100),
                    )

                    # Create Exam for this attendance (50% chance)
                    if random.random() < 0.5:
                        category = random.choice([c[0] for c in Exam.Category.choices])
                        exam_data = {
                            "attendance": attendance,
                            "name": f"{12-i}주차 {Exam.Category(category).label} 테스트",
                            "category": category,
                        }

                        if category in [Exam.Category.REVIEW, Exam.Category.MOCK, Exam.Category.SCHOOL]:
                            max_score = 100 if category != Exam.Category.MOCK else 50
                            exam_data["max_score"] = max_score
                            exam_data["score"] = random.randint(int(max_score * 0.4), max_score)
                        else: # ESSAY or ORAL
                            exam_data["grade"] = random.choice([g[0] for g in Exam.Grade.choices])
                        
                        Exam.objects.create(**exam_data)
        
        self.stdout.write("  - Created attendance and exam records.")