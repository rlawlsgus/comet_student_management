#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
# 학생 관리 서버 상태 확인 스크립트 (읽기 전용 — 아무것도 바꾸지 않습니다)
#
# 사용법 (학생 서버 EC2 에 접속한 뒤):
#   bash inspect-server.sh                     ← 실행 중인 앱 폴더를 자동으로 찾음
#   bash inspect-server.sh /home/ec2-user/xxx  ← 예전 앱 폴더를 직접 지정
#
# 결과는 화면과 ~/inspect-student.txt 에 저장됩니다.
# 비밀번호·키 값은 출력하지 않으므로 결과를 그대로 공유해도 됩니다.
# ─────────────────────────────────────────────────────────────
set -u
OUT=~/inspect-student.txt
exec > >(tee "$OUT") 2>&1

section() { printf '\n\033[1;35m━━ %s ━━\033[0m\n' "$1"; }
has() { command -v "$1" >/dev/null 2>&1; }
SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
REPO_DIR=$(cd "$SCRIPT_DIR/.." && pwd)

section "1. 운영체제 / 시간대 / 디스크 / 메모리"
grep -E '^(PRETTY_NAME|ID|VERSION_ID)=' /etc/os-release 2>/dev/null
uname -m
timedatectl 2>/dev/null | grep -i "time zone" || date
df -h / | tail -1
free -h
swapon --show 2>/dev/null | tail -n +2 | head -3 || true

section "2. 설치된 런타임"
for c in python3 pip3 node npm nginx mysql mariadb mysqldump git aws; do
  if has "$c"; then printf '%-10s %s\n' "$c" "$($c --version 2>&1 | head -1)"; else printf '%-10s (없음)\n' "$c"; fi
done
echo "[설치된 python 버전들]"
ls /usr/bin/python3* /usr/local/bin/python3* 2>/dev/null | grep -E 'python3\.[0-9]+$' | sort -u | while read -r p; do echo "  $p → $($p --version 2>&1)"; done

section "3. 열려 있는 포트"
sudo ss -tlnp 2>/dev/null | awk 'NR==1 || /LISTEN/' || ss -tln

section "4. 학생 앱이 어떻게 실행되고 있는지"
PIDS=$(pgrep -f 'gunicorn|manage.py runserver|uwsgi|daphne|uvicorn' 2>/dev/null | xargs)
PID_LIST=${PIDS// /,}
if [ -n "$PIDS" ]; then
  echo "[실행 중인 프로세스]"
  ps -o pid,user,etime,rss,cmd -p "$PID_LIST" 2>/dev/null
  RSS_KB=$(ps -o rss= -p "$PID_LIST" 2>/dev/null | awk '{s+=$1} END {print s+0}')
  echo "→ 학생 앱 메모리 사용 합계: 약 $((RSS_KB / 1024)) MB"
  if pgrep -f 'manage.py runserver' >/dev/null; then echo "⚠️  개발용 서버(runserver)로 운영 중"; fi
else
  echo "(gunicorn/runserver 프로세스를 찾지 못함)"
fi
echo
echo "[systemd 서비스 중 관련된 것]"
systemctl list-units --type=service --all --no-pager 2>/dev/null | grep -Ei 'gunicorn|django|student|comet|uwsgi' || echo "(없음)"
for f in /etc/systemd/system/*.service; do
  if grep -qEi 'gunicorn|manage.py|wsgi|student|comet' "$f" 2>/dev/null; then
    echo; echo "── $f ──"; sed -E 's/((PASSWORD|SECRET|KEY)[A-Z_]*=).*/\1***/I' "$f"
  fi
done
echo
echo "[crontab / screen / tmux / nohup 흔적]"
crontab -l 2>/dev/null | grep -v '^#' || echo "(crontab 없음)"
has screen && screen -ls 2>/dev/null | head -5
has tmux && tmux ls 2>/dev/null | head -5
ls ~/nohup.out 2>/dev/null && tail -3 ~/nohup.out

section "5. nginx 설정 (있다면)"
if has nginx; then
  sudo nginx -T 2>/dev/null | grep -E '^\s*(# configuration file|server_name|listen|proxy_pass|location|client_max_body_size)' || echo "(nginx -T 실패)"
else
  echo "nginx 없음"
fi

section "6. 예전 앱 폴더"
APP_DIR="${1:-}"
if [ -z "$APP_DIR" ] && [ -n "$PIDS" ]; then
  # 실행 중인 프로세스의 작업 폴더에서 찾기
  for p in $PIDS; do
    d=$(sudo readlink "/proc/$p/cwd" 2>/dev/null || true)
    if [ -n "$d" ] && [ -f "$d/manage.py" ]; then APP_DIR=$(dirname "$d"); break; fi
    if [ -n "$d" ] && [ -f "$d/backend/manage.py" ]; then APP_DIR="$d"; break; fi
  done
fi
if [ -z "$APP_DIR" ]; then
  APP_DIR=$(sudo find / \( -path /proc -o -path "$REPO_DIR" -o -name venv -o -name site-packages -o -name node_modules \) -prune -o \
    -type f -name manage.py -path '*backend*' -print 2>/dev/null | head -1 | xargs -r dirname | xargs -r dirname)
fi
echo "예전 앱 경로: ${APP_DIR:-못 찾음}  (이 스크립트가 있는 새 코드: $REPO_DIR)"
ENV_FILE=""
if [ -n "$APP_DIR" ] && [ -d "$APP_DIR" ]; then
  (cd "$APP_DIR" && git remote -v 2>/dev/null | head -1 && echo "브랜치: $(git branch --show-current 2>/dev/null)" && git log --oneline -3 2>/dev/null)
  for cand in "$APP_DIR/backend/.env" "$APP_DIR/.env"; do [ -f "$cand" ] && { ENV_FILE="$cand"; break; }; done
  VENV_PY=""
  for cand in "$APP_DIR/backend/venv/bin/python" "$APP_DIR/venv/bin/python" "$APP_DIR/backend/.venv/bin/python" "$APP_DIR/.venv/bin/python"; do
    [ -x "$cand" ] && { VENV_PY="$cand"; break; }
  done
  if [ -n "$VENV_PY" ]; then
    echo "가상환경: $VENV_PY ($($VENV_PY --version 2>&1))"
    "$VENV_PY" -m pip list 2>/dev/null | grep -iE '^(django|djangorestframework|gunicorn|mysqlclient|mysql-connector-python|pymysql|dj-database-url) ' || true
  fi
fi

if [ -n "$ENV_FILE" ]; then
  echo; echo "[.env: $ENV_FILE] (비밀 값은 가림)"
  grep -vE '^\s*(#|$)' "$ENV_FILE" \
    | sed -E 's#^(DATABASE_URL=[^:]*://[^:]*:)[^@]*@#\1***@#' \
    | sed -E 's/^([A-Za-z_]*(PASSWORD|SECRET|KEY|TOKEN)[A-Za-z_]*)=.*/\1=***/'
  echo
  if grep -q 'django-insecure-6w' "$ENV_FILE"; then
    echo "⚠️  SECRET_KEY: 예전에 GitHub 에 커밋됐던 키를 사용 중 → 교체 필요"
  else
    echo "SECRET_KEY: 예전에 커밋됐던 키 아님 (OK)"
  fi
else
  echo ".env 를 찾지 못했습니다. 예전 앱 경로를 인자로 넣어 다시 실행해주세요."
fi

section "7. 앱 응답 확인 (서버 안에서)"
APP_PORT=$(sudo ss -tlnp 2>/dev/null | grep -E 'gunicorn|python' | grep -oE ':[0-9]+ ' | head -1 | tr -d ': ')
if [ -n "$APP_PORT" ]; then
  echo "앱 포트: $APP_PORT"
  for path in / /api/ /admin/ /zzz-not-exist/; do
    code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' -H 'Host: api-student.comet-science.com' "http://127.0.0.1:$APP_PORT$path" || true)
    printf '  %-16s → HTTP %s\n' "$path" "$code"
  done
  if curl -s -m 5 -H 'Host: api-student.comet-science.com' "http://127.0.0.1:$APP_PORT/zzz-not-exist/" | grep -q 'URLconf'; then
    echo "⚠️  DEBUG=True 로 운영 중 (오류 페이지에 내부 정보가 노출됨)"
  else
    echo "DEBUG 오류 페이지 안 보임 (OK)"
  fi
else
  echo "(앱 포트를 찾지 못함)"
fi

section "8. 데이터베이스"
CLI=$(has mariadb && echo mariadb || (has mysql && echo mysql) || echo "")
DB_URL=""
[ -n "$ENV_FILE" ] && DB_URL=$( { grep -E '^DATABASE_URL=' "$ENV_FILE" || true; } | tail -1 | cut -d= -f2- | sed -E 's/^["'\'']|["'\'']$//g')
if [ -z "$DB_URL" ]; then
  echo "DATABASE_URL 이 없음 → sqlite 사용 중일 수 있음"
  [ -n "$APP_DIR" ] && ls -la "$APP_DIR"/backend/*.sqlite3 2>/dev/null
elif [ -z "$CLI" ]; then
  echo "mysql/mariadb 클라이언트가 없어 DB 확인을 건너뜀"
else
  # DATABASE_URL 을 안전하게 분해 (비밀번호는 임시 파일로만 전달)
  CNF=$(mktemp); chmod 600 "$CNF"; trap 'rm -f "$CNF"' EXIT
  DB_NAME=$(DB_URL="$DB_URL" CNF="$CNF" python3 - <<'PY'
import os
from urllib.parse import urlparse, unquote
u = urlparse(os.environ["DB_URL"])
with open(os.environ["CNF"], "w") as f:
    f.write("[client]\n")
    f.write(f"host={u.hostname or 'localhost'}\nport={u.port or 3306}\n")
    f.write(f"user={unquote(u.username or '')}\npassword={unquote(u.password or '')}\n")
print(unquote(u.path.lstrip('/')))
PY
)
  DB_HOST=$(grep '^host=' "$CNF" | cut -d= -f2)
  echo "DB 위치: $DB_HOST / DB 이름: $DB_NAME"
  case "$DB_HOST" in
    localhost|127.0.0.1) echo "→ 이 서버 안의 DB (서버를 합치면 DB 를 옮겨야 함)";;
    *.rds.amazonaws.com) echo "→ AWS RDS (서버를 합쳐도 DB 는 그대로 두고 연결 허용만 변경)";;
    *) echo "→ 다른 서버의 DB";;
  esac
  q() { $CLI --defaults-extra-file="$CNF" "$DB_NAME" -e "$1" 2>&1; }
  echo
  q "SELECT VERSION() AS version, @@character_set_database AS charset, @@collation_database AS collation, @@time_zone AS tz;"
  echo; echo "[테이블별 문자셋/정렬 — 다른 서버로 옮길 때 호환성 확인용]"
  q "SELECT table_name, table_collation, engine FROM information_schema.tables WHERE table_schema = DATABASE() ORDER BY table_name;"
  echo; echo "[테이블별 행 수]"
  for t in $(q "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type='BASE TABLE' ORDER BY table_name;" | tail -n +2); do
    printf '  %-40s %s\n' "$t" "$(q "SELECT COUNT(*) FROM \`$t\`;" | tail -1)"
  done
  echo; echo "[DB 전체 크기]"
  q "SELECT ROUND(SUM(data_length+index_length)/1024/1024, 2) AS MB FROM information_schema.tables WHERE table_schema = DATABASE();"
  echo; echo "[적용된 Django 마이그레이션 (앱별 마지막)]"
  q "SELECT app, MAX(name) AS last_migration, COUNT(*) AS n FROM django_migrations GROUP BY app ORDER BY app;"
  echo; echo "[새 코드에 있지만 DB 에 아직 적용 안 된 students 마이그레이션]"
  APPLIED=$(q "SELECT name FROM django_migrations WHERE app='students';" | tail -n +2)
  MISSING=0
  for m in "$REPO_DIR"/backend/students/migrations/0*.py; do
    [ -f "$m" ] || continue
    n=$(basename "$m" .py)
    grep -qx "$n" <<<"$APPLIED" || { echo "  미적용: $n"; MISSING=1; }
  done
  [ "$MISSING" = 0 ] && echo "  없음 (새 코드와 DB 구조가 맞음)"
  echo; echo "[계정: 역할별 수 / 테스트 계정 여부]"
  q "SELECT role, COUNT(*) AS n, SUM(is_superuser) AS superusers, SUM(is_active) AS active FROM students_user GROUP BY role;"
  q "SELECT username, is_superuser, last_login FROM students_user WHERE username IN ('admin','teacher_chem','teacher_bio','teacher_geo','test');"
  echo "(위 목록이 비어 있으면 테스트 계정 없음)"
  echo; echo "[같은 학부모 연락처를 쓰는 학생 수 — 엑셀 일괄 등록의 중복 판정 참고]"
  q "SELECT COUNT(*) AS dup_groups FROM (SELECT parent_phone FROM students_student GROUP BY parent_phone HAVING COUNT(*) > 1) t;"
  echo; echo "[MariaDB 가 어디서 접속을 받는지]"
  sudo grep -RhsE '^\s*bind-address' /etc/my.cnf /etc/my.cnf.d/ /etc/mysql/ 2>/dev/null || echo "bind-address 설정 없음 (모든 주소에서 받음 — 보안 그룹으로 막혀 있으면 괜찮음)"
fi

section "9. AWS: 인스턴스 / IAM 역할 / 보안 그룹"
TOKEN=$(curl -s -m 2 -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60" || true)
md() { curl -s -m 2 -H "X-aws-ec2-metadata-token: $TOKEN" "http://169.254.169.254/latest/meta-data/$1"; }
echo "인스턴스 ID : $(md instance-id)"
echo "인스턴스 타입: $(md instance-type)"
echo "가용 영역   : $(md placement/availability-zone)"
echo "사설 IP     : $(md local-ipv4)"
echo "IAM 역할    : $(md iam/security-credentials/ || true)"
echo "보안 그룹   : $(md security-groups | tr '\n' ' ')"

section "끝"
echo "결과가 $OUT 에 저장되었습니다. 이 파일 내용을 그대로 보내주시면 됩니다."
