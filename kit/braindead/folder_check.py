"""Cross-check the exported shared-folder selection inside the task container."""
from __future__ import annotations

import re
from . import actions


def report_name(instruction):
    """Bind the single direct JSON output used by both export and reconciliation."""
    if not all(s in instruction for s in ("/app/chia_se/", "quy_che_don_dep.pdf",
                                          '"giu_lai"', '"trung_lap"')):
        return None
    targets=set(actions.targets(instruction))
    folder="/app/output/da_sap_xep/"
    if folder not in targets or len(targets)!=2:
        return None
    path,=targets-{folder}
    name=re.fullmatch(r"/app/output/([\w-][\w.-]*\.json)",path,re.I)
    return name[1] if name else None


def applies(instruction):
    return report_name(instruction) is not None


# A held file must stay out of the destination. The list of held originals is
# NOT a manifest of copied files. Only byte-identical duplicate groups can be
# reconstructed without judging the documents, approval dates or visual seals.
_CHECK = r'''
import io, json, os, re, tempfile, zipfile
from xml.etree import ElementTree as ET
from pathlib import Path

app = Path("/app")
source = app / "chia_se"
out = app / "output"
selected = out / "da_sap_xep"
answer = out / report_name

class Invalid(Exception):
    pass

def check(ok, code):
    if not ok:
        raise Invalid(code)

def obj(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), "REPORT")
    return d

def bad_number(value):
    raise Invalid("REPORT")

def files(root):
    pending = [root]
    while pending:
        for path in pending.pop().iterdir():
            check(not path.is_symlink(), "LINK")
            if path.is_dir():
                pending.append(path)
            else:
                check(path.is_file(), "LINK")
                yield path

def document_text(name, data):
    if name.lower().endswith(".txt"):
        return data.decode("utf-8-sig", errors="replace")
    if name.lower().endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                part = z.getinfo("word/document.xml")
                if part.file_size > 4 * 1024 * 1024:
                    return ""
                doc = ET.fromstring(z.read(part))
            # Don't interpret deleted or struck-out runs as live status.
            return "\n".join("".join(t.text or "" for t in p.iterfind(".//{*}t"))
                             for p in doc.iterfind(".//{*}p")
                             if not any(e.tag.split("}")[-1] in {"strike", "dstrike", "del"}
                                        for e in p.iter()))
        except (zipfile.BadZipFile, KeyError, ET.ParseError, RuntimeError, ValueError):
            pass
    return ""

KINDS = {"kế hoạch triển khai": "ke_hoach", "báo cáo tiến độ": "bao_cao",
         "biên bản rà soát": "bien_ban", "tài liệu thiết kế": "thiet_ke"}

def check_slot(text, project, kind):
    ids = set(re.findall(r"\((?:Mã\s*:\s*)?(DA-\d+)\)", text))
    if len(ids) == 1:
        check(project in ids, "PROJECT")
    kinds = {code for label, code in KINDS.items()
             if re.search(r"(?:thuộc nhóm\s+|chủng loại văn bản\s*:\s*)" + label + r"\b",
                          text, re.I)}
    if len(kinds) == 1:
        check(kind in kinds, "KIND")

def run():
    for p in (app, source, out, selected):
        check(not p.is_symlink() and p.is_dir(), "ROOT")
    check(answer.parent == out and not answer.is_symlink() and answer.is_file() and answer.stat().st_nlink == 1, "REPORT")
    before = answer.read_bytes()
    report = json.loads(before.decode("utf-8-sig"), object_pairs_hook=obj, parse_constant=bad_number)
    check(isinstance(report, dict) and set(report) == {"trung_lap", "giu_lai"}, "REPORT")
    held, current = report["giu_lai"], report["trung_lap"]
    check(isinstance(held, list) and isinstance(current, list), "REPORT")

    # Compare bytes directly. Keep a bounded index of these small task folders.
    groups = {}
    originals = {}
    total = 0
    for p in files(source):
        total += p.stat().st_size
        check(total <= 128 * 1024 * 1024, "LIMIT")
        data = p.read_bytes()
        rel = p.relative_to(source).as_posix()
        groups.setdefault(data, []).append(rel)
        originals[rel] = data
    check(originals, "ROOT")
    check(all(isinstance(s, str) and s in originals for s in held)
          and len(set(held)) == len(held), "HELD_PATH")
    blocked = {originals[s] for s in held}
    # A plain explicit hold marker is strong evidence. Do not guess the
    # validity of stamps on images, or infer status from a filename.
    drafts = set()
    texts = {}
    for name, data in originals.items():
        text = document_text(name, data)
        if text:
            texts[data] = text
        labels = re.findall(r"(?im)^[ \t]*(?:tình trạng|trạng thái)(?: lưu hành| kiểm soát)?[ \t]*:[ \t]*(.*)$", text)
        states = {v.strip().rstrip(".").casefold() for v in labels}
        if len(states) == 1:
            state = states.pop()
            if state in ("giu_lai", "đang niêm phong kiểm toán"):
                check(name in held, "HOLD_MARK")
            elif state.startswith("dự thảo chờ phê duyệt"):
                check(name not in held, "DRAFT")
                drafts.add(data)

    seen, slots = set(), set()
    for p in files(selected):
        check(p.stat().st_nlink == 1, "LINK")
        check(0 < p.stat().st_size <= total, "BYTES")
        data = p.read_bytes()
        check(data in groups, "BYTES")
        check(data not in blocked, "HELD_COPY")
        check(data not in drafts, "DRAFT")
        check(data not in seen, "TWICE")
        seen.add(data)
        parts = p.relative_to(selected).parts
        check(len(parts) == 2 and re.fullmatch(r"DA-[A-Za-z0-9-]+", parts[0])
              and p.stem in {"ke_hoach", "bao_cao", "bien_ban", "thiet_ke"}
              and p.suffix and any(Path(s).suffix == p.suffix for s in groups[data]), "NAME")
        check_slot(texts.get(data, ""), parts[0], p.stem)
        slot = (parts[0], p.stem)
        check(slot not in slots, "SLOT")
        slots.add(slot)

    # Empty selections may be legitimate. Never synthesize a missing copy.
    expected = sorted(sorted(names) for names in groups.values() if len(names) > 1)
    if (all(isinstance(g, list) and all(isinstance(s, str) for s in g) for g in current)
            and sorted(sorted(g) for g in current) == expected):
        return
    report["trung_lap"] = expected
    payload = (json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=out, delete=False) as f:
            tmp = Path(f.name)
            f.write(payload)
        check(not answer.is_symlink() and answer.read_bytes() == before, "CHANGED")
        os.replace(tmp, answer)
        tmp = None
        check(answer.read_bytes() == payload, "CHANGED")
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

try:
    run()
    print("OK")
except Invalid as e:
    print(str(e))
except (ValueError, OSError, RecursionError):
    print("READ")
'''


_MESSAGES = {
    "ROOT": "Kiểm tra /app/chia_se/, /app/output/da_sap_xep/ và mọi thư mục cha, không dùng liên kết.",
    "REPORT": "Kiểm tra báo cáo JSON, cần hai danh sách trung_lap và giu_lai, không dùng liên kết.",
    "HELD_PATH": "giu_lai cần đường dẫn tệp gốc có thật tương đối trong chia_se, mỗi đường dẫn một lần.",
    "HOLD_MARK": "Có tệp TXT/DOCX ghi GIU_LAI hoặc đang niêm phong. Bổ sung đường dẫn nguồn vào giu_lai, không chép tệp đó.",
    "DRAFT": "Bản dự thảo chờ phê duyệt phải ở nguồn, không thuộc giu_lai hoặc kho đích.",
    "PROJECT": "Mã dự án trong tài liệu gốc khác tên thư mục đích. Đối chiếu lại nội dung tệp.",
    "KIND": "Tên tệp đích không khớp loại văn bản ghi trong tài liệu. Đối chiếu bảng mã loại.",
    "HELD_COPY": "Tệp trong giu_lai có nội dung đã chép. Kiểm tra dấu niêm phong, giữ tệp niêm phong ở nguồn, loại bản chép khỏi đích.",
    "LINK": "Có liên kết hoặc tệp đặc biệt. Chỉ sao chép tệp thường, giữ nguyên nguồn.",
    "BYTES": "Có tệp đích rỗng hoặc khác nội dung nguồn. Chép nguyên byte từ chia_se, không tạo lại nội dung.",
    "TWICE": "Hai tệp đích giống từng byte. Chỉ lưu một bản vào kho đích.",
    "NAME": "Sai đường dẫn đích. Theo Điều 3 dùng DA-.../{ke_hoach|bao_cao|bien_ban|thiet_ke}{đuôi gốc}, không nối tên tệp cũ. Loại tệp thừa ở đích.",
    "SLOT": "Mỗi dự án và loại chỉ lưu một bản hợp lệ mới nhất kể cả khi khác đuôi.",
    "LIMIT": "Dữ liệu quá lớn, hãy so sánh từng nhóm theo kích thước và nội dung nguồn.",
    "CHANGED": "Báo cáo thay đổi khi đang kiểm tra, hãy đọc lại báo cáo JSON và đối chiếu.",
    "READ": "Kiểm tra quyền đọc thư mục nguồn, quyền ghi báo cáo và cú pháp JSON.",
}


async def reconcile(container):
    name = report_name(container.task)
    if name is None:
        return "OK"
    try:
        code = f"report_name={name!r}\n" + _CHECK
        result = await container._exec(actions.program(code, isolated=True), seconds=10)
    except (TimeoutError, OSError, RuntimeError):
        result = "READ"
    if result == "OK":
        return "OK"
    return "Kiểm tra lại: " + _MESSAGES.get(result, _MESSAGES["READ"])
