"""새 판 올리기 준비: python make_release.py "바뀐 점"

1) version.py 판 번호 올리기 (날짜.그날 몇 번째)
2) exe 굽기 (make_exe.py)
3) 릴리스 저장소(%LOCALAPPDATA%\\AttendanceAlert_릴리스 → 깃허브 yamchaewoo/attendance-alert-app)에
   늘 최신 exe 하나 + version.json + README 만 남게 새로 커밋 (저장소가 커지지 않게 매번 새 역사)
4) 마지막에 올리는 명령(강제 푸시)을 보여 준다 → 그걸 실행하면 끝.
   켜져 있는 출결알림.exe들은 3시간 안에(또는 다음에 켤 때) 새 판을 받는다.

업무폰 앱을 고쳤으면 먼저 phone-app/build.ps1 (exe 안에 새 APK가 들어감).
"""
import json
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.parse
from datetime import date

import make_exe

HERE = os.path.dirname(os.path.abspath(__file__))
REL = os.path.join(os.environ["LOCALAPPDATA"], "AttendanceAlert_릴리스")
OWNER_REPO = "yamchaewoo/attendance-alert-app"
REMOTE = f"https://github.com/{OWNER_REPO}.git"
EXE_NAME = make_exe.NAME + ".exe"
ENC = urllib.parse.quote(EXE_NAME)

README = """# 출결 알림

학생이 고유번호(휴대폰 뒷번호)를 누르면 부모님께 입실·외출·퇴실 문자가 가는 학원 출결 프로그램.

## 내려받기

**[출결알림.exe 내려받기](https://github.com/{repo}/raw/main/{enc})** (판 {ver})

## 처음 설치

1. 위 링크로 `출결알림.exe`를 받아 원하는 폴더(예: 바탕화면)에 두고 더블클릭.
   - 'Windows의 PC 보호' 파란 창이 뜨면 **추가 정보 → 실행**.
   - 'Windows 방화벽' 창이 뜨면 **허용** (업무폰이 PC에 붙으려면 필요).
2. 오른쪽 아래 **관리** → 처음 비밀번호 `0000` (설정에서 꼭 바꾸기).
3. 학생 명단: 관리 → 학생 명단 → 양식 내려받기 → 채워서 올리기 (또는 + 학생 추가).
4. 문자: 관리 → 문자·설정 → 발송 방식 (시험 모드 / 알리고 / 업무폰).
   업무폰은 설정창의 QR을 폰 카메라로 찍어 연결. 업무폰 앱도 이 프로그램이 알아서 새 판을 나눠 줌.

## 업데이트

자동. 켜 두면 새 판을 받아 두고, 관리 화면 위 **[지금 다시 켜기]** 또는 다음에 켤 때 바뀝니다.

## 데이터

학생 명단·출결 기록·설정은 `%APPDATA%\\AttendanceAlert` 에 있어요 (exe를 지우거나 옮겨도 그대로).
"""


def git(*args, check=True):
    r = subprocess.run(["git", "-C", REL, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode:
        sys.exit(f"git {' '.join(args)} 실패:\n{r.stderr}")
    return r.stdout.strip()


def bump_version():
    import version
    today = date.today().strftime("%Y.%m.%d")
    n = int(version.VERSION.rsplit(".", 1)[1]) + 1 if version.VERSION.startswith(today + ".") else 1
    new = f"{today}.{n}"
    with open(os.path.join(HERE, "version.py"), "w", encoding="utf-8") as f:
        f.write(f'# exe 판 번호 (make_release.py가 올릴 때마다 올려 씀). 날짜.그날 몇 번째\nVERSION = "{new}"\n')
    return new


def main():
    notes = " ".join(sys.argv[1:]).strip()
    if not notes:
        sys.exit('바뀐 점을 적어 주세요: python make_release.py "외출 기능 추가"')
    ver = bump_version()
    print(f"판 {ver} 굽는 중…")
    exe = make_exe.build()

    os.makedirs(REL, exist_ok=True)
    if not os.path.isdir(os.path.join(REL, ".git")):
        git("init", "-q")
        git("remote", "add", "origin", REMOTE)
    git("config", "user.name", "yamchaewoo")
    git("config", "user.email", "yamchaewoo@users.noreply.github.com")
    # 매번 새 역사: 옛 exe가 저장소에 쌓이지 않게
    git("checkout", "-q", "--orphan", "release-tmp")
    git("rm", "-rq", "--cached", ".", check=False)
    for name in os.listdir(REL):
        if name != ".git":
            p = os.path.join(REL, name)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    shutil.copy2(exe, os.path.join(REL, EXE_NAME))
    with open(os.path.join(REL, "README.md"), "w", encoding="utf-8") as f:
        f.write(README.format(repo=OWNER_REPO, enc=ENC, ver=ver))
    with open(os.path.join(REL, ".gitattributes"), "w", encoding="utf-8") as f:
        f.write("*.exe binary\n")
    git("add", "-A")
    git("commit", "-qm", f"{ver} exe")
    sha = git("rev-parse", "HEAD")
    # version.json의 주소는 커밋에 고정 → 깃허브 캐시 때문에 옛 exe를 받는 일이 없게
    data = open(exe, "rb").read()
    info = {"version": ver, "notes": notes, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "url": f"https://raw.githubusercontent.com/{OWNER_REPO}/{sha}/{ENC}"}
    with open(os.path.join(REL, "version.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    git("add", "version.json")
    git("commit", "-qm", f"{ver}: {notes}")
    git("branch", "-M", "main")
    for b in git("branch", "--format=%(refname:short)").split():
        if b != "main":
            git("branch", "-D", b, check=False)
    print(f"\n판 {ver} 준비 끝. 올리려면:\n  git -C \"{REL}\" push -f origin main")
    print("그리고 소스 저장소(attendance-alert)도 커밋·푸시 (version.py 바뀜)")


if __name__ == "__main__":
    main()
