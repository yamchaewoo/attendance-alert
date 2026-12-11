"""출결 알림 - 데이터 저장 (SQLite)."""
import os
import re
import sqlite3
import threading
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 학생 명단·출결 기록·설정은 프로그램 폴더 밖(%APPDATA%\AttendanceAlert)에 둔다.
# → exe 판과 파이썬 판이 같은 데이터를 쓰고, 프로그램을 바꿔 깔아도 데이터는 그대로.
DATA_DIR = (os.environ.get("ATTEND_DATA_DIR")  # 시험용
            or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AttendanceAlert"))
DB_PATH = os.path.join(DATA_DIR, "attendance.db")
OLD_DATA_DIR = os.path.join(BASE_DIR, "data")  # 예전(12/11까지) 파이썬 판 위치

_lock = threading.Lock()

DEFAULT_SETTINGS = {
    "academy_name": "우리학원",
    "template_in": "[{학원}] {이름} 학생이 {시각}에 입실했습니다.",
    "template_out": "[{학원}] {이름} 학생이 {시각}에 퇴실했습니다.",
    # 학원 안에 있는 학생이 다시 누르면: 외출·퇴실 둘 다 켜면 고르기, 퇴실만 켜면 바로 퇴실
    "checkout_enabled": "1",
    "confirm_enabled": "1",    # 1이면 'OOO 학생 입실하시겠습니까?' 확인 창
    "dup_minutes": "10",       # 입실·복귀 뒤 이 시간 안에 다시 누르면 무시
    # 외출
    "outing_enabled": "1",     # 1이면 입실 뒤 다시 누를 때 '외출'을 고를 수 있음
    "outing_reasons": "식사\n병원\n학교 일정\n개인 사정",  # 한 줄에 하나 (직접 입력도 됨)
    "template_outing": "[{학원}] {이름} 학생이 {시각}에 외출했습니다. (사유: {사유})",
    "template_return": "[{학원}] {이름} 학생이 {시각}에 외출에서 돌아왔습니다.",
    "sms_provider": "test",    # test(실제 발송 안 함) / aligo / phone
    # 알리고
    "aligo_key": "",
    "aligo_user_id": "",
    "sender_number": "",
    "aligo_testmode": "0",     # 1이면 알리고 쪽 시험 발송(실제 문자 안 감)
    # 업무폰
    "phone_token": "",         # 폰 앱 연결 코드 (처음 켤 때 자동 생성)
    "phone_expire_minutes": "30",  # 이보다 오래 밀린 문자는 보내지 않음
    "admin_pin": "0000",
}
SECRET_KEYS = ("aligo_key",)


def connect():
    os.makedirs(DATA_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def _copy_old_data():
    """예전 위치(pc\\data)에 데이터가 있고 새 위치엔 없으면 복사해 온다. 예전 것은 지우지 않음."""
    import shutil
    old_db = os.path.join(OLD_DATA_DIR, "attendance.db")
    if os.environ.get("ATTEND_DATA_DIR") or os.path.exists(DB_PATH) or not os.path.exists(old_db) or OLD_DATA_DIR == DATA_DIR:
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    for name in os.listdir(OLD_DATA_DIR):
        src = os.path.join(OLD_DATA_DIR, name)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(DATA_DIR, name))
    try:
        with open(os.path.join(OLD_DATA_DIR, "이 폴더는 이제 안 씀.txt"), "w", encoding="utf-8") as f:
            f.write(f"{now()} 데이터를 {DATA_DIR} 로 복사했어요. 이 폴더는 예전 백업이에요.\n")
    except OSError:
        pass


def init():
    _copy_old_data()
    with _lock, connect() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                school TEXT DEFAULT '',
                student_phone TEXT DEFAULT '',
                parent_phone TEXT DEFAULT '',
                code TEXT NOT NULL,
                active INTEGER DEFAULT 1,
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_students_code ON students(code);
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                at TEXT NOT NULL,
                sms_status TEXT DEFAULT '대기',
                sms_detail TEXT DEFAULT '',
                FOREIGN KEY(student_id) REFERENCES students(id)
            );
            CREATE INDEX IF NOT EXISTS idx_att_at ON attendance(at);
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attendance_id INTEGER,
                to_number TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT DEFAULT '대기',   -- 대기 / 발송중 / 성공 / 실패
                claimed_at TEXT,
                detail TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS phone_status (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_seen TEXT,
                info TEXT
            );
            """
        )
        # 예전 DB에 없던 칸 더하기
        cols = {r["name"] for r in con.execute("PRAGMA table_info(attendance)").fetchall()}
        if "reason" not in cols:
            con.execute("ALTER TABLE attendance ADD COLUMN reason TEXT DEFAULT ''")
        for k, v in DEFAULT_SETTINGS.items():
            con.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v))
        if not con.execute("SELECT value FROM settings WHERE key='phone_token'").fetchone()["value"]:
            import secrets
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 헷갈리는 글자(0,O,1,I) 뺌
            token = "".join(secrets.choice(alphabet) for _ in range(8))
            con.execute("UPDATE settings SET value=? WHERE key='phone_token'", (token,))


# ---------- 공용 도우미 ----------

def digits(s):
    return re.sub(r"\D", "", str(s or ""))


def format_phone(s):
    d = digits(s)
    if len(d) == 11:
        return f"{d[:3]}-{d[3:7]}-{d[7:]}"
    if len(d) == 10:
        return f"{d[:3]}-{d[3:6]}-{d[6:]}"
    return d


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------- 설정 ----------

def get_settings():
    with connect() as con:
        rows = con.execute("SELECT key, value FROM settings").fetchall()
    s = dict(DEFAULT_SETTINGS)
    s.update({r["key"]: r["value"] for r in rows})
    return s


def save_settings(values):
    with _lock, connect() as con:
        for k, v in values.items():
            if k in DEFAULT_SETTINGS:
                con.execute(
                    "INSERT INTO settings(key, value) VALUES(?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (k, str(v)),
                )


# ---------- 학생 ----------

def list_students(include_inactive=False):
    q = "SELECT * FROM students"
    if not include_inactive:
        q += " WHERE active=1"
    q += " ORDER BY name"
    with connect() as con:
        return [dict(r) for r in con.execute(q).fetchall()]


def get_student(sid):
    with connect() as con:
        r = con.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
    return dict(r) if r else None


def find_by_code(code):
    with connect() as con:
        rows = con.execute(
            "SELECT * FROM students WHERE active=1 AND code=? ORDER BY name", (code,)
        ).fetchall()
    return [dict(r) for r in rows]


def make_code(student_phone, parent_phone, explicit=""):
    """고유번호: 따로 적은 값이 있으면 그것, 없으면 학생 번호 뒤 4자리(없으면 부모 번호 뒤 4자리)."""
    e = digits(explicit)
    if e:
        return e
    d = digits(student_phone) or digits(parent_phone)
    return d[-4:] if d else ""


def upsert_student(name, school, student_phone, parent_phone, code=""):
    """같은 이름 + 같은 학교 학생이 있으면 고치고, 없으면 새로 넣는다. (id, '추가'/'수정') 반환."""
    name = str(name).strip()
    school = str(school or "").strip()
    sp, pp = format_phone(student_phone), format_phone(parent_phone)
    code = make_code(sp, pp, code)
    with _lock, connect() as con:
        r = con.execute(
            "SELECT id FROM students WHERE name=? AND school=?", (name, school)
        ).fetchone()
        if r:
            con.execute(
                "UPDATE students SET student_phone=?, parent_phone=?, code=?, active=1 WHERE id=?",
                (sp, pp, code, r["id"]),
            )
            return r["id"], "수정"
        cur = con.execute(
            "INSERT INTO students(name, school, student_phone, parent_phone, code, active, created_at) "
            "VALUES(?,?,?,?,?,1,?)",
            (name, school, sp, pp, code, now()),
        )
        return cur.lastrowid, "추가"


def update_student(sid, name, school, student_phone, parent_phone, code):
    sp, pp = format_phone(student_phone), format_phone(parent_phone)
    code = make_code(sp, pp, code)
    with _lock, connect() as con:
        con.execute(
            "UPDATE students SET name=?, school=?, student_phone=?, parent_phone=?, code=? WHERE id=?",
            (name.strip(), school.strip(), sp, pp, code, sid),
        )


def set_active(sid, active):
    with _lock, connect() as con:
        con.execute("UPDATE students SET active=? WHERE id=?", (1 if active else 0, sid))


def deactivate_except(keep_ids):
    keep = set(keep_ids)
    n = 0
    with _lock, connect() as con:
        for r in con.execute("SELECT id FROM students WHERE active=1").fetchall():
            if r["id"] not in keep:
                con.execute("UPDATE students SET active=0 WHERE id=?", (r["id"],))
                n += 1
    return n


# ---------- 출결 ----------

def last_attendance_today(sid):
    today = datetime.now().strftime("%Y-%m-%d")
    with connect() as con:
        r = con.execute(
            "SELECT * FROM attendance WHERE student_id=? AND at LIKE ? ORDER BY at DESC, id DESC LIMIT 1",
            (sid, today + "%"),
        ).fetchone()
    return dict(r) if r else None


def add_attendance(sid, kind, reason=""):
    with _lock, connect() as con:
        cur = con.execute(
            "INSERT INTO attendance(student_id, kind, at, reason) VALUES(?,?,?,?)",
            (sid, kind, now(), reason or "")
        )
        return cur.lastrowid


def set_sms_result(aid, status, detail=""):
    with _lock, connect() as con:
        con.execute(
            "UPDATE attendance SET sms_status=?, sms_detail=? WHERE id=?", (status, detail, aid)
        )


# ---------- 업무폰 발송 대기열 ----------

def outbox_add(to, text, attendance_id=None):
    with _lock, connect() as con:
        cur = con.execute(
            "INSERT INTO outbox(attendance_id, to_number, text, created_at) VALUES(?,?,?,?)",
            (attendance_id, to, text, now()),
        )
        return cur.lastrowid


def _outbox_finish(con, oid, status, detail):
    con.execute("UPDATE outbox SET status=?, detail=? WHERE id=?", (status, detail, oid))
    r = con.execute("SELECT attendance_id FROM outbox WHERE id=?", (oid,)).fetchone()
    if r and r["attendance_id"]:
        con.execute("UPDATE attendance SET sms_status=?, sms_detail=? WHERE id=?",
                    (status, detail, r["attendance_id"]))


def outbox_claim(limit=10, expire_minutes=30, reclaim_seconds=120):
    """폰이 보낼 문자를 가져간다. 오래 밀린 건 실패 처리, 가져가고 결과가 없던 건 다시 내준다."""
    from datetime import timedelta
    nowdt = datetime.now()
    fmt = "%Y-%m-%d %H:%M:%S"
    expire_before = (nowdt - timedelta(minutes=expire_minutes)).strftime(fmt)
    reclaim_before = (nowdt - timedelta(seconds=reclaim_seconds)).strftime(fmt)
    with _lock, connect() as con:
        for r in con.execute(
            "SELECT id FROM outbox WHERE status IN ('대기','발송중') AND created_at < ?", (expire_before,)
        ).fetchall():
            _outbox_finish(con, r["id"], "실패", f"{expire_minutes}분 넘게 업무폰이 안 가져감")
        rows = con.execute(
            "SELECT id, to_number, text FROM outbox WHERE status='대기' "
            "OR (status='발송중' AND claimed_at < ?) ORDER BY id LIMIT ?",
            (reclaim_before, limit),
        ).fetchall()
        for r in rows:
            con.execute("UPDATE outbox SET status='발송중', claimed_at=? WHERE id=?", (now(), r["id"]))
            con.execute(
                "UPDATE attendance SET sms_status='폰 발송중', sms_detail='' WHERE id="
                "(SELECT attendance_id FROM outbox WHERE id=?)", (r["id"],))
        return [{"id": r["id"], "to": r["to_number"], "text": r["text"]} for r in rows]


def outbox_result(oid, ok, detail=""):
    with _lock, connect() as con:
        _outbox_finish(con, oid, "성공" if ok else "실패", detail or ("업무폰 발송" if ok else "업무폰 발송 실패"))


def outbox_pending_count():
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM outbox WHERE status IN ('대기','발송중')").fetchone()[0]


def phone_seen(info=""):
    with _lock, connect() as con:
        con.execute(
            "INSERT INTO phone_status(id, last_seen, info) VALUES(1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen, "
            "info=CASE WHEN excluded.info='' THEN info ELSE excluded.info END",
            (now(), info),
        )


def phone_status():
    with connect() as con:
        r = con.execute("SELECT last_seen, info FROM phone_status WHERE id=1").fetchone()
    return dict(r) if r else {"last_seen": None, "info": ""}


def attendance_on(date_str):
    with connect() as con:
        rows = con.execute(
            "SELECT a.*, s.name, s.school, s.parent_phone FROM attendance a "
            "JOIN students s ON s.id=a.student_id WHERE a.at LIKE ? ORDER BY a.at DESC, a.id DESC",
            (date_str + "%",),
        ).fetchall()
    return [dict(r) for r in rows]
