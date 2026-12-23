"""Show a crop of an authorized source photo. The model reads the evidence."""
from __future__ import annotations

import re
from pathlib import PurePosixPath

from . import actions, special


_REGIONS = {"full": [0, 0, 100, 100], "top": [0, 0, 100, 46],
            "middle": [0, 25, 100, 75], "bottom": [0, 50, 100, 100]}
_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
_SOURCE = re.compile(r"""(?<![\w./\\])(/app/files/(?:[\w.-]+/)*(?:[\w.-]+\.(?:png|jpe?g|webp|bmp|tiff?))?)"""
                     r"""(?=$|\.(?=\s|$)|[\s\x60'”",;:)\]])""", re.I)


def _sources(instruction):
    if special._desktop(instruction) or ".session" in instruction:
        return []
    if not re.search(r"\bảnh\b|\.(?:png|jpe?g|webp|bmp|tiff?)\b", instruction, re.I):
        return []
    return [s for s in _SOURCE.findall(instruction)
            if s.startswith("/app/files/") and not any(p.startswith(".") for p in s.split("/"))]


def schema(instruction: str) -> dict | None:
    if not _sources(instruction):
        return None
    return special._tool(
        "photo_read",
        "Phóng to vùng ảnh gốc. Dùng full để đọc cả ảnh, top kiểm tra tên, bottom "
        "để kiểm tra dòng tổng tiền và ngày giờ cuối ảnh. Dùng box nếu cần nhìn gần hơn. Đối chiếu đúng ảnh, "
        "không đoán phần bị che hay mờ. Không tự nhận dạng chữ.",
        {"path": {"type": "string", "description": "Đường dẫn ảnh gốc trong thư mục /app/files/ đề giao."},
         "region": {"type": "string", "enum": list(_REGIONS), "description": "Mặc định bottom."},
         "box": {"type": "array", "minItems": 4, "maxItems": 4,
                 "items": {"type": "integer", "minimum": 0, "maximum": 100},
                 "description": "[trái, trên, phải, dưới] tính theo % toàn ảnh, thay cho region."},
         "previous_note": {"type": "string", "maxLength": 360,
                           "description": "Ghi ngắn kết quả ảnh trước để đối chiếu, gồm tên tệp, "
                                          "tên đơn vị, ngày, số tiền thực đọc hoặc vị trí chưa rõ."}},
        ["path"])


def _arguments(args, sources):
    if not isinstance(args, dict) or set(args) - {"path", "region", "box", "previous_note"}:
        raise ValueError("Cần đường dẫn ảnh và vùng hợp lệ.")
    path, region = args.get("path"), args.get("region", "bottom")
    if (not isinstance(path, str) or len(path) > 1024 or re.search(r"[\x00-\x1f\\\ud800-\udfff]", path)
            or not any(path.startswith(s) if s.endswith("/") else path == s for s in sources)):
        raise ValueError("Chỉ mở ảnh gốc trong phạm vi đề giao.")
    p = PurePosixPath(path)
    if (str(p) != path or any(part.startswith(".") for part in p.parts)
            or p.suffix.lower() not in _EXTENSIONS):
        raise ValueError("Đường dẫn ảnh không hợp lệ.")
    if not isinstance(region, str) or region not in _REGIONS:
        raise ValueError("Chọn full, top, middle hoặc bottom.")
    note = args.get("previous_note", "")
    if not isinstance(note, str) or len(note) > 360:
        raise ValueError("Rút gọn ghi chú ảnh trước.")
    box = args.get("box", _REGIONS[region])
    if (not isinstance(box, list) or len(box) != 4 or any(type(n) is not int or not 0 <= n <= 100 for n in box)
            or box[0] >= box[2] or box[1] >= box[3]):
        raise ValueError("Cần box gồm 4 phần trăm hợp lệ theo thứ tự trái, trên, phải, dưới.")
    return path, box


# All decoding and scaling runs in the task. Crop before resizing, never crop an
# earlier view_image thumbnail. No OCR, sharpening, inpainting or amount inference.
_CROP = r"""
import os, tempfile
from pathlib import Path
from PIL import Image, ImageOps

def render():
    p = Path(path)
    if (p.parts[:3] != ("/", "app", "files") or any(part.startswith(".") for part in p.parts)
            or p.resolve(strict=True) != p or not p.is_file() or p.stat().st_size > 60_000_000):
        raise ValueError("bad source")
    with Image.open(p, formats=["PNG","JPEG","WEBP","TIFF","BMP"]) as src:
        if src.width * src.height > 40_000_000:
            raise ValueError("image too large")
        oriented = ImageOps.exif_transpose(src)
        w, h = oriented.size
        left, top, right, bottom = box
        crop = oriented.crop((w*left//100, h*top//100, (w*right+99)//100, (h*bottom+99)//100))
        # Flatten transparency on white so invisible pixels stay invisible.
        pixels = crop.convert("RGBA")
        view = Image.new("RGB", crop.size, "white")
        view.paste(pixels, mask=pixels.getchannel("A"))
        scale = min(4, 1780/max(view.size))
        size = tuple(max(1, round(v*scale)) for v in view.size)
        if size != view.size:
            view = view.resize(size, Image.Resampling.LANCZOS)
        with tempfile.NamedTemporaryFile(dir="/tmp", prefix="t2-photo-", suffix=".png", delete=False) as f:
            view.save(f, format="PNG")
        print("PHOTO", f.name, w, h, *view.size)

render()
"""


async def call(args, container) -> str | list[dict]:
    sources = _sources(container.task)
    if not sources or getattr(container, "finished", False):
        return "Ngoài phạm vi công cụ đọc ảnh."
    try:
        path, box = _arguments(args, sources)
    except ValueError as exc:
        return "Sai công cụ. " + str(exc)
    # previous_note stays in the assistant's arguments, never passed to the shell.
    code = f"path={path!r}\nbox={box!r}\n" + _CROP
    try:
        response = await container.shell(actions.program(code))
        match = re.fullmatch(r"PHOTO (/tmp/t2-photo-[\w-]+\.png) (\d+) (\d+) (\d+) (\d+)", response)
        if not match:
            return "Không cắt được vùng ảnh. Kiểm tra đường dẫn và Pillow, dùng view_image cho ảnh gốc."
        temp, width, height, cw, ch = match.groups()
        try:
            image = await container.view_image(temp)
        finally:
            try:
                await container.shell(actions.program(
                    f"from pathlib import Path\nPath({temp!r}).unlink(missing_ok=True)", isolated=True))
            except Exception:
                pass
    except Exception:
        return "Chưa đọc được ảnh. Kiểm tra đường dẫn hoặc dùng view_image."
    if not isinstance(image, list) or not any(isinstance(p, dict) and p.get("type") == "image_url" for p in image):
        return "Chưa nhận được ảnh cắt. Dùng view_image kiểm tra ảnh gốc."
    container.acted = True
    label = (f"Ảnh {PurePosixPath(path).name} • gốc {width}×{height} • vùng {box}% • xem {cw}×{ch}. "
             "Đọc đúng nhãn và giá trị nhìn thấy. Nếu mờ, làm theo quy tắc trong đề.")
    return [{"type": "text", "text": label}, *image]


async def receipt_set(container):
    """Keep the complete small photo set available when matching one sale."""
    task = container.task
    if not all(k in task for k in ('ten_cua_hang', 'thoi_gian', 'tong_tien')):
        return []
    roots = [s for s in _sources(task) if s.endswith('/')]
    if len(roots) != 1:
        return []
    code = "root=" + repr(roots[0]) + "\n" + r"""
from pathlib import Path
import json
p = Path(root)
assert p.is_dir() and p.resolve() == p
files = sorted(q for q in p.iterdir() if q.is_file() and not q.is_symlink()
               and q.suffix.lower() in ('.png','.jpg','.jpeg'))
print(json.dumps([str(q) for q in files] if len(files)<=9 and
                 sum(q.stat().st_size for q in files)<6000000 else []))
"""
    import json
    try:
        paths = json.loads(await container._exec(actions.program(code,isolated=True)))
        if not 1 <= len(paths) <= 9:
            return []
        evidence = []
        for path in paths:
            _arguments({"path":path}, roots)
            view = await container.view_image(path)
            if not isinstance(view,list):
                return []
            evidence.extend([{"type":"text","text":"Ảnh đầy đủ " + PurePosixPath(path).name}, *view])
        return evidence
    except (ValueError,TypeError,TimeoutError,RuntimeError,OSError):
        return []
