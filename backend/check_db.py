import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from students.models import Exam

print("=== DB Exam Records ===")
exams = Exam.objects.all()
for e in exams:
    print(f"ID: {e.id}, Student: {e.attendance.student.name}, Date: {e.attendance.date}, Name: {e.name}, Category: {e.category}, Max Score: {e.max_score}, Score: {e.score}")
