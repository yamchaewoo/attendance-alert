"""학생 명단 엑셀 읽기 / 양식 만들기."""
import io

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

import db

# 머리글 이름이 조금 달라도 알아보도록
ALIASES = {
    "name": ["이름", "학생명", "성명", "학생이름"],
    "school": ["학교", "학교명"],
    "student_phone": ["본인번호", "학생번호", "학생연락처", "학생전화", "학생휴대폰", "본인연락처", "학생핸드폰"],
    "parent_phone": ["부모번호", "부모님번호", "학부모번호", "보호자번호", "학부모연락처",
                     "부모연락처", "보호자연락처", "학부모전화", "부모님연락처", "학부모"],
    "code": ["고유번호", "출결번호", "출석번호"],
}
TEMPLATE_HEADERS = ["이름", "학교", "학생번호", "부모님번호", "고유번호"]


def _norm(s):
    return str(s or "").replace(" ", "").strip()


def _map_headers(row):
    found = {}
    for idx, cell in enumerate(row):
        h = _norm(cell)
        for field, names in ALIASES.items():
            if field not in found and h in names:
                found[field] = idx
    return found


def read_students(file_bytes):
    """엑셀에서 학생 목록을 읽는다. (rows, warnings) 반환."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    ws = wb.worksheets[0]
    all_rows = list(ws.iter_rows(values_only=True))
    wb.close()

    header_i, cols = None, {}
    for i, row in enumerate(all_rows[:10]):  # 위쪽 10줄 안에서 머리글 찾기
        cols = _map_headers(row)
        if "name" in cols:
            header_i = i
            break
    if header_i is None:
        raise ValueError("'이름' 머리글을 찾지 못했습니다. 양식을 내려받아 확인해 주세요.")
    if "parent_phone" not in cols:
        raise ValueError("'부모님번호' 머리글을 찾지 못했습니다. 알림 받을 번호가 꼭 필요해요.")

    def cell(row, field):
        i = cols.get(field)
        if i is None or i >= len(row) or row[i] is None:
            return ""
        v = row[i]
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        s = str(v).strip()
        # 엑셀이 숫자로 바꾸며 맨 앞 0이 사라진 휴대폰 번호(1012345678) 되살리기
        if field in ("student_phone", "parent_phone") and s.isdigit() and len(s) == 10 and s.startswith("1"):
            s = "0" + s
        return s

    rows, warnings = [], []
    for n, row in enumerate(all_rows[header_i + 1:], start=header_i + 2):
        name = cell(row, "name")
        if not name:
            continue
        r = {f: cell(row, f) for f in ALIASES}
        if not db.digits(r["parent_phone"]):
            warnings.append(f"{n}번째 줄 {name}: 부모님번호가 비어 있어요 (알림을 못 보냄)")
        if not db.make_code(r["student_phone"], r["parent_phone"], r["code"]):
            warnings.append(f"{n}번째 줄 {name}: 고유번호를 만들 번호가 없어 건너뜀")
            continue
        rows.append(r)
    return rows, warnings


def template_bytes():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "학생명단"
    ws.append(TEMPLATE_HEADERS)
    ws.append(["홍길동", "한빛고", "010-1234-5678", "010-9876-5432", ""])
    ws.append(["김채원", "새솔중", "010-2222-3333", "010-4444-5555", ""])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="4F6BED")
        c.alignment = Alignment(horizontal="center")
    for col, w in zip("ABCDE", [12, 14, 18, 18, 12]):
        ws.column_dimensions[col].width = w
    ws["G1"] = "※ 고유번호를 비워 두면 학생번호 뒤 4자리로 자동 지정됩니다."
    ws["G2"] = "※ 번호 칸은 '텍스트' 서식이거나 하이픈(-)을 넣어 주세요."
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
