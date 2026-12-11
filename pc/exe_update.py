"""exe 판 자동 업데이트 (ClaudeCal·이지프린트와 같은 방식).

공개 저장소의 version.json 을 켜고 30초 뒤·3시간마다 본다. 새 판이면 '<exe>.new' 로 받아 두고
  - 다음에 켤 때 맨 처음(swap_on_start) 바꿔 넣거나
  - 관리 화면의 [지금 다시 켜기] 로 바로 바꾼다.
(PyInstaller 한 파일 exe는 돌면서도 exe에서 모듈을 읽어서, 돌 때 그 자리에 새 exe를 넣으면 깨진다)
시험용: 환경 변수 ATTEND_UPDATE_URL 로 version.json 주소를 바꿀 수 있다.
"""
import ctypes
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from ctypes import wintypes as _wt

import version as appver

APP_URL = (os.environ.get("ATTEND_UPDATE_URL")
           or "https://raw.githubusercontent.com/yamchaewoo/attendance-alert/release-pc/version.json")
FROZEN = bool(getattr(sys, "frozen", False))
EXE = sys.executable if FROZEN else None

# 관리 화면에 보여 줄 상태
state = {"checked": None, "ready": None, "notes": "", "error": ""}


def _ver(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def app_info():
    req = urllib.request.Request(f"{APP_URL}?t={int(time.time())}",
                                 headers={"User-Agent": "AttendanceAlert-updater", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def download_exe(info, dest):
    """info의 exe를 dest로 받는다 (크기·sha256이 맞을 때만, 이미 맞는 게 있으면 그대로)"""
    if os.path.exists(dest) and os.path.getsize(dest) == info["size"] and _sha(dest) == info["sha256"]:
        return dest
    part = dest + ".download"
    h, size = hashlib.sha256(), 0
    req = urllib.request.Request(info["url"], headers={"User-Agent": "AttendanceAlert-updater"})
    with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
            h.update(chunk)
            size += len(chunk)
    if size != info["size"] or h.hexdigest() != info["sha256"]:
        os.remove(part)
        raise RuntimeError("받은 exe의 크기·검사값이 version.json과 달라요 (올린 직후라 아직 반영 중일 수 있어요)")
    os.replace(part, dest)
    return dest


def check_once():
    """새 판이면 '<exe>.new'로 받아 두고 state['ready']에 판 번호를 적는다."""
    info = app_info()
    state["checked"] = time.strftime("%m/%d %H:%M")
    if _ver(info["version"]) <= _ver(appver.VERSION):
        return
    download_exe(info, EXE + ".new")
    state["ready"] = info["version"]
    state["notes"] = info.get("notes", "")


def _loop():
    time.sleep(30)
    while True:
        try:
            check_once()
            state["error"] = ""
        except Exception as e:  # 인터넷 없음 등 — 다음에 다시
            state["error"] = str(e)[:200]
        time.sleep(3 * 3600)


def start_background():
    if FROZEN:
        threading.Thread(target=_loop, daemon=True).start()


# ---------------- 바꿔 넣기 ----------------

_k32 = ctypes.windll.kernel32
_k32.OpenProcess.restype = _wt.HANDLE
_k32.OpenProcess.argtypes = [_wt.DWORD, _wt.BOOL, _wt.DWORD]
_k32.WaitForSingleObject.argtypes = [_wt.HANDLE, _wt.DWORD]
_k32.CloseHandle.argtypes = [_wt.HANDLE]
_k32.QueryFullProcessImageNameW.argtypes = [_wt.HANDLE, _wt.DWORD, _wt.LPWSTR, ctypes.POINTER(_wt.DWORD)]


def split_wait_args(argv):
    """argv에서 '--wait-pid 1,2' 를 떼어 (나머지, [pid…])"""
    args, pids, it = [], [], iter(argv)
    for a in it:
        if a == "--wait-pid":
            pids = [int(p) for p in next(it, "").split(",") if p.isdigit()]
        else:
            args.append(a)
    return args, pids


def wait_pids(pids, timeout=30):
    end = time.time() + timeout
    for pid in pids:
        h = _k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if h:
            _k32.WaitForSingleObject(h, max(0, int((end - time.time()) * 1000)))
            _k32.CloseHandle(h)


def _others_running(exe):
    """이 exe 파일로 나(와 부모 — 한 파일 exe는 둘로 뜸) 말고 돌고 있는 게 있나"""
    pids, got = (_wt.DWORD * 4096)(), _wt.DWORD()
    ctypes.windll.psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got))
    me = os.path.normcase(exe)
    for pid in pids[:got.value // 4]:
        if pid in (0, os.getpid(), os.getppid()):
            continue
        h = _k32.OpenProcess(0x1000, False, pid)
        if not h:
            continue
        try:
            buf, n = ctypes.create_unicode_buffer(1024), _wt.DWORD(1024)
            if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) and os.path.normcase(buf.value) == me:
                return True
        finally:
            _k32.CloseHandle(h)
    return False


def clean_env():
    """새 exe를 띄우기 전: 이 exe가 풀어 둔 임시 폴더를 새 exe가 이어 쓰지 않게"""
    for k in [k for k in os.environ if k.startswith(("_MEI", "_PYI"))]:
        del os.environ[k]
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"


def swap_on_start(argv):
    """exe로 켤 때 맨 처음. 받아 둔 새 판이 있으면 바꿔 넣고 새 exe를 띄운 뒤 True → 곧바로 끝낼 것"""
    if not EXE:
        return False
    args, pids = split_wait_args(argv)
    if pids:
        wait_pids(pids)
    new, old = EXE + ".new", EXE + ".old"
    try:
        os.remove(old)
    except OSError:
        pass
    if not os.path.exists(new):
        return False
    try:
        if _others_running(EXE):
            return False
        os.replace(EXE, old)  # 돌고 있는 나를 비킴 (이름 바꾸기는 된다)
    except Exception:  # noqa: BLE001
        return False
    try:
        os.replace(new, EXE)
    except OSError:
        os.replace(old, EXE)
        return False
    clean_env()  # 여기부터 모듈을 더 읽으면 안 됨 (exe 자리에 새 판)
    os.startfile(EXE, "open", subprocess.list2cmdline(args))
    return True


def restart_now():
    """[지금 다시 켜기]: 새 exe(바꿔 넣기 담당)를 띄우고 이 프로그램은 끝낸다."""
    clean_env()
    args, _ = split_wait_args(sys.argv[1:])  # 켤 때 받은 옵션은 그대로
    subprocess.Popen([EXE, *args, "--wait-pid", f"{os.getpid()},{os.getppid()}"], cwd=os.path.dirname(EXE),
                     creationflags=0x00000008 | 0x00000200, close_fds=True)
    threading.Timer(0.5, lambda: os._exit(0)).start()
