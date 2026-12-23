"""PDF and screen tools. All file and UI operations run in the task container."""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import PurePosixPath


def _desktop(instruction: str) -> str | None:
    if re.search(r"\bgui\.local:8000\b", instruction, re.I):
        return "remote"
    if re.search(r"\bDISPLAY\s*=\s*:99\b|\bxdotool\b", instruction, re.I):
        return "x11"
    return None


def _tool(name, description, properties, required):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": required, "additionalProperties": False},
    }}


_OPERATIONS = ["screenshot", "click", "double_click", "drag", "scroll", "type", "key", "wait"]
_MODES = ["auto", "text", "image", "info"]


def schemas(instruction: str) -> list[dict]:
    tools = [_tool("document", "Đọc một trang PDF trong container. auto ưu tiên chữ, "
                   "chuyển sang ảnh nếu ít chữ. Dùng image cho dấu, ảnh, chữ viết tay, "
                   "bảng bị mất cột. info trả số trang.", {
        "path": {"type": "string", "description": "PDF trong /app hoặc /tmp"},
        "page": {"type": "integer", "minimum": 1, "description": "Từ 1, mặc định 1"},
        "mode": {"type": "string", "enum": _MODES},
    }, ["path"])]
    ui = _desktop(instruction)
    if not ui:
        return tools
    xmax, ymax = 1279, 719 if ui == "remote" else 799
    props = {
        "operation": {"type": "string", "enum": _OPERATIONS},
        "x": {"type": "integer", "minimum": 0, "maximum": xmax},
        "y": {"type": "integer", "minimum": 0, "maximum": ymax},
        "x2": {"type": "integer", "minimum": 0, "maximum": xmax},
        "y2": {"type": "integer", "minimum": 0, "maximum": ymax},
        "text": {"type": "string", "description": "type nhập nguyên văn vào ô có tiêu điểm"},
        "key": {"type": "string", "description": "Một phím hoặc tổ hợp, vd Tab, Return, ctrl+a"},
        "amount": {"type": "integer", "minimum": -12, "maximum": 12,
                   "description": "scroll theo nấc, dương xuống, âm lên"},
    }
    tools.append(_tool("gui",
                       f"Màn hình 1280×{ymax+1}. Mỗi lệnh trả ảnh mới. Dùng screenshot trước. "
                       "Tọa độ pixel từ góc trên trái. click/scroll cần x,y. drag từ x,y "
                       "đến x2,y2. Không lặp thao tác ghi khi chưa kiểm tra kết quả.",
                       props, ["operation"]))
    return tools


def _integer(value, low, high, key):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key} phải là số nguyên từ {low} đến {high}")
    return value


def _arguments(name, args, instruction):
    if not isinstance(args, dict):
        raise ValueError("Cần đối tượng JSON")
    if name == "document":
        path = args.get("path")
        if not isinstance(path, str) or not path or len(path) > 3000 or "\x00" in path:
            raise ValueError("Đường dẫn PDF không hợp lệ")
        p = PurePosixPath(path)
        if not p.is_absolute():
            p = PurePosixPath("/app") / p
        if (p.parts[:2] not in [("/", "tmp"), ("/", "app")] or
                any(x.startswith(".") for x in p.parts) or p.suffix.lower() != ".pdf"):
            raise ValueError("Chỉ đọc PDF trong /app hoặc /tmp")
        mode = args.get("mode", "auto")
        if mode not in _MODES:
            raise ValueError("Chọn auto, text, image hoặc info")
        return {"path": str(p), "page": _integer(args.get("page", 1), 1, 100000, "page"), "mode": mode}
    ui = _desktop(instruction)
    if name != "gui" or not ui:
        raise ValueError("Không có công cụ này trong môi trường hiện tại")
    op = args.get("operation")
    if op not in _OPERATIONS:
        raise ValueError("Thiếu hoặc sai operation")
    params = {"operation": op, "desktop": ui}
    if ui == "remote" and "field" in args:
        raise ValueError("Bỏ tham số field. Chỉ dùng operation và các tham số của thao tác.")
    if op in ("click", "double_click", "drag", "scroll"):
        for key in ("x", "y", "x2", "y2") if op == "drag" else ("x", "y"):
            maximum = 1279 if key[0] == "x" else (719 if ui == "remote" else 799)
            params[key] = _integer(args.get(key), 0, maximum, key)
    if op == "type":
        value = args.get("text")
        if not isinstance(value, str) or not 0 < len(value) <= 1400 or "\x00" in value:
            raise ValueError("Cần text dài 1–1400 ký tự")
        params["text"] = value
    if op == "key":
        value = args.get("key")
        if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,24}(?:\+[a-zA-Z0-9_]{1,24}){0,3}", value):
            raise ValueError("Cần một phím hoặc tổ hợp nối bằng +")
        params["key"] = value
    if op == "scroll":
        params["amount"] = _integer(args.get("amount", 3), -12, 12, "amount")
        if params["amount"] == 0:
            raise ValueError("amount phải khác 0")
    return params


# These snippets are sent through Harbor's environment.exec via the caller's shell.
# No image bytes, authentication headers, or raw exceptions are printed.
_COMMON = r'''
import json, os, re, shutil, subprocess, tempfile, time
from pathlib import Path

def emit(label, image=None, body=None):
    print("MEDIA_RESULT " + json.dumps([label, image], ensure_ascii=False))
    if body is not None:
        print(body)
    raise SystemExit(0)

def cmd(*args, timeout=8):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=timeout).stdout

def png():
    fd, name = tempfile.mkstemp(prefix="t2-view-", suffix=".png", dir="/tmp")
    os.close(fd)
    return name

def image_result(label, dest):
    with open(dest, "rb") as f:
        if f.read(8) != b"\x89PNG\r\n\x1a\n":
            emit(label + " • Không nhận được ảnh PNG hợp lệ.")
    emit(label, dest)
'''

_PDF = r'''
def main():
    path = Path(p["path"]).resolve(strict=True)
    if path.parts[:2] not in [("/", "app"), ("/", "tmp")] or path.suffix.lower() != ".pdf" or not path.is_file():
        emit("Đường dẫn PDF nằm ngoài phạm vi.")
    page, mode = p["page"], p["mode"]
    count, doc, image_lib = None, None, None
    try:
        import pymupdf as image_lib
    except ImportError:
        try:
            import fitz as image_lib
        except ImportError:
            pass
    if image_lib is not None and hasattr(image_lib, "open"):
        try:
            doc = image_lib.open(str(path))
            count = len(doc)
        except Exception:
            doc = None
    if count is None and shutil.which("pdfinfo"):
        try:
            info = cmd("pdfinfo", str(path)).decode("utf8", "replace")
            match = re.search(r"(?m)^Pages:\s+(\d+)", info)
            count = int(match.group(1)) if match else None
        except (OSError, subprocess.SubprocessError):
            pass
    reader = None
    if count is None or (not doc and not shutil.which("pdftotext")):
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            count = len(reader.pages)
        except Exception:
            pass
    if mode == "info":
        emit("Số trang PDF: " + str(count) if count is not None else
             "Không xác định được số trang. Kiểm tra tệp và cài PyMuPDF trong container nếu thiếu.")
    if count is not None and page > count:
        emit("Trang ngoài phạm vi. PDF có %d trang." % count)
    label = "Trang %d/%s" % (page, count if count is not None else "?")
    text = ""
    if mode != "image":
        if doc is not None:
            try:
                text = doc[page - 1].get_text("text", sort=True)
            except Exception:
                pass
        if not text.strip() and shutil.which("pdftotext"):
            try:
                text = cmd("pdftotext", "-layout", "-enc", "UTF-8", "-f", str(page),
                           "-l", str(page), str(path), "-").decode("utf8", "replace")
            except (OSError, subprocess.SubprocessError):
                pass
        if not text.strip() and reader:
            text = reader.pages[page - 1].extract_text() or ""
        text = text.strip()
        if mode == "text" or len(text) >= 60:
            emit(label + (" • Trích đoạn, phần cuối đã cắt" if len(text)>12000 else ""),
                 body=text[:12000] or "Không trích được chữ. Dùng mode=image.")
    dest = png()
    if doc is not None:
        try:
            pg = doc[page - 1]
            scale = min(3, 1600 / max(pg.rect.width, pg.rect.height))
            pg.get_pixmap(matrix=image_lib.Matrix(scale, scale), alpha=False).save(dest)
            image_result(label, dest)
        except Exception:
            pass
    if shutil.which("pdftoppm"):
        try:
            cmd("pdftoppm", "-f", str(page), "-l", str(page), "-scale-to", "1600",
                "-singlefile", "-png", str(path), dest[:-4], timeout=12)
            image_result(label, dest)
        except (OSError, subprocess.SubprocessError):
            pass
    emit(label + " • Không kết xuất được ảnh. Kiểm tra PDF và cài PyMuPDF trong container nếu thiếu.", body=text)
'''

_GUI = r'''
def x11(op, dest):
    os.environ["DISPLAY"] = ":99"
    def x(*args):
        cmd("xdotool", *map(str, args), timeout=18)
    if "x" in p:
        x("mousemove", p["x"], p["y"])
    if op in ("click", "double_click"):
        x("click", "--repeat", 2 if op == "double_click" else 1, "--delay", 100, 1)
    elif op == "drag":
        x("mousedown", 1)
        try:
            x("mousemove", p["x2"], p["y2"])
        finally:
            x("mouseup", 1)
    elif op == "scroll":
        x("click", "--repeat", abs(p["amount"]), "--delay", 70, 5 if p["amount"] > 0 else 4)
    elif op == "key":
        key = p["key"]
        x("key", "--clearmodifiers", {"Enter":"Return","Esc":"Escape"}.get(key, key))
    elif op == "type":
        x("type", "--clearmodifiers", "--delay", 10, "--", p["text"])
    if op != "screenshot":
        time.sleep(0.7 if op == "wait" else 0.25)
    cmd("import", "-window", "root", dest)

def remote(op, dest):
    import urllib.request as u
    from http.client import IncompleteRead
    from urllib.error import HTTPError
    # The task session stays in the container, including on HTTP errors.
    class NoRedirect(u.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None
    client = u.build_opener(u.ProxyHandler({}), NoRedirect())
    headers = {"Authorization": "Bearer " + Path("/app/.gui_token").read_text().strip(),
               "Content-Type": "application/json"}
    def request(endpoint, payload=None):
        data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
        req = u.Request("http://gui.local:8000/v1/" + endpoint, data=data, headers=headers)
        return client.open(req, timeout=6)
    notice = ""
    if op not in ("screenshot", "wait"):
        payload = {"type": op}
        if op in ("click", "double_click", "drag", "scroll"):
            payload.update(x=p["x"], y=p["y"])
        if op == "drag":
            payload.update(to_x=p["x2"], to_y=p["y2"])
        elif op == "scroll":
            payload["dy"] = p["amount"]
        elif op == "key":
            payload["keys"] = p["key"].split("+")
        elif op == "type":
            payload["text"] = p["text"]
        try:
            with request("action", payload) as res:
                result = res.read(65536)
                if result.lstrip().startswith(b"{"):
                    obj = json.loads(result)
                    if obj.get("error") or obj.get("ok") is False or obj.get("success") is False:
                        emit("Desktop báo lỗi thao tác. Chụp màn hình để xác nhận trước khi làm tiếp.")
        except (IncompleteRead, json.JSONDecodeError, UnicodeDecodeError):
            # The action may already have taken effect. Observe without repeating it.
            notice = " • Phản hồi không đầy đủ. Xác minh trên ảnh trước khi thao tác tiếp."
        except HTTPError as exc:
            emit("Desktop HTTP %d. Kiểm tra bằng screenshot trước khi tiếp tục." % exc.code)
    if op != "screenshot":
        time.sleep(0.75 if op == "wait" else 0.35)
    with request("screenshot") as res:
        data = res.read(8000001)
    if len(data)>8000000:
        emit("Ảnh màn hình quá lớn.")
    Path(dest).write_bytes(data)
    return notice

def main():
    dest = png()
    op = p["operation"]
    notice = ""
    if p["desktop"] == "x11":
        x11(op, dest)
        shape = "1280×800"
    else:
        notice = remote(op, dest)
        shape = "1280×720"
    image_result("Màn hình " + shape + " • " + op + notice, dest)
'''

_ENTRY = r'''
try:
    main()
except Exception as exc:
    emit("Lỗi " + type(exc).__name__ + ". " +
         ("Kiểm tra tệp PDF và công cụ đọc trong container." if "mode" in p else
          "Kiểm tra lại bằng screenshot trước khi thử thao tác khác."))
'''


async def run_special(name: str, args: dict, instruction: str, shell, view_image) -> str | list[dict]:
    """Execute a single observation/action without retrying a potentially committed action."""
    try:
        params = _arguments(name, args, instruction)
    except ValueError as exc:
        return str(exc)
    source = _COMMON + "\np = json.loads(" + repr(json.dumps(params)) + ")\n"
    source += (_PDF if name == "document" else _GUI) + _ENTRY
    script = "python3 -I - <<'END_TRACK2_MEDIA'\n" + source + "\nEND_TRACK2_MEDIA"
    try:
        async with asyncio.timeout(35):
            output = await shell(script)
            match = re.search(r"(?m)^MEDIA_RESULT (.+)$", output)
            if not match:
                return "Không đọc được kết quả. Kiểm tra python3 và trạng thái trước khi thử lại."
            label, path = json.loads(match.group(1))
            if path is None:
                return (label + "\n" + output[match.end():].strip()).strip()
            if not re.fullmatch(r"/tmp/t2-view-[a-zA-Z0-9_-]+\.png", path):
                return "Đường dẫn ảnh không hợp lệ."
            image = await view_image(path)
            if isinstance(image, str):
                return label + " • " + image
            return [{"type":"text", "text":label}, *image]
    except (TimeoutError, OSError, ValueError, TypeError, RuntimeError) as exc:
        return f"{type(exc).__name__}. Kiểm tra trạng thái trước khi lặp lại thao tác."

