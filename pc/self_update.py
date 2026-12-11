"""켤 때 깃허브에서 최신 파일 받아오기.

저장소(git clone 으로 받은 attendance-alert 폴더)이면 출결 프로그램을 띄우기 전에
'git pull --ff-only' 를 한 번 한다. 새 판을 받았으면
  - requirements.txt 가 바뀌었으면 필요한 패키지를 설치하고
  - 새 파일로 프로그램을 다시 띄운다.
받아오기에 실패해도(인터넷 없음, 깃 없음, 이 PC에서 고친 파일과 겹침 등) 그냥 지금 판으로 켠다.
끄려면 --no-update 를 붙이거나 환경 변수 ATTEND_NO_UPDATE=1.
기록: pc/data/업데이트_기록.txt
"""
import os
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FLAG = "--no-update"
LOG = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AttendanceAlert", "업데이트_기록.txt")
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except OSError:
        pass


def _git(*args, timeout=25):
    return subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, creationflags=_NOWIN)


def _head():
    r = _git("rev-parse", "HEAD")
    return r.stdout.strip() if r.returncode == 0 else ""


def run():
    """새 판을 받았으면 새 파일로 다시 띄우고 여기서 끝낸다. 아니면 그냥 돌아간다."""
    if getattr(sys, "frozen", False):
        return  # exe 판은 exe_update.py가 맡음
    if FLAG in sys.argv or os.environ.get("ATTEND_NO_UPDATE") == "1":
        return
    if not os.path.isdir(os.path.join(REPO, ".git")):
        return
    try:
        before = _head()
        r = _git("pull", "--ff-only", "--quiet")
        if r.returncode != 0:
            _log("받아오기 못함, 지금 판으로 켬: " + (r.stderr or r.stdout).strip()[:300])
            return
        after = _head()
    except Exception as e:  # 깃 없음, 시간 초과 등
        _log("건너뜀: " + repr(e)[:300])
        return
    if not before or before == after:
        return
    _log(f"새 판 받음 {before[:7]} -> {after[:7]}")
    try:
        changed = _git("diff", "--name-only", before, after).stdout.split()
        if "pc/requirements.txt" in changed:
            py = sys.executable.replace("pythonw.exe", "python.exe")
            p = subprocess.run([py, "-m", "pip", "install", "-q", "-r", os.path.join(HERE, "requirements.txt")],
                               capture_output=True, text=True, timeout=300, creationflags=_NOWIN)
            _log("패키지 설치 " + ("완료" if p.returncode == 0 else "실패: " + p.stderr.strip()[:300]))
    except Exception as e:
        _log("패키지 설치 건너뜀: " + repr(e)[:300])
    code = subprocess.call([sys.executable, *sys.argv, FLAG])
    sys.exit(code)
