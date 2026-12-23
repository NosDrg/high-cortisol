"""Fill adjacent visible text fields, leaving any submission to a separate GUI action."""
from __future__ import annotations

import unicodedata

from . import special


def schema(instruction: str) -> dict | None:
    if not special._desktop(instruction):
        return None
    return special._tool(
        "gui_steps",
        "Sau khi xem ảnh gui và xác định ô trống đầu tiên đang có tiêu điểm, nhập 1–4 ô "
        "văn bản trống liên tiếp theo thứ tự Tab đã biết. Trả ảnh để kiểm tra từng ô. "
        "Không tự lưu, duyệt hay gửi. Dùng gui riêng cho nút lưu hoặc nội dung nhiều dòng.",
        {"fields": {"type": "array", "minItems": 1, "maxItems": 4,
                    "items": {"type": "string", "minLength": 1, "maxLength": 240},
                    "description": "Mỗi ô một chuỗi một dòng, tổng tối đa 480 ký tự."}},
        ["fields"],
    )


def _valid(fields):
    return (isinstance(fields, list) and 1 <= len(fields) <= 4
            and all(isinstance(s, str) and 1 <= len(s) <= 240 and s.strip()
                    and all(unicodedata.category(c) not in {"Cc", "Cs", "Zl", "Zp"} for c in s)
                    for s in fields)
            and sum(map(len, fields)) <= 480)


# Sent only to the task's environment. The fixed sequence has no clicks, Return,
# shortcuts, submit, arbitrary shell commands, app APIs or retry on ambiguous I/O.
_FILL = r"""
import http.client, json, os, subprocess, time
from pathlib import Path

def main():
    deadline = time.monotonic() + 21
    if desktop == "remote":
        headers = {"Content-Type": "application/json",
                   "Authorization": "Bearer " + Path("/app/.gui_token").read_text().strip()}
    else:
        os.environ["DISPLAY"] = ":99"

    def send(text=None):
        timeout = min(6, deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError()
        if desktop == "x11":
            args = (["key", "--clearmodifiers", "Tab"] if text is None else
                    ["type", "--clearmodifiers", "--delay", "20", "--", text])
            subprocess.run(["xdotool", *args], check=True, timeout=timeout,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            payload = ({"type": "key", "keys": ["Tab"]} if text is None else
                       {"type": "type", "text": text})
            conn = http.client.HTTPConnection("gui.local", 8000, timeout=timeout)
            try:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                conn.request("POST", "/v1/action", body, headers)
                res = conn.getresponse()
                if res.status != 204:
                    if res.status != 200 or (res.length is not None and res.length > 65536):
                        raise ValueError()
                    data = res.read(65537)
                    if len(data) > 65536 or res.length:
                        raise ValueError()
                    obj = json.loads(data)
                    if (not isinstance(obj, dict) or obj.get("error")
                            or obj.get("ok", True) is not True or obj.get("success", True) is not True
                            or not ("ok" in obj or "success" in obj or obj.get("status") in ("ok", "success"))):
                        raise ValueError()
            finally:
                conn.close()
        time.sleep(0.08)

    for index, value in enumerate(fields):
        if index:
            send()
        send(value)
    time.sleep(0.3)

try:
    main()
except Exception:
    print("GUI_UNCERTAIN")
else:
    print("GUI_TYPED")
"""


async def call(args, container) -> str | list[dict]:
    from .actions import program

    desktop = special._desktop(container.task)
    if not desktop or getattr(container, "finished", False):
        return "Ngoài phạm vi công cụ. Không có phiên desktop đang hoạt động."
    if not isinstance(args, dict) or set(args) != {"fields"} or not _valid(args["fields"]):
        return "Sai công cụ. Cần fields gồm 1–4 chuỗi một dòng, mỗi ô 1–240 ký tự, tổng tối đa 480."
    if not getattr(container, "gui_seen", False):
        return "Chưa thể nhập. Dùng gui chụp màn hình, kiểm tra tiêu điểm ô trống và thứ tự Tab."

    # Consume the prior observation before the first await, including on failure.
    # A second batch requires a fresh gui observation, even if this call timed out.
    container.gui_seen = False
    source = f"desktop = {desktop!r}\nfields = {ascii(args['fields'])}\n" + _FILL
    try:
        sent = await container.shell(program(source, isolated=True)) == "GUI_TYPED"
    except Exception:
        sent = False
    message = ("Đã gõ, chưa lưu. Kiểm tra từng ô trên ảnh trước khi dùng gui để lưu hoặc gửi."
               if sent else "Chưa thể xác nhận nhập đủ. Có thể đã gõ một phần. Không lặp lại cả dãy.")
    try:
        result = await special.run_special("gui", {"operation": "screenshot"}, container.task,
                                           container.shell, container.view_image)
    except Exception:
        result = None
    if not isinstance(result, list) or not any(b.get("type") == "image_url" for b in result):
        return message + " Thiếu ảnh xác minh. Dùng gui screenshot trước khi thao tác tiếp."
    return [{"type": "text", "text": message}, *result]
