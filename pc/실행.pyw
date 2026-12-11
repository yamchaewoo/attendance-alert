"""출결 알림 실행: 새 판을 받고, 서버를 켜고 출결 화면 창을 연다. (관리 화면은 창 오른쪽 아래 '관리')

- 파이썬으로 켜면: 깃허브 저장소에서 git pull (self_update)
- exe로 켜면: 받아 둔 새 exe가 있으면 바꿔 넣고 다시 켬 (exe_update)
"""
import sys

import exe_update

if exe_update.swap_on_start(sys.argv[1:]):
    sys.exit(0)

import self_update

self_update.run()  # 다른 파일을 읽기 전에 최신 판 받기 (받았으면 새 판으로 다시 켜짐)

import threading
import time
import urllib.request

import webview

import app

PORT = app.PORT
URL = f"http://127.0.0.1:{PORT}/"
SERVER_ONLY = "--server-only" in sys.argv  # 창 없이 서버만 (시험용)


def _server_up():
    try:
        urllib.request.urlopen(URL, timeout=1)
        return True
    except Exception:
        return False


if not _server_up():  # 이미 켜져 있으면 창만 연다
    threading.Thread(target=app.run, kwargs={"port": PORT}, daemon=True).start()
    exe_update.start_background()
    for _ in range(50):
        if _server_up():
            break
        time.sleep(0.1)

if SERVER_ONLY:
    while True:
        time.sleep(3600)

webview.settings["ALLOW_DOWNLOADS"] = True  # 학생명단 양식 내려받기 (기본은 막혀 있음 → 저장 창이 뜨게)
webview.create_window("출결 알림", URL, width=1100, height=820, min_size=(700, 600), text_select=True)
webview.start()
