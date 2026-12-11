"""출결 알림 실행: 깃허브에서 새 판을 받고, 서버를 켜고 출결 화면 창을 연다. (관리 화면은 창 오른쪽 아래 '관리')"""
import self_update

self_update.run()  # 다른 파일을 읽기 전에 최신 판 받기 (받았으면 새 판으로 다시 켜짐)

import threading
import time
import urllib.request

import webview

import app

PORT = 5055
URL = f"http://127.0.0.1:{PORT}/"


def _server_up():
    try:
        urllib.request.urlopen(URL, timeout=1)
        return True
    except Exception:
        return False


if not _server_up():  # 이미 켜져 있으면 창만 연다
    threading.Thread(target=app.run, kwargs={"port": PORT}, daemon=True).start()
    for _ in range(50):
        if _server_up():
            break
        time.sleep(0.1)

webview.create_window("출결 알림", URL, width=1100, height=820, min_size=(700, 600), text_select=True)
webview.start()
