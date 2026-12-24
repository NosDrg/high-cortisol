"""Write small, single-table reports transcribed by the model from photos."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime

from . import actions, special


@dataclass
class _Table:
    path: str
    header: list[str]
    descriptions: list[str]
    sheet: str | None
    count: int | None
    unique_first: bool
    unreadable: str | None


def _layout(text: str) -> _Table | None:
    paths = actions.targets(text)
    if (len(paths) != 1 or not re.fullmatch(r"/app/output/[\w-][\w .-]*\.(?:xlsx|csv)", paths[0], re.I)
            or not re.search(r"\bảnh\b|\.(?:jpe?g|png)\b", text, re.I)
            or special._desktop(text) or ".session" in text):
        return None
    header, descriptions = [], []
    table = re.search(r"(?m)^[ \t]*\|(.+)\|[ \t]*\r?\n[ \t]*\|[-: |]+\|[ \t]*\r?\n[ \t]*\|(.+)\|", text)
    if table:
        header, descriptions = [[s.strip().strip("\x60") for s in line.split("|")] for line in table.groups()]
    else:
        line = re.search(r"(?im)tiêu đề[^:\n]*:([^\n]+)", text)
        if line:
            header = re.findall(r"[\x60\"“]([^\x60\"”]+)[\x60\"”]", line[1])
    sheet = re.search(r"(?i)\bsheet\s+(?:tên\s+)?[\x60\"“]([^\x60\"”\r\n]+)[\x60\"”]", text)
    missing = re.search(r"(?i)ghi (?:đúng )?cụm\s+[\x60\"“]([^\x60\"”\r\n]+)[\x60\"”]", text)
    plain = text.casefold().replace("*", "")
    group = re.search(r"\bmỗi ([\w ]+?) (?:đúng )?(?:một|1) dòng\b", plain)
    exact = re.search(r"\b(?:đúng|gồm|chỉ ghi) (\d+|một|hai|ba|bốn|năm) dòng dữ liệu\b", plain)
    count = None
    if exact:
        count = int(exact[1]) if exact[1].isdigit() else ["", "một", "hai", "ba", "bốn", "năm"].index(exact[1])
    elif group:
        total = re.search(r"\b(\d+) " + re.escape(group[1]) + r" khác nhau\b", plain)
        if total:
            count = int(total[1])
    unique = bool(group and (count or "chỉ nhập một lần" in plain))
    return _Table(paths[0], header, descriptions, sheet[1] if sheet else None,
                  count, unique, missing[1] if missing else None)


def schema(instruction: str) -> dict | None:
    spec = _layout(instruction)
    if spec is None:
        return None
    desc = (f"Ghi và mở lại {spec.path} từ các ảnh đã đọc. Truyền rows_json dạng chuỗi JSON "
            "chứa mảng hai chiều, dòng đầu là tiêu đề, tiền nguyên đồng là số, mã có số 0 đầu là chuỗi. "
            "Không ghi mẫu thử hoặc suy đoán giá trị.")
    if spec.header:
        desc += " Tiêu đề " + json.dumps(spec.header, ensure_ascii=False)
    if spec.count:
        desc += f". Cần đúng {spec.count} dòng dữ liệu ngoài tiêu đề."
    props = {"rows_json": {"type": "string", "description": "Toàn bộ bảng, gồm tiêu đề và dữ liệu."}}
    if spec.path.lower().endswith(".xlsx"):
        props["sheet_name"] = {"type": "string", "description": "Mặc định " + (spec.sheet or "Sheet")}
    return special._tool("write_table", desc, props, ["rows_json"])


def _validate(spec, args, text):
    xlsx = spec.path.lower().endswith(".xlsx")
    if not isinstance(args, dict) or set(args) - ({"rows_json", "sheet_name"} if xlsx else {"rows_json"}):
        raise ValueError("Dùng đúng tham số của write_table.")
    raw = args.get("rows_json")
    if not isinstance(raw, str) or not 1 <= len(raw) <= 48000:
        raise ValueError("Cần rows_json dạng chuỗi JSON chứa bảng.")
    sheet = args.get("sheet_name", spec.sheet or "Sheet")
    if (not isinstance(sheet, str) or not sheet.strip() or len(sheet) > 31
            or re.search(r"[:\\/?*\[\]\x00-\x1f\ud800-\udfff]", sheet)
            or (spec.sheet and sheet != spec.sheet)):
        raise ValueError("Tên sheet không hợp lệ hoặc khác đề.")
    try:
        rows = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("Không đọc được mảng JSON hai chiều.") from None
    if (not isinstance(rows, list) or len(rows) < 2 or not all(isinstance(r, list) for r in rows)
            or not rows[0] or not all(isinstance(c, str) for c in rows[0])
            or len(set(rows[0])) != len(rows[0]) or any(len(r) != len(rows[0]) for r in rows)):
        raise ValueError("Cần tiêu đề duy nhất và các dòng dữ liệu có cùng số cột.")
    if spec.header and rows[0] != spec.header:
        raise ValueError("Sai tên hoặc thứ tự cột. Kiểm tra dòng tiêu đề trong đề.")
    if spec.count is not None and len(rows) != spec.count + 1:
        raise ValueError(f"Cần đúng {spec.count} dòng dữ liệu, ngoài dòng tiêu đề.")
    for i, row in enumerate(rows):
        if i and row == rows[0]:
            raise ValueError("Không lặp tiêu đề trong dữ liệu.")
        for j, val in enumerate(row):
            if isinstance(val, str):
                clean = val.strip()
                if (not clean or re.search(r"[\x00-\x1f\ud800-\udfff]", val)
                        or re.fullmatch(r"(?i)test\d*|dummy|placeholder|demo|tbd|todo|\.{2,}|…|<[^>]+>", clean)
                        or (not xlsx and clean.startswith(("=", "+", "-", "@")))):
                    raise ValueError(f"Ô dòng {i+1} cột {j+1} trống, không an toàn hoặc chứa dữ liệu thử.")
            elif type(val) not in (float, int) or abs(val) > 10**15 or not math.isfinite(val):
                raise ValueError("Chỉ dùng chữ hoặc số hữu hạn trong từng ô.")
            if not i or val == spec.unreadable:
                continue
            desc = spec.descriptions[j].lower() if j < len(spec.descriptions) else ""
            money = "số nguyên đồng" in desc or (
                not desc and "tiền" in rows[0][j].lower() and "số nguyên đồng" in text.lower())
            if money:
                if type(val) is int:
                    if val < 0:
                        raise ValueError(f"Dòng {i+1} số tiền không được âm.")
                else:
                    if not isinstance(val, str) or not re.fullmatch(r"[0-9]{1,15}", val):
                        raise ValueError(f"Dòng {i+1} cần số tiền nguyên đồng hoặc cụm từ được phép trong đề.")
                    row[j] = int(val)
            if "số 0 ở đầu" in desc and not isinstance(val, str):
                raise ValueError("Giữ mã dưới dạng chuỗi để tránh mất số 0 ở đầu.")
            if ("dd/mm/yyyy" in desc or "ngày/tháng/năm" in desc or
                    ("ngày" in rows[0][j].lower() and isinstance(val, str)
                     and re.fullmatch(r"\d{2}/\d{2}/\d{4}(?: \d{2}:\d{2})?", val))):
                fmt = "%d/%m/%Y %H:%M" if ("hh:mm" in desc or (isinstance(val, str) and " " in val)) else "%d/%m/%Y"
                try:
                    valid = isinstance(val, str) and datetime.strptime(val, fmt).strftime(fmt) == val
                except ValueError:
                    valid = False
                if not valid:
                    raise ValueError("Sai ngày giờ hoặc định dạng ngày giờ.")
    if spec.unique_first and len({str(r[0]).strip() for r in rows[1:]}) != len(rows) - 1:
        raise ValueError("Trùng giá trị ở cột đầu, hãy kiểm tra yêu cầu gộp hoặc loại bản trùng.")
    return rows, sheet


async def call(args, container) -> str:
    spec = _layout(container.task)
    if spec is None or getattr(container, "finished", False):
        return "Ngoài phạm vi công cụ ghi bảng từ ảnh."
    try:
        rows, sheet = _validate(spec, args, container.task)
    except ValueError as exc:
        return "Chưa thể ghi bảng. " + str(exc)
    source = f"path={spec.path!r}\nsheet={sheet!r}\nrows={rows!r}\n" + _COMMIT
    try:
        output = await container.shell(actions.program(source, isolated=spec.path.lower().endswith(".csv")))
    except Exception:
        output = ""
    if output != "TABLE_SAVED":
        return "Chưa thể xác nhận bảng. Kiểm tra tệp, quyền ghi và thư viện openpyxl nếu dùng Excel."
    container.acted = True
    return f"Đã lưu và mở lại {spec.path}, {len(rows)-1} dòng dữ liệu. Kiểm tra nội dung với ảnh gốc."


_COMMIT = r"""
import csv, os, tempfile
from pathlib import Path
root, dest = Path("/app/output"), Path(path)
if dest.parent != root or root.resolve() != root or dest.is_symlink():
    raise ValueError("unsafe output path")
root.mkdir(exist_ok=True)
xlsx = dest.suffix.lower() == ".xlsx"
if xlsx:
    import openpyxl

def check(p):
    if xlsx:
        book = openpyxl.load_workbook(p, read_only=True, data_only=False)
        try:
            if book.sheetnames != [sheet] or [list(r) for r in book.active.values] != rows:
                raise ValueError("bad workbook")
        finally:
            book.close()
    else:
        with p.open("r", encoding="utf-8", newline="") as f:
            if list(csv.reader(f, strict=True)) != [list(map(str, r)) for r in rows]:
                raise ValueError("bad CSV")

tmp = None
try:
    with tempfile.NamedTemporaryFile(dir=root, suffix=dest.suffix, delete=False) as f:
        tmp = Path(f.name)
    if xlsx:
        book = openpyxl.Workbook()
        ws = book.active
        ws.title = sheet
        for i, row in enumerate(rows, 1):
            for j, value in enumerate(row, 1):
                cell = ws.cell(i, j, value)
                if isinstance(value, str):
                    cell.data_type = "s"
        book.save(tmp)
        book.close()
    else:
        with tmp.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
    check(tmp)
    os.replace(tmp, dest)
    tmp = None
    check(dest)
    print("TABLE_SAVED")
finally:
    if tmp is not None:
        tmp.unlink(missing_ok=True)
"""
