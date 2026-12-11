"""출결알림.exe 굽기: python make_exe.py  → pc/배포/출결알림.exe

- exe 하나에 파이썬·부품·화면(templates/static)·업무폰 앱 새 판(phone-app/release)이 다 들어간다.
  (받는 사람은 파이썬 필요 없음. 데이터는 %APPDATA%\\AttendanceAlert)
- 굽는 중간 파일은 원드라이브에 쌓이지 않게 임시 폴더에서.
- 배포/출결알림.exe가 켜져 있으면 덮어쓸 수 없어서 임시 폴더에 남긴다.
필요: pip install pyinstaller
"""
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DIST = os.path.join(HERE, "배포")
WORK = os.path.join(tempfile.gettempdir(), "AttendanceAlert_굽기")
NAME = "출결알림"


def build():
    """exe를 굽고 그 경로를 돌려준다"""
    import PyInstaller.__main__
    phone_rel = os.path.join(REPO, "phone-app", "release")
    if not os.path.exists(os.path.join(phone_rel, "attendsms.apk")):
        sys.exit("phone-app/release/attendsms.apk가 없어요 — 먼저 phone-app/build.ps1 을 돌리세요.")
    built = os.path.join(WORK, "dist")
    PyInstaller.__main__.run([
        os.path.join(HERE, "실행.pyw"),
        "--name", NAME,
        "--onefile", "--windowed", "--noconfirm", "--clean",
        "--icon", os.path.join(HERE, "icon.ico"),
        "--add-data", os.path.join(HERE, "templates") + os.pathsep + "templates",
        "--add-data", os.path.join(HERE, "static") + os.pathsep + "static",
        "--add-data", phone_rel + os.pathsep + "phone-release",
        "--distpath", built, "--workpath", WORK, "--specpath", WORK,
        "--paths", HERE,
        "--hidden-import", "version", "--hidden-import", "app", "--hidden-import", "discovery",
        "--exclude-module", "tkinter",
    ])
    exe = os.path.join(built, NAME + ".exe")
    os.makedirs(DIST, exist_ok=True)
    dst = os.path.join(DIST, NAME + ".exe")
    try:
        shutil.copy2(exe, dst)
    except PermissionError:
        dst = os.path.join(tempfile.gettempdir(), NAME + "_새판.exe")
        shutil.copy2(exe, dst)
        print(f"\n배포/{NAME}.exe가 켜져 있어 바꾸지 못했어요. 새 판은 여기: {dst}")
    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\n완료: {dst}  ({os.path.getsize(dst) / 1e6:.1f}MB)")
    return dst


if __name__ == "__main__":
    build()
