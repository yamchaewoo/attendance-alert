"""배포 브랜치에 새 판 올리기 (저장소 공개 → 링크만 주면 누구나 받음)

  python release.py pc "바뀐 점"     → release-pc 브랜치: 출결알림.exe (데스크톱 입퇴실 프로그램)
  python release.py sms-app          → release-sms-app 브랜치: 출결문자.apk (폰 문자전송 앱)
  python release.py checkin-app      → release-checkin-app 브랜치: 폰 입퇴실 앱 (아직 준비 중)

- 각 브랜치에는 늘 최신 파일 하나 + README (+ version.json)만 남는다. 올릴 때마다 새 역사로 강제 푸시해서
  옛 exe가 저장소에 쌓이지 않는다. 소스 코드는 main 브랜치.
- pc: version.py 판 번호를 올리고 exe를 구워 올린다. 켜져 있는 출결알림.exe들은 release-pc의 version.json을
  보고 알아서 새 판을 받는다. (소스 저장소 main도 커밋·푸시할 것 — version.py가 바뀜)
- sms-app: phone-app/build.ps1 로 먼저 구울 것. 업무폰은 PC 프로그램을 통해서도 자동으로 새 판을 받는다
  (exe 안에 APK가 들어가므로, 폰 앱을 고쳤으면 pc도 다시 올릴 것).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
PC = os.path.join(ROOT, "pc")
OWNER_REPO = "yamchaewoo/attendance-alert"
REMOTE = f"https://github.com/{OWNER_REPO}.git"
WORK = os.path.join(os.environ["LOCALAPPDATA"], "AttendanceAlert_릴리스")


def raw(branch_or_sha, name):
    return f"https://raw.githubusercontent.com/{OWNER_REPO}/{branch_or_sha}/{urllib.parse.quote(name)}"


def dl(branch, name):
    return f"https://github.com/{OWNER_REPO}/raw/{branch}/{urllib.parse.quote(name)}"


def git(repo, *args, check=True):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        sys.exit(f"git {' '.join(args)} 실패:\n{r.stderr}")
    return r.stdout.strip()


def publish(branch, files, readme, message, make_info=None):
    """branch에 files({올릴 이름: 원본 경로}) + README.md 만 있는 커밋을 만들어 강제 푸시.
    make_info(sha)가 있으면 그 결과를 version.json으로 한 번 더 커밋 (주소를 파일 커밋에 고정 → 캐시 문제 없음)"""
    repo = os.path.join(WORK, branch)
    os.makedirs(repo, exist_ok=True)
    if not os.path.isdir(os.path.join(repo, ".git")):
        git(repo, "init", "-q")
        git(repo, "remote", "add", "origin", REMOTE)
    git(repo, "config", "user.name", "yamchaewoo")
    git(repo, "config", "user.email", "yamchaewoo@users.noreply.github.com")
    git(repo, "checkout", "-q", "--orphan", "tmp-" + os.urandom(3).hex())
    git(repo, "rm", "-rq", "--cached", ".", check=False)
    for name in os.listdir(repo):
        if name != ".git":
            p = os.path.join(repo, name)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    for name, src in files.items():
        shutil.copy2(src, os.path.join(repo, name))
    with open(os.path.join(repo, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)
    with open(os.path.join(repo, ".gitattributes"), "w", encoding="utf-8") as f:
        f.write("*.exe binary\n*.apk binary\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    if make_info:
        with open(os.path.join(repo, "version.json"), "w", encoding="utf-8") as f:
            json.dump(make_info(git(repo, "rev-parse", "HEAD")), f, ensure_ascii=False, indent=1)
        git(repo, "add", "version.json")
        git(repo, "commit", "-qm", message + " (version.json)")
    cur = git(repo, "branch", "--show-current")
    for b in git(repo, "branch", "--format=%(refname:short)").split():
        if b != cur:
            git(repo, "branch", "-D", b, check=False)
    print(f"{branch} 올리는 중…")
    git(repo, "push", "-f", "origin", f"HEAD:refs/heads/{branch}")
    print(f"{branch} 올림")


# ---------------- 데스크톱 입퇴실 프로그램 ----------------

PC_README = """# 출결 알림 — 데스크톱 입퇴실 프로그램 (Windows)

학생이 고유번호(휴대폰 뒷번호)를 누르면 부모님께 입실·외출·퇴실 문자가 가는 학원 출결 프로그램.

## 내려받기

**[출결알림.exe 내려받기]({link})** — 판 {ver} ({notes})

## 처음 설치

1. 위 링크로 `출결알림.exe`를 받아 원하는 폴더(예: 바탕화면)에 두고 더블클릭. 파이썬 필요 없음.
   - 'Windows의 PC 보호' 파란 창이 뜨면 **추가 정보 → 실행**.
   - 'Windows 방화벽' 창이 뜨면 **허용** (업무폰이 PC에 붙으려면 필요).
2. 오른쪽 아래 **관리** → 처음 비밀번호 `0000` (설정에서 꼭 바꾸기).
3. 학생 명단: 관리 → 학생 명단 → 양식 내려받기 → 채워서 올리기 (또는 + 학생 추가).
4. 문자: 관리 → 문자·설정 → 발송 방식 (시험 모드 / 알리고 / 업무폰).
   업무폰은 [문자전송 앱](https://github.com/{repo}/tree/release-sms-app)을 깔고 설정창의 QR을 폰 카메라로 찍어 연결.

## 업데이트

자동. 켜 두면 새 판을 받아 두고, 관리 화면 위 **[지금 다시 켜기]** 또는 다음에 켤 때 바뀝니다.
업무폰 문자전송 앱도 이 프로그램이 새 판을 나눠 줍니다 (폰에서 [업데이트]).

## 데이터

학생 명단·출결 기록·설정은 `%APPDATA%\\AttendanceAlert` 에 있어요 (exe를 지우거나 옮겨도 그대로).
"""


def bump_version():
    sys.path.insert(0, PC)
    import version
    today = date.today().strftime("%Y.%m.%d")
    n = int(version.VERSION.rsplit(".", 1)[1]) + 1 if version.VERSION.startswith(today + ".") else 1
    new = f"{today}.{n}"
    with open(os.path.join(PC, "version.py"), "w", encoding="utf-8") as f:
        f.write(f'# exe 판 번호 (release.py pc 가 올릴 때마다 올려 씀). 날짜.그날 몇 번째\nVERSION = "{new}"\n')
    return new


def release_pc(notes):
    if not notes:
        sys.exit('바뀐 점을 적어 주세요: python release.py pc "외출 기능 추가"')
    ver = bump_version()
    print(f"판 {ver} 굽는 중…")
    sys.path.insert(0, PC)
    import make_exe
    exe = make_exe.build()
    name = make_exe.NAME + ".exe"
    data = open(exe, "rb").read()
    info = lambda sha: {"version": ver, "notes": notes, "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(), "url": raw(sha, name)}
    publish("release-pc", {name: exe},
            PC_README.format(link=dl("release-pc", name), ver=ver, notes=notes, repo=OWNER_REPO),
            f"{ver}: {notes}", info)
    print(f"\n판 {ver} 배포 끝: https://github.com/{OWNER_REPO}/tree/release-pc")
    print("소스 저장소 main도 커밋·푸시하세요 (pc/version.py 바뀜)")


# ---------------- 폰 문자전송 앱 ----------------

SMS_README = """# 출결 문자 — 폰 문자전송 앱 (안드로이드)

PC 출결 프로그램이 보낼 문자를 학원 업무폰이 대신 보내 주는 앱. 업무폰 번호로 문자가 나갑니다.

## 내려받기

**[출결문자.apk 내려받기]({link})** — 판 {name}

폰에서 위 링크를 눌러 받고 설치 (처음엔 '출처를 알 수 없는 앱 설치 허용'이 필요해요).

## 연결

1. PC 출결 프로그램 → 관리 → 문자·설정 → 발송 방식 **업무폰** → 저장.
2. 화면의 QR을 폰 카메라로 찍기 → '출결 문자' 앱이 열리며 연결.
3. 문자 권한 허용. 허용 버튼이 막혀 있으면: 설정 → 애플리케이션 → 출결 문자 → 오른쪽 위 ⋮ → **제한된 설정 허용**.
4. 앱의 '배터리 최적화 끄기'도 눌러 두기 (꺼지지 않게).

## 업데이트

1.3부터는 PC 프로그램이 새 판을 나눠 줍니다. 알림이 오면 앱에서 **[새 판 업데이트]** → 설치 창에서 [업데이트].
"""


def release_sms_app():
    rel = os.path.join(ROOT, "phone-app", "release")
    v = json.load(open(os.path.join(rel, "version.json"), encoding="utf-8"))
    apk = os.path.join(rel, "attendsms.apk")
    name = "출결문자.apk"
    data = open(apk, "rb").read()
    info = lambda sha: {"code": v["code"], "name": v["name"], "size": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(), "url": raw(sha, name)}
    publish("release-sms-app", {name: apk}, SMS_README.format(link=dl("release-sms-app", name), name=v["name"]),
            f"문자전송 앱 {v['name']}", info)
    print(f"\n배포 끝: https://github.com/{OWNER_REPO}/tree/release-sms-app")


# ---------------- 폰 입퇴실 앱 ----------------

CHECKIN_README = """# 출결 알림 — 폰 입퇴실 앱 (안드로이드)

**준비 중이에요.** 학원 입구에 둔 폰·태블릿에서 학생이 고유번호를 누르는 입퇴실 화면 앱.
나오면 이 브랜치에 앱 파일과 내려받기 링크가 올라와요.

지금은 [데스크톱 입퇴실 프로그램](https://github.com/{repo}/tree/release-pc)을 쓰세요.
"""


def release_checkin_app():
    publish("release-checkin-app", {}, CHECKIN_README.format(repo=OWNER_REPO), "폰 입퇴실 앱 자리 (준비 중)")
    print(f"\n배포 끝: https://github.com/{OWNER_REPO}/tree/release-checkin-app")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "pc":
        release_pc(" ".join(sys.argv[2:]).strip())
    elif what == "sms-app":
        release_sms_app()
    elif what == "checkin-app":
        release_checkin_app()
    else:
        sys.exit(__doc__)
