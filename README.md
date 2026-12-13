# 출결 알림

학생이 고유번호(보통 휴대폰 뒷번호 4자리)를 누르면 입실 문자가 부모님께 가는 프로그램.

## 내려받기 (쓰는 사람용)

| 무엇 | 브랜치 | 내려받기 |
|---|---|---|
| 데스크톱 입퇴실 프로그램 (Windows) | [release-pc](../../tree/release-pc) | [출결알림.exe](../../raw/release-pc/%EC%B6%9C%EA%B2%B0%EC%95%8C%EB%A6%BC.exe) |
| 폰 앱 (입퇴실 화면 + 문자 보내기) | [release-phone-app](../../tree/release-phone-app) | [출결알림.apk](../../raw/release-phone-app/%EC%B6%9C%EA%B2%B0%EC%95%8C%EB%A6%BC.apk) |

새 판 올리기(만드는 사람용): `python release.py pc "바뀐 점"` / `python release.py phone-app`

```
attendance-alert/
├─ pc/          출결 프로그램 (출결 화면, 관리 화면, 학생 명단, 문자 대기열)
└─ phone-app/   폰 앱 '출결 알림' — 입퇴실 화면(키패드) + 문자 보내기, 기기마다 골라 켬
```

---

## pc/ — 출결 프로그램

```
cd pc
pip install -r requirements.txt
```
`pc\실행.pyw`를 더블클릭하면 출결 화면 창이 뜬다. (브라우저로 열려면 `python pc\app.py` 뒤 http://127.0.0.1:5055)

- **출결 화면** `/` : 숫자 패드(키보드 숫자·Enter도 됨). 같은 고유번호 학생이 여럿이면 이름을 고르게 함.
- **관리 화면** `/admin` : 오른쪽 아래 '관리'. 처음 비밀번호 `0000` → 설정에서 바꾸기.
  - 출결 기록: 날짜별 입실/퇴실, 문자 성공/실패
  - 학생 명단: 엑셀 올리기(양식 내려받기 있음), 직접 추가·수정·빼기
  - 문자·설정: 학원 이름, 문자 문구, 퇴실 처리 여부, 다시 누름 무시 시간, 발송 방식

**자동 업데이트**: `실행.pyw`를 켤 때마다 깃허브에서 `git pull --ff-only`. 새 판을 받으면 새 파일로 다시 켜짐
(requirements.txt가 바뀌었으면 패키지도 설치). 기록은 `%APPDATA%\AttendanceAlert\업데이트_기록.txt`, 관리 화면 위에 '판 날짜 커밋'이 보임.
끄려면 `--no-update` 또는 환경 변수 `ATTEND_NO_UPDATE=1`.
exe 판(`pc\make_exe.py`로 구움)은 `release-pc` 브랜치의 version.json을 보고 새 exe를 받아 둠 → 관리 화면 [지금 다시 켜기] 또는 다음에 켤 때 바뀜.

**PC 찾기**: UDP 5057번. 업무폰이 'ATTENDSMS_FIND'를 방송하면 'ATTENDSMS_HERE 5055'로 대답 → PC 주소가 바뀌어도 폰이 다시 찾아 붙음.

관리 화면은 이 PC에서만 열린다. 같은 와이파이의 다른 기기는 연결 코드가 있어야 `/api/phone/`과 폰용 출결 화면 `/phone-kiosk`를 쓸 수 있다.

### 학생 명단 엑셀

머리글: `이름`, `학교`, `학생번호`, `부모님번호`, `고유번호`(선택)
- 비슷한 이름도 알아봄 (본인번호, 학부모번호, 보호자번호 등)
- 고유번호를 비우면 학생번호 뒤 4자리 (학생번호가 없으면 부모님번호 뒤 4자리)
- 같은 이름 + 같은 학교면 같은 학생으로 보고 고침

### 문자 발송 (관리 > 문자·설정 에서 고름)

- `시험 모드`(기본): 실제로 보내지 않고 `%APPDATA%\AttendanceAlert\문자_시험기록.txt`에 남김
- `알리고`: 알리고 가입 → 발신번호 등록 → API Key 발급 → **발송 서버 IP 등록** → 설정에 Key·아이디·발신번호 입력.
  (아직 실제 계정으로 시험 안 해 봄)
- `업무폰`: 업무폰에 '출결 알림' 앱을 깔고, '폰·태블릿 연결'의 QR을 찍고 '문자 보내기'를 고름.
  - PC 프로그램이 문자를 대기열에 넣으면 폰이 3초마다 가져가 자기 번호로 보내고 결과를 알려 줌
  - 폰과 PC는 같은 와이파이. 처음 켤 때 Windows 방화벽 창이 뜨면 '허용'
  - 폰이 꺼져 있다가 늦게 붙으면, 설정한 시간(기본 30분)보다 오래된 문자는 안 보냄
  - 문자 한 통은 한글 70자까지. 넘으면 여러 통으로 나뉘어 갈 수 있음

| 파일 | 하는 일 |
|---|---|
| app.py | 웹 서버, 출결·관리 API, 업무폰 API |
| db.py | SQLite 저장 (`%APPDATA%\AttendanceAlert\attendance.db`) |
| excel_io.py | 엑셀 읽기·양식 |
| sms.py | 문자 보내기 (시험 / 알리고 / 업무폰 대기열) |
| 실행.pyw | 서버 켜고 창 띄우기 |

데이터(학생 정보, 비밀값)는 `%APPDATA%\AttendanceAlert`에 있어 깃에 올라가지 않는다.

---

## phone-app/ — 폰 앱 '출결 알림'

- **입퇴실 화면** (KioskActivity): PC의 `/phone-kiosk`를 전체 화면으로 띄움. 화면은 PC 것이라 PC만 업데이트해도 바뀜.
  PC가 꺼져 있으면 못 씀. [설정]으로 나가려면 PC 관리 비밀번호. 화면 고정(안드로이드 앱 고정) 켜고 끄기 가능
- **문자 보내기** (SmsService): PC가 쌓은 문자를 3초마다 가져와 발송. 알리고를 쓰면 필요 없음

`phone-app\build.ps1` 실행 → `phone-app\출결문자.apk` + `phone-app\release\`(PC 프로그램이 폰에 나눠 줄 새 판)
(필요: JDK 17, Android SDK platform 34 + build-tools 34.0.0. Gradle 안 씀)
서명 열쇠 `phone-app\keystore\`는 깃에 안 올라가니 따로 보관. 바뀌면 폰에서 앱을 지우고 다시 깔아야 함.
