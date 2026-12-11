"""같은 와이파이에서 업무폰 앱이 이 PC를 찾을 수 있게 대답해 주는 곳.

폰이 UDP 5057번으로 'ATTENDSMS_FIND' 를 방송하면, 'ATTENDSMS_HERE <웹 포트>' 로 대답한다.
PC 주소는 폰이 대답이 온 곳을 보고 알아낸다. (실제 접속은 연결 코드가 있어야 하므로 여기선 포트만 알려 줌)
"""
import socket
import threading

DISCOVERY_PORT = 5057
ASK = b"ATTENDSMS_FIND"


def _serve(web_port):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("0.0.0.0", DISCOVERY_PORT))
    except OSError:
        return  # 이미 다른 출결 프로그램이 대답 중
    while True:
        try:
            data, addr = s.recvfrom(256)
            if data.strip() == ASK:
                s.sendto(f"ATTENDSMS_HERE {web_port}".encode(), addr)
        except OSError:
            continue


def start(web_port):
    threading.Thread(target=_serve, args=(web_port,), daemon=True).start()
