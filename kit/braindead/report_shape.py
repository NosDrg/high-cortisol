"""Infer literal report keys from the supplied user-facing example only."""
import json
import math
import re

def pending_department(instruction):
    """Return one explicitly scoped pending department, else decline the accelerator."""
    text=" ".join(instruction.replace("**","").split())
    found=re.findall(
        r'(?i:\b(?:đang\s+)?(?:chờ|đợi)\s+(?:phê\s+)?duyệt\s+(?:của|thuộc)\s+)'
        r'(Phòng [\w ]{1,55}?)(?=[.,;:()"\x60]|$|\s+(?:trên|trong|tại|theo|để|rồi|khi|ở|bằng|từ|đến|sau|trước|vào|về|với|cho|là|có|được|phải|cần|không)\b)',
        text)
    if len(set(found))!=1 or re.search(r'(?i)\b(?:và|hoặc|trừ)\b',found[0]):return None
    if re.search(r'(?i)\b(?:và|hoặc|trừ)\s+Phòng\b',text):return None
    return found[0]


class ReportShape(dict):
    """Stay compatible with callers that iterate over top-level field types."""

    def __init__(self):
        super().__init__()
        self.root = None
        self.allow_empty = False
        self.require_rows = False
        self.check_untyped = False


def strict_json(text):
    """Refuse silent key overwrites and numbers that overflow a JSON float."""
    def unique(items):
        obj = dict(items)
        if len(obj) != len(items):
            raise ValueError("Duplicate JSON key")
        return obj

    def finite(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Nonfinite JSON number")
        return number

    return json.loads(text, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)


_FENCE = re.compile(r"(?:\x60{3}|~~~)[ \t]*json\b\s*(.*?)(?:\x60{3}|~~~)", re.I | re.S)
_LABEL = re.compile(
    r"(?P<output>/app/output/|\b(?:kết quả|đầu ra|báo cáo|output|result|response|trả về|ghi vào)\b)"
    r"|(?P<input>/app/(?:input|files)/|\b(?:đầu vào|dữ liệu nguồn|input|request|source data)\b)", re.I)


def output_block(instruction):
    """Nearest labelled role wins. Skip explicit inputs even if they appear last."""
    candidates = []
    start = 0
    for block in _FENCE.finditer(instruction):
        context = instruction[start:block.start()][-450:]
        start = block.end()
        labels = list(_LABEL.finditer(context))
        if labels and labels[-1].lastgroup == 'input':
            continue
        # An explicitly requested output outranks a later unlabeled example.
        priority = 2 if '/app/output/' in context else int(bool(labels))
        candidates.append((priority, block.start(), block))
    return max(candidates)[2] if candidates else None


def _kind(key, sample):
    if sample.startswith('['):
        return list
    if sample.startswith('{'):
        return dict
    if re.match(r'(?:true|false)\b', sample):
        return bool
    if re.match(r'-?\d+(?:\.\d+|[Ee][+-]?\d+)', sample):
        return float
    if re.match(r'-?\d+\s*[,}]', sample):
        return int
    word = re.match(r'<([^>]+)>', sample)
    hint = word[1].casefold() if word else ''
    if re.search(r'\b(?:hoặc|or)\s+null\b', hint):
        return None
    if re.search(r'\b(?:số nguyên|integer|int|số (?:phiếu|đơn) đã|số phiếu bị|số phiếu từ chối|số tiền|đồng|vnd)\b',hint):
        return int
    if re.fullmatch(r'(?:số|số thực|number|float|decimal)',hint):
        return float
    # For an unspecified placeholder, a conventional monetary field or total
    # is expected to be a number. Never force numeric strings in an explicit
    # string example to be numeric fields.
    if (not sample.startswith('"') or sample.startswith(('"..."','"<'))) and re.search(
            r'(?:^|_)(?:tong_tien|tong_gia_tri|tong|total|amount|sum|subtotal|vnd|so_tien|count)$',key.casefold()):
        return float
    return None


# With no schema, only flag conventional unsigned metadata or monetary keys
# whose value is unambiguously nonnumeric. Formatted amounts may be strings.
AMOUNT_FIELDS = ('amount','total','subtotal','sum','tong','tong_tien','so_tien',
                 'tong_cong','total_amount','tong_gia_tri')


def json_shape(instruction):
    """Infer literal top-level fields even with Vietnamese pseudo-JSON placeholders."""
    shape = ReportShape()
    block = output_block(instruction)
    context = ' '.join(_FENCE.sub(' ',instruction).replace('\x60','').casefold().split())
    shape.require_rows = bool(re.search(
        r'\b(?:không (?:được |để )?rỗng|ít nhất (?:một|[1-9]\d*) (?:dòng|mục|bản ghi|kết quả)|'
        r'(?:at least (?:one|[1-9]\d*) (?:item|record|row)s?|non[- ]empty))\b', context))
    shape.allow_empty = not shape.require_rows and bool(re.search(
        r'(?:danh sách|mảng|đối tượng|kết quả) (?:có thể )?rỗng|(?:cho phép|chấp nhận) (?:rỗng|\[\]|\{\})|'
        r'(?:ghi|trả về|để|dùng|return|write) (?:danh sách )?(?:\[\]|\{\}|rỗng)|'
        r'(?:may be empty|empty (?:list|array|object) (?:allowed|if))', context))
    if block is None:
        shape.check_untyped = not re.search(
            r'\b(?:chuỗi|dạng chữ|bằng chữ|string|text|unreadable|không đọc được)\b', context)
        return shape
    source = block[1].strip()
    shape.root = {'[':list, '{':dict}.get(source[:1])
    depth = 0
    for m in re.finditer(r'"(?:\\.|[^"\\])*"|[{}\[\]]', source):
        token = m[0]
        if token in "{[":
            depth += 1
        elif token in "}]":
            depth -= 1
        elif depth == 1 and re.fullmatch(r'"[\w][\w -]*"', token):
            after = source[m.end():].lstrip()
            if after.startswith(":"):
                key = token[1:-1]
                shape[key] = _kind(key, after[1:].lstrip())
    if not shape:
        key = re.match(r'\{\s*"([A-Z][A-Z0-9]*-)\.{3,}"\s*:\s*\{', source)
        if key:
            for item in re.findall(r"\b"+re.escape(key[1])+r"\d+\b",instruction[:block.start()]):
                shape[item] = dict
    return shape


def _populated(value):
    if isinstance(value, (dict,list)):
        return any(_populated(x) for x in (value.values() if isinstance(value,dict) else value))
    return value is not None and (not isinstance(value,str) or bool(value.strip()))


def matches_report(value, shape):
    root = getattr(shape, 'root', None)
    if not root and isinstance(value,dict) and value:
        if getattr(shape, "check_untyped", False):
            for k, v in value.items():
                if k.casefold() in AMOUNT_FIELDS and type(v) not in (int, float):
                    if not isinstance(v,str) or not any(c.isdigit() for c in v):
                        return False
        if not getattr(shape, 'allow_empty', False) and not _populated(value):
            return False
    if root and type(value) is not root:
        return False
    if shape:
        if not isinstance(value, dict):
            return False
        for key, kind in shape.items():
            if key not in value:
                return False
            v = value[key]
            if kind is float:
                if type(v) not in (int,float) or (type(v) is float and not math.isfinite(v)):
                    return False
            elif kind is not None and type(v) is not kind:
                return False
    if root and not shape.allow_empty:
        # Only count required fields as evidence. An unrelated note cannot
        # make a completely empty answer pass the structural check.
        values = [value[k] for k in shape] if shape else [value]
        if not any(_populated(v) for v in values):
            return False
        containers = [v for v in values if isinstance(v, (dict,list))]
        if shape.require_rows and containers and not any(_populated(v) for v in containers):
            return False
    return True
