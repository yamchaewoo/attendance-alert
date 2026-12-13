"""출결 알림 - 웹 서버.

  /        : 학생이 고유번호를 누르는 출결 화면
  /admin   : 관리 화면 (학생 명단, 오늘 출결, 문자 설정)
  /api/phone/* : 폰 앱이 같은 와이파이에서 문자를 가져가는 곳 (연결 코드 필요)
  /phone-kiosk : 폰 앱의 '입퇴실 화면' (연결 코드 필요). 이걸 연 기기는 /api/checkin 도 쓸 수 있다.

관리 화면은 이 PC에서만 열린다.
"""
import hashlib
import hmac
import io
import json
import os
import secrets
import socket
import sys
import threading
import time
from datetime import datetime, timedelta

from flask import (Flask, abort, jsonify, redirect, render_template, request,
                   send_file, session, url_for)

import db
import excel_io
import sms
import version as appver

PORT = int(os.environ.get("ATTEND_PORT") or 5055)  # 시험용으로 바꿀 수 있음
FROZEN = bool(getattr(sys, "frozen", False))
# 화면 파일 위치: exe면 exe가 풀어 둔 임시 폴더, 아니면 이 폴더
RES = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
# 업무폰 앱 새 판(APK) 위치: exe면 exe 안, 아니면 저장소의 phone-app/release
PHONE_RELEASE = (os.path.join(RES, "phone-release") if FROZEN
                 else os.path.join(os.path.dirname(RES), "phone-app", "release"))

app = Flask(__name__, template_folder=os.path.join(RES, "templates"),
            static_folder=os.path.join(RES, "static"))
db.init()

_key_path = os.path.join(db.DATA_DIR, "secret.key")
if not os.path.exists(_key_path):
    with open(_key_path, "w") as f:
        f.write(secrets.token_hex(32))
app.secret_key = open(_key_path).read().strip()

LOCAL_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}


def _version():
    """관리 화면에 보여 줄 판 번호. exe면 판 번호, 파이썬이면 깃 커밋 날짜·앞 7자리."""
    if FROZEN:
        return appver.VERSION
    import subprocess
    try:
        r = subprocess.run(["git", "-C", os.path.dirname(db.BASE_DIR), "log", "-1", "--format=%cd %h",
                            "--date=format:%m/%d"], capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip() or "개발판"
    except Exception:
        return "개발판"


VERSION = _version()


@app.context_processor
def _inject_version():
    return {"version": VERSION}


BOOT_ID = secrets.token_hex(4)  # 켤 때마다 바뀜 → 폰 입퇴실 화면이 새 판으로 다시 불러옴


def _kiosk_key():
    """입퇴실 화면을 연 기기의 표시. 연결 코드를 새로 만들면 예전 기기는 못 쓴다."""
    token = db.get_settings().get("phone_token", "")
    return hmac.new(app.secret_key.encode(), b"kiosk:" + token.encode(), hashlib.sha256).hexdigest()


@app.before_request
def only_local():
    p = request.path
    if p.startswith("/api/phone/") or p in ("/phone-setup", "/phone-setup/app.apk", "/phone-kiosk"):
        return None  # 여기는 각자 연결 코드를 확인함
    if request.remote_addr in LOCAL_ADDRS:
        return None
    if p in ("/api/checkin", "/static/style.css") and hmac.compare_digest(
            str(session.get("kiosk", "")), _kiosk_key()):
        return None
    abort(403)


def lan_ip():
    """이 PC의 와이파이/랜 주소 (실제로 패킷을 보내지는 않음)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------------- 출결 화면 ----------------

@app.route("/")
def kiosk():
    return render_template("kiosk.html", academy=db.get_settings()["academy_name"], phone=False)


@app.get("/phone-kiosk")
def phone_kiosk():
    """폰 앱의 입퇴실 화면. 앱이 X-Token 머리글로 연결 코드를 보낸다."""
    if not _phone_auth():
        return "연결 코드가 맞지 않아요.", 401
    session["kiosk"] = _kiosk_key()
    r = app.make_response(render_template("kiosk.html", academy=db.get_settings()["academy_name"], phone=True))
    r.headers["Cache-Control"] = "no-store"
    return r


def _mask(name):
    if len(name) <= 1:
        return name
    if len(name) == 2:
        return name[0] + "*"
    return name[0] + "*" * (len(name) - 2) + name[-1]


@app.post("/api/checkin")
def api_checkin():
    data = request.get_json(force=True) or {}
    code = db.digits(data.get("code"))
    sid = data.get("student_id")
    if not code:
        return jsonify(ok=False, message="번호를 입력해 주세요.")
    matches = db.find_by_code(code)
    if not matches:
        return jsonify(ok=False, message="등록되지 않은 번호예요.")
    if sid is not None:
        matches = [m for m in matches if m["id"] == int(sid)]
        if not matches:
            return jsonify(ok=False, message="다시 시도해 주세요.")
    if len(matches) > 1:
        return jsonify(ok=True, choose=[
            {"id": m["id"], "name": m["name"], "school": m["school"]} for m in matches
        ])
    action = data.get("action")
    reason = str(data.get("reason") or "").strip()[:30]
    return jsonify(_check(matches[0], action, reason))


RETURN_GUARD = timedelta(minutes=1)  # 외출 누르고 1분 안에 또 누르면 실수로 보고 무시
TEMPLATES = {"입실": "template_in", "퇴실": "template_out",
             "외출": "template_outing", "외출복귀": "template_return"}


def _reasons(s):
    return [r.strip() for r in s.get("outing_reasons", "").splitlines() if r.strip()]


def _check(student, action=None, reason=""):
    """오늘 마지막 기록을 보고 할 수 있는 일을 정한다.
       없음/퇴실 → 입실,  외출 → 외출복귀,
       입실/외출복귀(학원 안) → 켜 둔 것 중에서: 외출·퇴실 둘 다면 고르기, 하나면 그것.
       action 없이 오면 기록하지 않고 확인 창(confirm)이나 고르기(choose_action)를 돌려준다.
       (확인 창을 끈 설정이면 하나뿐인 일은 바로 기록)"""
    s = db.get_settings()
    name = student["name"]
    last = db.last_attendance_today(student["id"])
    nowdt = datetime.now()
    since = nowdt - datetime.strptime(last["at"], "%Y-%m-%d %H:%M:%S") if last else None
    dup = timedelta(minutes=int(s.get("dup_minutes") or 0))
    base = dict(ok=True, student_id=student["id"], name=name)

    def already():
        return dict(ok=True, duplicate=True, name=name, kind=last["kind"],
                    message=f"{name} 학생은 이미 {last['kind']} 처리됐어요.")

    if not last or last["kind"] == "퇴실":
        if last and since < dup:
            return already()
        allowed = ["입실"]
    elif last["kind"] == "외출":
        if since < RETURN_GUARD:
            return already()
        allowed = ["외출복귀"]
    else:  # 입실 또는 외출복귀 → 지금 학원 안에 있음
        if since < dup:
            return already()
        allowed = []
        if s.get("outing_enabled") == "1":
            allowed.append("외출")
        if s.get("checkout_enabled") == "1":
            allowed.append("퇴실")
        if not allowed:
            return already()

    if action is None:
        if len(allowed) > 1:
            return dict(base, choose_action=allowed, reasons=_reasons(s))
        if allowed == ["외출"]:  # 사유 고르는 화면이 곧 확인
            return dict(base, choose_action=allowed, reasons=_reasons(s), need_reason=True)
        if s.get("confirm_enabled") == "1":
            return dict(base, confirm=allowed[0])
        action = allowed[0]
    if action not in allowed:
        return dict(ok=False, message="다시 시도해 주세요.")
    if action == "외출" and not reason:
        return dict(base, choose_action=["외출"], reasons=_reasons(s), need_reason=True)
    kind = action
    if kind != "외출":
        reason = ""
    aid = db.add_attendance(student["id"], kind, reason)
    text = sms.render(s[TEMPLATES[kind]], student, nowdt, s, reason)
    if s.get("sms_provider") == "phone":
        _send_bg(aid, student["parent_phone"], text, s)  # 대기열에 넣기만 하므로 바로 끝남
    else:
        threading.Thread(target=_send_bg, args=(aid, student["parent_phone"], text, s), daemon=True).start()
    return dict(ok=True, name=name, kind=kind, reason=reason, time=nowdt.strftime("%H:%M"),
                message=f"{name} 학생 {kind} 완료!")


def _send_bg(aid, to, text, settings):
    try:
        status, detail = sms.send(to, text, settings, attendance_id=aid)
    except Exception as e:  # 발송 오류가 출결 화면을 멈추지 않게
        status, detail = "실패", str(e)
    db.set_sms_result(aid, status, detail)


# ---------------- 업무폰 앱 ----------------

def _phone_auth():
    token = request.headers.get("X-Token", "")
    real = db.get_settings().get("phone_token", "")
    return bool(real) and hmac.compare_digest(token.strip().upper(), real)


def _phone_app_version():
    """PC가 들고 있는 업무폰 앱 최신 판 → 폰이 자기 판보다 높으면 업데이트를 띄움."""
    try:
        with open(os.path.join(PHONE_RELEASE, "version.json"), encoding="utf-8") as f:
            v = json.load(f)
        if os.path.exists(os.path.join(PHONE_RELEASE, "attendsms.apk")):
            return {"app_version": int(v["code"]), "app_name": str(v["name"])}
    except (OSError, ValueError, KeyError):
        pass
    return {}


_kiosks = {}      # 입퇴실 화면을 띄운 기기: 기기 번호 → (이름, 마지막으로 본 때)
_pin_fails = []   # 폰에서 관리 비밀번호를 틀린 때 (1분에 5번까지)


def _check_pin(pin):
    """(맞음 여부, 안내). 입퇴실 화면에서 학생이 설정으로 나가지 못하게 앱이 물어본다."""
    t = time.time()
    _pin_fails[:] = [x for x in _pin_fails if t - x < 60]
    if len(_pin_fails) >= 5:
        return False, "여러 번 틀렸어요. 1분 뒤에 다시 해 주세요."
    if hmac.compare_digest(str(pin).encode(), db.get_settings()["admin_pin"].encode()):
        return True, ""
    _pin_fails.append(t)
    return False, "비밀번호가 맞지 않아요."


@app.route("/api/phone/<action>", methods=["GET", "POST"])
def api_phone(action):
    if not _phone_auth():
        return jsonify(ok=False, message="연결 코드가 맞지 않아요."), 401
    d = request.get_json(silent=True) or {}
    if action in ("pull", "result"):  # 문자 보내는 폰만 '업무폰 연결됨'으로 침
        db.phone_seen(str(d.get("info", ""))[:100])
    s = db.get_settings()
    if action == "ping":
        return jsonify(ok=True, academy=s["academy_name"], provider=s["sms_provider"])
    if action == "kiosk":  # 입퇴실 화면이 10초마다: 살아 있음 알리기 + PC가 다시 켜졌는지·새 앱이 있는지
        _kiosks[str(d.get("device", ""))[:40]] = (str(d.get("info", ""))[:100], time.time())
        return jsonify(ok=True, boot=BOOT_ID, **_phone_app_version())
    if action == "pin":
        ok, msg = _check_pin(d.get("pin", ""))
        return jsonify(ok=ok, message=msg)
    if action == "pull":
        app_v = _phone_app_version()
        if s.get("sms_provider") != "phone":
            return jsonify(ok=True, messages=[], note="지금 발송 방식이 업무폰이 아니에요", **app_v)
        msgs = db.outbox_claim(expire_minutes=int(s.get("phone_expire_minutes") or 30))
        return jsonify(ok=True, messages=msgs, **app_v)
    if action == "app.apk":
        apk = os.path.join(PHONE_RELEASE, "attendsms.apk")
        if not os.path.exists(apk):
            return jsonify(ok=False, message="PC에 앱 파일이 없어요"), 404
        return send_file(apk, mimetype="application/vnd.android.package-archive",
                         as_attachment=True, download_name="attendsms.apk")
    if action == "result":
        db.outbox_result(int(d["id"]), bool(d.get("ok")), str(d.get("detail", ""))[:200])
        return jsonify(ok=True)
    return jsonify(ok=False, message="알 수 없는 요청"), 404


# ---------------- 관리 화면 ----------------

def _authed():
    return session.get("admin") is True


@app.route("/admin", methods=["GET", "POST"])
def admin():
    if request.method == "POST":
        if request.form.get("pin") == db.get_settings()["admin_pin"]:
            session["admin"] = True
            return redirect(url_for("admin"))
        return render_template("login.html", error="비밀번호가 맞지 않아요.")
    if not _authed():
        return render_template("login.html", error=None)
    return render_template("admin.html")


@app.route("/admin/logout")
def logout():
    session.clear()
    return redirect(url_for("kiosk"))


def _need_admin():
    if not _authed():
        return jsonify(ok=False, message="로그인이 필요해요."), 401
    return None


@app.get("/api/admin/students")
def api_students():
    if (r := _need_admin()):
        return r
    show_all = request.args.get("all") == "1"
    students = db.list_students(include_inactive=show_all)
    # 같은 고유번호를 쓰는 학생 표시
    counts = {}
    for st in students:
        if st["active"]:
            counts[st["code"]] = counts.get(st["code"], 0) + 1
    for st in students:
        st["dup_code"] = st["active"] and counts.get(st["code"], 0) > 1
    return jsonify(ok=True, students=students)


@app.post("/api/admin/students")
def api_student_save():
    if (r := _need_admin()):
        return r
    d = request.get_json(force=True)
    name = (d.get("name") or "").strip()
    if not name:
        return jsonify(ok=False, message="이름을 입력해 주세요.")
    if not db.make_code(d.get("student_phone"), d.get("parent_phone"), d.get("code")):
        return jsonify(ok=False, message="학생번호나 고유번호 중 하나는 있어야 해요.")
    if d.get("id"):
        db.update_student(int(d["id"]), name, d.get("school", ""), d.get("student_phone", ""),
                          d.get("parent_phone", ""), d.get("code", ""))
    else:
        db.upsert_student(name, d.get("school", ""), d.get("student_phone", ""),
                          d.get("parent_phone", ""), d.get("code", ""))
    return jsonify(ok=True)


@app.post("/api/admin/students/<int:sid>/active")
def api_student_active(sid):
    if (r := _need_admin()):
        return r
    db.set_active(sid, (request.get_json(force=True) or {}).get("active"))
    return jsonify(ok=True)


@app.post("/api/admin/import")
def api_import():
    if (r := _need_admin()):
        return r
    f = request.files.get("file")
    if not f:
        return jsonify(ok=False, message="파일을 골라 주세요.")
    try:
        rows, warnings = excel_io.read_students(f.read())
    except Exception as e:
        return jsonify(ok=False, message=f"엑셀을 읽지 못했어요: {e}")
    added = updated = 0
    ids = []
    for row in rows:
        sid, how = db.upsert_student(row["name"], row["school"], row["student_phone"],
                                     row["parent_phone"], row["code"])
        ids.append(sid)
        if how == "추가":
            added += 1
        else:
            updated += 1
    removed = db.deactivate_except(ids) if request.form.get("replace") == "1" else 0
    return jsonify(ok=True, added=added, updated=updated, removed=removed, warnings=warnings)


@app.get("/admin/template.xlsx")
def template_download():
    return send_file(io.BytesIO(excel_io.template_bytes()), as_attachment=True,
                     download_name="학생명단_양식.xlsx")


@app.get("/api/admin/attendance")
def api_attendance():
    if (r := _need_admin()):
        return r
    date = request.args.get("date") or datetime.now().strftime("%Y-%m-%d")
    return jsonify(ok=True, date=date, rows=db.attendance_on(date))


@app.get("/api/admin/settings")
def api_settings_get():
    if (r := _need_admin()):
        return r
    s = db.get_settings()
    for k in db.SECRET_KEYS:
        s[k] = "********" if s.get(k) else ""
    s.pop("admin_pin", None)
    s.pop("phone_token", None)  # 업무폰 칸에서 따로 보여 줌
    return jsonify(ok=True, settings=s)


@app.post("/api/admin/settings")
def api_settings_save():
    if (r := _need_admin()):
        return r
    d = request.get_json(force=True) or {}
    for k in db.SECRET_KEYS:
        if d.get(k) == "********":
            d.pop(k)  # 그대로 두기
    if "admin_pin" in d and not str(d["admin_pin"]).strip():
        d.pop("admin_pin")
    d.pop("phone_token", None)
    if d.get("sms_provider") and d["sms_provider"] not in sms.PROVIDERS:
        return jsonify(ok=False, message="알 수 없는 발송 방식")
    db.save_settings(d)
    return jsonify(ok=True)


@app.get("/api/admin/phone")
def api_phone_status():
    if (r := _need_admin()):
        return r
    st = db.phone_status()
    ago = None
    if st.get("last_seen"):
        ago = int((datetime.now() - datetime.strptime(st["last_seen"], "%Y-%m-%d %H:%M:%S")).total_seconds())
    return jsonify(ok=True, url=f"http://{lan_ip()}:{PORT}", token=db.get_settings()["phone_token"],
                   last_seen=st.get("last_seen"), seconds_ago=ago, info=st.get("info", ""),
                   pending=db.outbox_pending_count(),
                   kiosks=[name or "기기" for name, seen in list(_kiosks.values()) if time.time() - seen < 30])


def _phone_setup_url():
    return f"http://{lan_ip()}:{PORT}/phone-setup?t={db.get_settings()['phone_token']}"


@app.get("/api/admin/phone/qr.svg")
def api_phone_qr():
    if (r := _need_admin()):
        return r
    import segno
    buf = io.BytesIO()
    segno.make(_phone_setup_url(), error="m").save(buf, kind="svg", scale=6, border=2, xmldecl=False)
    return app.response_class(buf.getvalue(), mimetype="image/svg+xml",
                              headers={"Cache-Control": "no-store"})


@app.get("/phone-setup")
def phone_setup():
    """업무폰 카메라로 QR을 찍으면 여는 곳. 연결이 되는지 보여 주고, 앱에 값을 넣는 버튼을 준다."""
    real = db.get_settings().get("phone_token", "")
    t = (request.args.get("t") or "").strip().upper()
    if not real or not hmac.compare_digest(t, real):
        return render_template("phone_setup.html", ok=False)
    from urllib.parse import quote
    url = f"http://{lan_ip()}:{PORT}"
    q = f"url={quote(url, safe='')}&token={real}"
    intent = f"intent://setup?{q}#Intent;scheme=attendsms;package=kr.academy.attendsms;end"
    return render_template("phone_setup.html", ok=True, url=url, token=real,
                           intent=intent, plain=f"attendsms://setup?{q}")


@app.get("/phone-setup/app.apk")
def phone_setup_apk():
    """QR 화면의 [앱 받기] — 앱이 아직 없는 폰용."""
    real = db.get_settings().get("phone_token", "")
    t = (request.args.get("t") or "").strip().upper()
    apk = os.path.join(PHONE_RELEASE, "attendsms.apk")
    if not real or not hmac.compare_digest(t.encode(), real.encode()):
        abort(403)
    if not os.path.exists(apk):
        abort(404)
    return send_file(apk, mimetype="application/vnd.android.package-archive",
                     as_attachment=True, download_name="attendance.apk")


@app.get("/api/admin/update")
def api_update_state():
    if (r := _need_admin()):
        return r
    import exe_update
    return jsonify(ok=True, frozen=FROZEN, version=VERSION, **exe_update.state)


@app.post("/api/admin/restart")
def api_restart():
    if (r := _need_admin()):
        return r
    import exe_update
    if not (FROZEN and exe_update.state.get("ready")):
        return jsonify(ok=False, message="받아 둔 새 판이 없어요")
    exe_update.restart_now()
    return jsonify(ok=True)


@app.post("/api/admin/phone/new-token")
def api_phone_new_token():
    if (r := _need_admin()):
        return r
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    db.save_settings({"phone_token": "".join(secrets.choice(alphabet) for _ in range(8))})
    return jsonify(ok=True)


@app.post("/api/admin/test-sms")
def api_test_sms():
    if (r := _need_admin()):
        return r
    d = request.get_json(force=True) or {}
    s = db.get_settings()
    text = "[시험] " + sms.render(s["template_in"], {"name": "홍길동", "school": "한빛고"}, datetime.now(), s)
    status, detail = sms.send(d.get("to", ""), text, s)
    return jsonify(ok=status != "실패", status=status, message=detail, text=text)


def run(host="0.0.0.0", port=PORT):
    import discovery
    discovery.start(port)
    app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    run()
