"""Local configuration tool. Never pass credentials on a command line."""
import argparse
import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://api.genai.vnpt.vn/llm/v1"
MODELS = ["vnptai-hackathon-2026/v-" + name for name in ("swift", "flash", "pro")]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get_key(source):
    try:
        value = json.loads(Path(source).read_text(encoding="utf-8-sig"))["llmVirtualKey"]
        if not isinstance(value, str) or not re.fullmatch(r"[-a-zA-Z0-9_./+=]{10,500}", value):
            raise ValueError()
        return value
    except (OSError, KeyError, TypeError, ValueError):
        raise SystemExit("Không đọc được llmVirtualKey hợp lệ trong tệp khóa.")


def write_config(key, path):
    path = Path(path)
    buf = f"VNPTAI_API_KEY={key}\nVNPTAI_BASE_URL={URL}\nVNPTAI_MODELS={','.join(MODELS)}\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != buf:
            raise SystemExit("Cấu hình đã có khác tệp khóa. Để nguyên cấu hình.")
        return
    with open(path, mode="x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)) as out:
        out.write(buf)


def check(key, sample=False):
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    if sample:
        payload = json.dumps({"model": MODELS[0], "max_tokens": 16, "stream": False,
                              "messages":[{"role":"system","content":"Trả lời ngắn gọn."},
                                          {"role":"user","content":"Trả lời OK"}]}).encode()
        req = urllib.request.Request(URL+"/chat/completions", payload, headers)
    else:
        req = urllib.request.Request(URL+"/models", headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=25) as response:
            result = json.loads(response.read(10**6))
        if not sample:
            listing = {m.get("id") for m in result.get("data", [])}
            print("Gateway HTTP 200. Models:", [m for m in MODELS if m in listing])
            return all(m in listing for m in MODELS)
        print("Completion HTTP 200. Tokens:", result.get("usage",{}).get("total_tokens"))
        return bool(result.get("choices"))
    except urllib.error.HTTPError as exc:
        print("Gateway HTTP",exc.code)
    except Exception as exc:
        print("Gateway:",type(exc).__name__, type(getattr(exc,"reason",None)).__name__)
    return False


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("--configure",action="store_true")
    p.add_argument("--sample",action="store_true")
    args = p.parse_args()
    key = get_key(args.source)
    if args.configure:
        write_config(key,Path(__file__).resolve().parents[1]/"kit"/".env.team")
    if not check(key) or (args.sample and not check(key, True)):
        raise SystemExit(1)
