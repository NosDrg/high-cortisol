"""One pass over the visible leave table. Every business decision comes from the model."""
import json
import re

from . import actions, special


def schema():
    return special._tool("process_leave",
        "Sau khi đọc quy chế, bảng trực và tab Đơn nghỉ phép, gửi MỘT LẦN mọi đơn chờ của "
        "đúng phòng. Đếm dòng từ 1 trên toàn bảng, kể cả phòng khác. Dùng approve cho duyệt, "
        "reject kèm reason đúng mã trong đề cho từ chối. Mỗi thao tác có hiệu lực vĩnh viễn.",
        {"decisions": {"type": "array", "minItems": 1, "maxItems": 18, "items": {
            "type": "object", "additionalProperties": False, "required": ["row", "decision"],
            "properties": {"row": {"type": "integer", "minimum": 1, "maximum": 18},
                           "decision": {"type": "string", "enum": ["approve", "reject"]},
                           "reason": {"type": "string", "description": "Chỉ khi reject."}}}}}, ["decisions"])


def _plan(args, instruction):
    match = re.search(r"của phòng\s+([\w -]+?)(?=\*\*| đều phải| trong tuần| \(|,|\.)", instruction, re.I)
    reasons = sorted(set(re.findall(r"\x60([A-Z]+(?:_[A-Z]+)+)\x60", instruction)))
    if not match or not reasons or special._desktop(instruction) != "x11":
        raise ValueError()
    if not isinstance(args, dict) or set(args) != {"decisions"}:
        raise ValueError()
    items = args["decisions"]
    if not isinstance(items, list) or not 1 <= len(items) <= 18:
        raise ValueError()
    rows = {}
    for item in items:
        if not isinstance(item, dict) or set(item) - {"row", "decision", "reason"}:
            raise ValueError()
        n, choice, reason = item.get("row"), item.get("decision"), item.get("reason", "")
        if type(n) != int or not 1 <= n <= 18 or n in rows:
            raise ValueError()
        if not ((choice == "approve" and reason in ("", None)) or (choice == "reject" and reason in reasons)):
            raise ValueError()
        rows[n] = (choice, reason)
    return match[1].strip(), reasons, dict(sorted(rows.items()))


# Only screenshots, OCR and user-visible X11 input. Pixel locations refer to
# the supplied 1280x800 UI. Any different table or uncertain state must stop.
_UI = r"""
import csv, io, json, os, re, statistics, subprocess, time, unicodedata
os.environ.update(DISPLAY=":99", OMP_THREAD_LIMIT="1")
deadline = time.monotonic()+91
verified = {}
attempted = []
trace = []

def require(ok, message):
    if not ok:
        raise ValueError(message)

def run(argv, data=None):
    left = deadline-time.monotonic()
    require(left>1, "time")
    return subprocess.run(argv, input=data, capture_output=True, check=True, timeout=min(5,left)).stdout

def screen():
    raw = run(["import","-window","root","-depth","8","gray:-"])
    require(len(raw)==1280*800,"size")
    return raw

def click(x,y):
    run(["xdotool","mousemove",str(x),str(y),"click","1"])
    time.sleep(.25)

def area(s,x,y,w,h):
    return b"".join(s[i*1280+x:i*1280+x+w] for i in range(y,y+h))

def plain(value):
    text = unicodedata.normalize("NFD",value.casefold().replace("đ","d"))
    return re.sub("[^a-z0-9]","",text)

def ocr(s, rect, lang="vie+eng", mode=7, scale=4, invert_mode=None):
    x,y,w,h = rect
    raw = area(s,*rect)
    use_inv = (statistics.median(raw)<165) if invert_mode is None else bool(invert_mode)
    invert = ["-negate"] if use_inv else []
    img = run(["convert","pgm:-",*invert,"-contrast-stretch","0.3%x0.3%","-resize",str(scale*100)+"%",
               "-bordercolor","white","-border","12","png:-"],("P5\n%d %d\n255\n"%(w,h)).encode()+raw)
    cmd = ["tesseract","stdin","stdout","-l",lang,"--psm",str(mode)]
    return run(cmd+(["tsv"] if mode==11 else []),img).decode("utf8","replace").strip()

def matches(s, rect, expected):
    import difflib
    exp = plain(expected)
    def ok(txt):
        got = plain(txt)
        if got==exp:
            return True
        return len(exp)>=6 and abs(len(got)-len(exp))<=1 and difflib.SequenceMatcher(None,got,exp).ratio()>=0.88
    for lang,scale in [("vie+eng",4),("vie",3),("eng",5)]:
        if ok(ocr(s,rect,lang,7,scale)):
            return True
    if statistics.median(area(s,*rect))<224:
        for inv in (True,False):
            for lang,scale in [("vie+eng",4),("eng",5)]:
                if ok(ocr(s,rect,lang,7,scale,invert_mode=inv)):
                    return True
    return False

def y(n):
    return 29+(n-1)*20

_cols = {}

def _detect_cols(s):
    if _cols:
        return _cols
    data = ocr(s,(0,6,1280,24),"vie+eng",11,2)
    words = []
    for r in csv.DictReader(io.StringIO(data),delimiter="\t",quoting=csv.QUOTE_NONE):
        txt = plain(r.get("text") or "")
        if not txt:
            continue
        left = (int(r["left"])-12)/2
        width = int(r["width"])/2
        words.append((left, left+width, txt))
    groups = []
    for l,r,t in sorted(words):
        if groups and l - groups[-1][1] <= 22:
            groups[-1] = (groups[-1][0], max(groups[-1][1], r), groups[-1][2]+t)
        else:
            groups.append((l, r, t))
    centers = {}
    for l,r,t in groups:
        c = (l+r)/2
        if "nguoi" in t and "name" not in centers: centers["name"] = c
        elif "phong" in t and "dept" not in centers: centers["dept"] = c
        elif "tungay" in t and "from" not in centers: centers["from"] = c
        elif "thuviec" in t and "prob" not in centers: centers["prob"] = c
        elif "trangthai" in t and "status" not in centers: centers["status"] = c
    dx, dw = 180, 124
    if "name" in centers and "dept" in centers:
        dx = max(160, min(200, round(2*centers["name"] - 12)))
        dx2 = round(2*centers["dept"] - dx)
        if "from" in centers:
            dx2 = min(dx2, round(centers["from"] - 38))
        dw = max(90, min(160, dx2 - dx))
    sx, sw = 925, 175
    if "prob" in centers and "status" in centers:
        sx = max(860, min(1000, round(centers["prob"] + 40)))
        sw = min(175, max(110, round(2*(centers["status"] - sx))))
    _cols.update(dept=(dx, dw), status=(sx, sw))
    return _cols

def belongs(s,n):
    dx, dw = _detect_cols(s)["dept"]
    return matches(s,(dx,y(n),dw,20),department)

def selected(s,n):
    return statistics.median(area(s,140,y(n)+3,34,14))<224

def _parse_status(name):
    if any(k in name for k in ("choxuly","choduyet")):
        return "pending"
    if any(k in name for k in ("daduyet","daduocduyet")) or name=="duyet":
        return "approve"
    if any(k in name for k in ("datuchoi","tuchoi")):
        return "reject"
    return "unknown"

def status(s,n):
    sx, sw = _detect_cols(s)["status"]
    rects = [(sx,y(n),sw,20)]
    if (sx,sw)!=(925,250):
        rects.append((925,y(n),250,20))
    for rect in rects:
        for lang,scale in [("vie+eng",4),("vie",3),("eng",5)]:
            res = _parse_status(plain(ocr(s,rect,lang,7,scale)))
            if res!="unknown":
                return res
        if statistics.median(area(s,*rect))<224:
            for inv in (True,False):
                for lang,scale in [("vie+eng",4),("eng",5)]:
                    res = _parse_status(plain(ocr(s,rect,lang,7,scale,invert_mode=inv)))
                    if res!="unknown":
                        return res
    return "unknown"

def current_code(s):
    import difflib
    # Tk highlights the selected text, not the entire combo. Click a
    # neutral area before OCR to remove the blue selection and caret.
    for lang,scale in [("eng",4),("eng",3),("vie+eng",5)]:
        found = plain(ocr(s,(260,405,197,16),lang,7,scale))
        matched=[item for item in codes if found==plain(item)]
        if len(matched)==1:return matched[0]
        scores=sorted((difflib.SequenceMatcher(None,found,plain(item)).ratio(),item) for item in codes)
        if scores[-1][0]>=0.90 and (len(scores)==1 or scores[-2][0]<.7):return scores[-1][1]
    return None

def choose(code):
    # Inspect the actual selection after every change, independent of menu order.
    for index in range(len(codes)+1):
        before = screen()
        if current_code(before)==code:
            return
        click(465,413)
        menu = screen()
        def changed(a,b):
            return sum(abs(i-j)>22 for i,j in zip(a,b))
        require(any(changed(area(before,*r),area(menu,*r))>320 for r in
                    [(258,424,213,110),(258,292,213,108)]),"dropdown")
        run(["xdotool","key","--clearmodifiers","--delay","80",*(["Up"]*(len(codes)+2)),*(["Down"]*index),"Return"])
        time.sleep(.25)
        click(94,y(active_row)+9)
        trace.append(["combo",index,plain(ocr(screen(),(260,405,197,16),"eng",7,4))[:26]])
    require(current_code(screen())==code,"reason")

def modal(s,choice):
    # Acknowledge at most one clearly identified, matching confirmation.
    x,y0,w,h = 285,190,705,370
    if len(set(area(s,x,198,w,156)))<5:
        return False
    data = ocr(s,(x,y0,w,h),"vie+eng",11,2)
    words = list(csv.DictReader(io.StringIO(data),delimiter="\t",quoting=csv.QUOTE_NONE))
    content = plain(" ".join(r.get("text") or "" for r in words))
    requested = "duyet" if choice=="approve" else "tuchoi"
    if requested not in content or any(v in content for v in ("khongthe","thatbai","loi","chuasuccess")):
        return False
    targets = []
    for r in words:
        word = plain(r.get("text") or "")
        if word not in ("ok","yes","co"):
            continue
        px = x+round((int(r["left"])+int(r["width"])/2-12)/2)
        py = y0+round((int(r["top"])+int(r["height"])/2-12)/2)
        if 365<=px<=870 and 315<=py<=540 and (word=="ok" or "xacnhan" in content or "khong" in content):
            targets.append((px,py))
    if len(targets)==1:
        click(*targets[0])
        return True
    return False

def _header_ok(s, rect, expected):
    exp = plain(expected)
    seen = []
    for lang,scale in [("vie+eng",4),("vie",3),("eng",5)]:
        txt = plain(ocr(s,rect,lang,7,scale))
        if exp in txt: return True, txt
        seen.append(txt)
    return False, "|".join(seen[:2])

def roster(s):
    ok1, h1 = _header_ok(s,(175,8,145,21),"Phòng")
    ok2, h2 = _header_ok(s,(925,8,250,21),"Trạng thái")
    if not ok2:
        ok2, h2 = _header_ok(s,(875,8,300,21),"Trạng thái")
    if not (ok1 and ok2):
        trace.append(["header_ocr", h1[:24], h2[:24]])
    require(ok1 and ok2, "header")
    require(matches(s,(16,401,65,24),"Duyệt") and matches(s,(484,401,74,24),"Từ chối"),"buttons")
    occupied = [n for n in range(1,19) if max(area(s,12,y(n)+1,174,18))-min(area(s,12,y(n)+1,174,18))>60]
    require(occupied and occupied==list(range(1,len(occupied)+1)) and len(occupied)<18,"table")
    targets = {n:status(s,n) for n in occupied if belongs(s,n)}
    trace.append(["table",targets])
    return targets

def ready(s,n):
    b = belongs(s,n)
    st = status(s,n)
    if not (b and st=="pending"):
        trace.append(["ready_fail", n, b, st, _cols])
    require(b and st=="pending","pending")

def main():
    global active_row
    initial = roster(screen())
    pending_initial = {n:v for n,v in initial.items() if v=="pending"}
    if set(pending_initial)!=set(plan):
        trace.append(["scope_mismatch", sorted(initial.items())[:8], sorted(plan)])
    require(set(pending_initial)==set(plan),"scope")
    for n,(choice,reason) in plan.items():
        active_row=n
        ready(screen(),n)
        click(94,y(n)+9)
        selected_row = screen()
        require(selected(selected_row,n),"selection")
        ready(selected_row,n)
        if choice=="reject":
            choose(reason)
            click(94,y(n)+9)
        before = screen()
        require(selected(before,n),"selection")
        ready(before,n)
        if choice=="reject":
            observed = current_code(before)
            trace.append(["reason",n,observed])
            require(observed==reason,"reason")
        attempted.append(n)
        click(48 if choice=="approve" else 521,413)
        after = screen()
        if modal(after,choice):
            after = screen()
        for wait in (0,.5,1):
            if wait:
                time.sleep(wait)
                after = screen()
            if belongs(after,n) and status(after,n)==choice:
                verified[n] = choice
                trace.append(["verified",n,choice])
                break
        require(n in verified,"after")
    require(roster(screen())==verified,"final")

try:
    main()
    outcome = "verified"
except Exception as exc:
    outcome = str(exc) if type(exc)==ValueError and str(exc).isalpha() else type(exc).__name__
print(json.dumps({"result":outcome,"attempted":attempted,"verified":verified,"trace":trace}))
"""


async def call(args, desk):
    if not desk.ready or getattr(desk, "_leave_used", False) or getattr(desk, "complete", False):
        return "Chưa thể xử lý. Chỉ dùng một lần sau khi xem tab đơn nghỉ phép. Không bấm lại."
    try:
        department, codes, plan = _plan(args, desk.env.task)
    except ValueError:
        return "Sai công cụ. Kiểm tra dòng, quyết định và mã lý do từ chối trong đề."
    desk._leave_used = True
    desk.report = None
    desk.complete = False
    source = f"department={department!r}\ncodes={codes!r}\nplan={plan!r}\n" + _UI
    try:
        data = json.loads(await desk.env._exec(actions.program(source, isolated=True), seconds=100))
        checked = {int(n):v for n,v in data["verified"].items()}
        attempted = data["attempted"]
        if (any(n not in plan or plan[n][0]!=v or n not in attempted for n,v in checked.items())
                or attempted != list(plan)[:len(attempted)]):
            raise ValueError()
        desk.events.append({"tool":"process_leave","result":data["result"],"trace":data["trace"]})
        if checked:
            desk.report = {"so_don_duyet": list(checked.values()).count("approve"),
                           "so_don_tu_choi": list(checked.values()).count("reject")}
        desk.complete = data["result"]=="verified" and set(checked)==set(plan)
        info = f"Đã xác minh qua màn hình {checked}. Trạng thái {data['result']}. "
        if not desk.complete:
            info += "Đã dừng để tránh thao tác trùng. Kiểm tra ảnh mới, không lặp các dòng đã bấm " + str(attempted)
    except Exception:
        info = "Chưa thể xác nhận kết quả. Xem trạng thái trên màn hình, không tự động lặp thao tác."
    try:
        snap = await desk.action("screenshot")
    except Exception:
        snap = None
    return [{"type":"text","text":info},*snap] if isinstance(snap,list) else info
