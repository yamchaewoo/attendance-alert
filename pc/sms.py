"""문자 보내기.

provider (관리 화면 > 문자·설정 에서 고름)
  test   : 실제로 보내지 않고 기록만 남김 (기본값, 시험용)
  aligo  : 알리고(smartsms.aligo.in) API. 발신번호 등록 + 발송 서버 IP 등록 필요.
  phone  : 업무폰(안드로이드)에 깐 '출결 문자' 앱이 PC에서 문자를 받아 자기 번호로 보냄.
           여기서는 대기열(outbox)에 넣기만 하고, 폰이 가져가서 보낸 뒤 결과를 알려 준다.
"""
import os

import requests

import db

LOG_PATH = os.path.join(db.DATA_DIR, "문자_시험기록.txt")

PROVIDERS = {"test": "시험 모드", "aligo": "알리고", "phone": "업무폰"}


def render(template, student, when, settings, reason=""):
    return (
        template.replace("{학원}", settings.get("academy_name", ""))
        .replace("{사유}", reason or "-")
        .replace("{이름}", student.get("name", ""))
        .replace("{학교}", student.get("school", ""))
        .replace("{시각}", when.strftime("%H시 %M분"))
        .replace("{날짜}", when.strftime("%m월 %d일"))
    )


def send(to, text, settings, attendance_id=None):
    """(상태, 설명) 반환. 상태: '성공' / '실패' / '폰 대기'(업무폰이 가져갈 차례)."""
    to = db.digits(to)
    if not to:
        return "실패", "받는 번호 없음"
    provider = settings.get("sms_provider", "test")
    if provider == "aligo":
        ok, detail = _send_aligo(to, text, settings)
    elif provider == "phone":
        db.outbox_add(to, text, attendance_id)
        return "폰 대기", "업무폰이 가져갈 차례"
    else:
        ok, detail = _send_test(to, text)
    return ("성공" if ok else "실패"), detail


def _send_test(to, text):
    os.makedirs(db.DATA_DIR, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"{db.now()}\t{to}\t{text}\n")
    return True, "시험 모드(실제 발송 안 함)"


def _send_aligo(to, text, settings):
    key = settings.get("aligo_key", "").strip()
    user_id = settings.get("aligo_user_id", "").strip()
    sender = db.digits(settings.get("sender_number", ""))
    if not (key and user_id and sender):
        return False, "알리고 API Key / 아이디 / 발신번호를 설정하세요"
    data = {"key": key, "user_id": user_id, "sender": sender, "receiver": to, "msg": text}
    if len(text.encode("euc-kr", errors="replace")) > 90:
        data["msg_type"] = "LMS"
        data["title"] = settings.get("academy_name", "") or "알림"
    if settings.get("aligo_testmode") == "1":
        data["testmode_yn"] = "Y"
    try:
        r = requests.post("https://apis.aligo.in/send/", data=data, timeout=10)
        res = r.json()
    except (requests.RequestException, ValueError) as e:
        return False, f"연결 실패: {e}"
    if str(res.get("result_code")) == "1":
        extra = " (알리고 시험 모드)" if data.get("testmode_yn") == "Y" else ""
        return True, f"발송 요청됨{extra}"
    return False, f"{res.get('message', '알 수 없는 오류')} (코드 {res.get('result_code')})"
