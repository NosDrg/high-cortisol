"""Restore just the organizer's public-100 kit from the team's original ZIP.

No networking, credentials, model calls or Docker. Existing local changes are
never replaced. Keep this tool outside kit/braindead (the runtime agent).
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import os
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "vnptai-track2-kit-public-100.zip"
# Fingerprint of the team's downloaded copy, not a published organizer hash.
DIGEST = "325980dc8ddaaf4cbecec05763d5c6d982659174d1bac2d5c204ed1e8bf34b9a"


def restore(source: Path, root: Path, check: bool = False) -> tuple[int, int]:
    raw = source.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("ZIP khác bản public-100 đã đối chiếu. Chưa ghi tệp nào.")
    todo = []
    total = 0
    with ZipFile(io.BytesIO(raw)) as archive:
        # The pinned ZIP has no credentials, runtime files or jobs. Check all
        # destinations before writing so a conflict cannot cause a partial merge.
        for member in archive.infolist():
            if member.is_dir():
                continue
            path = PurePosixPath(member.filename)
            if (len(path.parts) < 2 or path.parts[0] != "kit" or ".." in path.parts
                    or path.parts[1] in {"braindead", "jobs", ".env.team"}):
                raise ValueError("Cấu trúc bộ kit không phù hợp.")
            target = root.joinpath(*path.parts)
            part = root
            for index, name in enumerate(path.parts):
                part = part / name
                if part.is_symlink() or part.is_junction():
                    raise ValueError(f"Có liên kết tại {part}.")
                if index < len(path.parts) - 1 and part.exists() and not part.is_dir():
                    raise ValueError(f"Đường dẫn đã có tệp {part}.")
            total += 1
            if target.exists():
                if not target.is_file() or target.read_bytes() != archive.read(member):
                    raise ValueError(f"Giữ nguyên tệp có nội dung khác {path}. Hãy dùng bản clone sạch.")
            else:
                todo.append((target, member))
        if check and todo:
            raise ValueError(f"Còn thiếu {len(todo)}/{total} tệp. Chạy lại không kèm --check để bổ sung.")
        for target, member in todo:
            target.parent.mkdir(parents=True, exist_ok=True)
            data = archive.read(member)
            with target.open("xb") as stream:
                stream.write(data)
            if os.name != "nt" and member.external_attr >> 16 & 0o111:
                target.chmod(0o755)
    return total, len(todo)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, nargs="?", default=Path.home() / "Downloads" / ARCHIVE)
    parser.add_argument("--check", action="store_true", help="Chỉ kiểm tra, không ghi tệp.")
    args = parser.parse_args()
    try:
        total, added = restore(args.zip, ROOT, args.check)
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    print(f"public-100 | {total} tệp | bổ sung {added} | giữ nguyên agent và cấu hình.")


if __name__ == "__main__":
    main()
