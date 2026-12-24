"""Non-executing evaluation of model-extracted rules over keyed rows.

Validate literal excerpts, supported Vietnamese numeric comparisons and rates.
Field mapping, non-numeric facts and business context still need review.
"""
from __future__ import annotations
import operator, re
from decimal import Decimal, localcontext

OPS={"==":operator.eq,"!=":operator.ne,"<":operator.lt,"<=":operator.le,">":operator.gt,">=":operator.ge}

def need(condition, message):
    if not condition:raise ValueError(message)

def normalize(text):
    need(isinstance(text,str),"Trích dẫn phải là văn bản")
    return ' '.join(text.split()).casefold()

def number(value):
    need(type(value) in (int,float,Decimal) and len(str(value))<=40,"Cần số hữu hạn")
    n=Decimal(str(value))
    need(n.is_finite() and n.copy_abs()<=10**18 and -8<=n.as_tuple().exponent<=18,"Sai miền số")
    return n

def excerpt(text,sources):
    q=normalize(text)
    need(8<=len(q)<=900 and isinstance(sources,(list,tuple,set)) and all(isinstance(s,str) for s in sources),
         "Cần câu trích và nguồn văn bản")
    # A substring starting inside '17' or ending in the middle of '7.5' cannot prove 7.
    left=r"(?<![\w.,/+−–-])" if q[0].isdigit() else (r"(?<!\w)" if q[0].isalnum() else "")
    right=r"(?!\w|[.,]\d|\s*%)" if q[-1].isdigit() else (r"(?!\w)" if q[-1].isalnum() else "")
    if q[-1] in ".," and q[-2].isdigit():right=r"(?!\d)"
    pattern=re.compile(left+re.escape(q)+right)
    # Do not silently strip a negation before the excerpt or a condition after it.
    found=False
    for source in sources:
        for m in pattern.finditer(normalize(source)):
            found=True
            left=m.string[max(0,m.start()-110):m.start()].rstrip()
            right=m.string[m.end():m.end()+110].lstrip(" ,;:.")
            need(not re.search(r"\b(?:không|không được|ngoại trừ|trừ khi|trừ trường hợp|tối đa|ít nhất|không quá)\s*$",left)
                 and not _UNSUPPORTED.match(right)
                 and not re.match(r"(?:nếu|chỉ khi|miễn là|nhưng|với điều kiện|trong vòng|trở lên|trở xuống)\b",right),
                 "Câu trích bỏ mất điều kiện, phủ định hoặc ngoại lệ")
    need(found,"Cần trích đúng câu đã đọc từ đề hoặc tài liệu")
    return q

# Read whole numeric tokens. Vietnamese document notation uses dot groups of
# three for thousands and comma for decimals. Decimal dots (7.5) also occur.
_NUM=re.compile(r"(?<![\w.,/+−–-])(-?[0-9]+(?:[.,][0-9]+)*)(?![.,/−–-]\d)(?=$|[^\w]|(?:đ|đồng|vnd)\b)(\s*%(?![\w%]))?")

def document_number(token):
    if re.fullmatch(r"-?[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?",token):
        token=token.replace(".","")
    need(re.fullmatch(r"-?\d+(?:[.,]\d+)?",token),"Cách viết số chưa rõ")
    return number(Decimal(token.replace(",",".")))

def literals(quote,percent=False):
    tokens=[m[1] for m in _NUM.finditer(quote) if bool(m[2])==percent]
    if percent:
        need(tokens and len(tokens)==quote.count("%") and all(not x.startswith('-') for x in tokens),
             "Cần tỷ lệ phần trăm rõ ràng trong trích dẫn")
    return {document_number(x) for x in tokens}


# Longest suffix wins so 'không muộn hơn' cannot be parsed as 'hơn'.
_PREFIX={
    "<=":("không vượt quá","không được vượt quá","không vượt","không được quá","không quá",
          "không muộn hơn","không nhiều hơn","không lớn hơn","không cao hơn","tối đa",
          "nhiều nhất","chậm nhất","trong vòng","trong thời hạn","trong","nhỏ hơn hoặc bằng"),
    ">=":("ít nhất","không ít hơn","không dưới","không thấp hơn","không nhỏ hơn",
          "tối thiểu","từ","lớn hơn hoặc bằng","cao hơn hoặc bằng"),
    ">":("trên","hơn","vượt","vượt quá","lớn hơn","cao hơn","nhiều hơn"),
    "<":("dưới","nhỏ hơn","ít hơn","thấp hơn","chưa tới","chưa đến"),
    "==":("đúng","đúng bằng","bằng","chính xác"),
    "!=":("khác","không bằng")}
_WORDS={phrase:op for op,words in _PREFIX.items() for phrase in words}
_BEFORE=re.compile(r"\b("+"|".join(sorted(_WORDS,key=len,reverse=True))+r")\s*:?\s*$")
_SIGN=re.compile(r"(<=|>=|==|!=|≤|≥|≠|=|<|>)\s*$")
_AFTER=re.compile(r"\s*(?:[\w₫]+\s+)?trở\s+(lên|xuống)\b")
_UNSUPPORTED=re.compile(r"\b(?:ngoại trừ|ngoại lệ|trừ khi|trừ trường hợp|trừ các|loại trừ|không áp dụng|"
                        r"không được hưởng|không (?:được )?(?:hoàn|duyệt|thưởng|chi trả|hỗ trợ)|"
                        r"phụ thuộc|hoặc(?! bằng)|nếu không|từ chối|ngược lại)\b")

def direction(quote,token):
    before=quote[:token.start()].rstrip()
    after=quote[token.end():]
    sign=_SIGN.search(before)
    word=_BEFORE.search(before)
    suffix=_AFTER.match(after)
    if sign:
        op={"≤":"<=","≥":">=","≠":"!=","=":"=="}.get(sign[1],sign[1])
    else:
        op=_WORDS[word[1]] if word else None
    if suffix:
        suffix_op=">=" if suffix[1]=="lên" else "<="
        need(op is None or op==suffix_op,"Ngưỡng có hai chiều so sánh")
        op=suffix_op
    boundary=(sign or word)
    prefix=before[:boundary.start()] if boundary else before
    need(not re.search(r"\b(?:không|chẳng|chưa)(?: được)?\s*$",prefix),"Phủ định chưa hỗ trợ")
    if token[2]:
        need(not op and not re.search(r"(?:\b(?:đến|còn lại|giảm đi|khoảng)|[-–−])\s*$",before),
             "Không dùng tỷ lệ giới hạn hay khoảng làm tỷ lệ cố định")
    elif op:
        need(not re.match(r"\s+\d",after),"Nhóm chữ số không rõ")
        need(not re.match(r"\s*(?:nghìn|ngàn|triệu|tỷ|tỉ|k)\b",after),"Cần đổi đơn vị trước khi tính")
    return op


def validate_comparisons(quote,conditions):
    need(not _UNSUPPORTED.search(quote),"Quy tắc có ngoại lệ hoặc phủ định chưa hỗ trợ")
    # Unknown negatives cannot be validated by looking at the number alone.
    for neg in re.finditer(r"\bkhông\b",quote):
        need(any(quote.startswith(k+" ",neg.start()) for k in _WORDS if k.startswith("không ")),
             "Không có phép so sánh phù hợp với phủ định")
    found={}
    for token in _NUM.finditer(quote):
        op=direction(quote,token)
        if op:
            value=document_number(token[1])
            need(value not in found or found[value]==op,"Nhiều điều kiện khác nhau cùng ngưỡng")
            found[value]=op
    used=set()
    for cond in conditions:
        need(isinstance(cond,list) and len(cond)==3,"Cần ba phần tử trong từng điều kiện")
        _,op,target=cond
        if type(target) in (str,bool):
            continue
        target=number(target)
        need(target in found and found[target]==op,"Ngưỡng hoặc chiều so sánh không khớp nguồn")
        used.add(target)
    need(used==set(found),"Thiếu điều kiện so sánh trong trích dẫn")
    return set(found)


def indexed(rows):
    need(isinstance(rows,list) and 1<=len(rows)<=200,"Cần 1–200 dòng")
    result={}
    for row in rows:
        need(isinstance(row,dict),"Mỗi dòng cần id")
        key=row.get("id")
        need(type(key)==str and key.strip()==key and 0<len(key)<=90 and key not in result,"id trống hoặc trùng")
        result[key]=row
    return result

def join(rows,more):
    base=indexed(rows)
    if more is None:return base
    extra=indexed(more)
    need(base.keys()==extra.keys(),"Hai bảng không khớp toàn bộ id")
    for key,row in extra.items():
        need(not any(name in base[key] and (type(base[key][name])!=type(x) or base[key][name]!=x)
                     for name,x in row.items()),"Cùng id nhưng dữ liệu mâu thuẫn")
        base[key]={**base[key],**row}
    return base

def clause(item,rule,quote,thresholds=None):
    need(isinstance(rule,list) and len(rule)==3,"Điều kiện cần [tên cột, phép so sánh, giá trị]")
    field,op,target=rule
    need(isinstance(field,str) and field.strip() and field in item and isinstance(op,str) and op in OPS,"Sai cột hoặc phép so sánh")
    value=item[field]
    if type(target) in (str,bool):
        need(op in ('==','!=') and type(target)==type(value),"Sai kiểu so sánh")
    else:
        target=number(target)
        value=number(value)
        need(target in (thresholds if thresholds is not None else literals(quote)),"Ngưỡng chưa thấy trong trích dẫn")
    return OPS[op](value,target)

def apply(spec,sources):
    """All conditions must hold. No expression evaluation or application writes."""
    need(isinstance(spec,dict) and {"quote","rows"}<=set(spec) and
         not set(spec)-{"quote","conditions","rows","join","base","percent","rank","limit"},
         "Thiếu quote hoặc rows, hoặc có tham số chưa hỗ trợ")
    quote=excerpt(spec["quote"],sources)
    conditions=spec.get("conditions",[])
    need(isinstance(conditions,list) and len(conditions)<=15,"Quá nhiều điều kiện")
    need("join" not in spec or isinstance(spec["join"],list),"Cần bảng dữ liệu ghép")
    rows=join(spec["rows"],spec.get('join'))
    thresholds=validate_comparisons(quote,conditions)
    base=spec.get('base')
    rate=spec.get('percent')
    if "base" in spec or "percent" in spec:
        need(isinstance(base,str) and base.strip() and all(base in r for r in rows.values()),"Cần cột base và percent")
        rate=number(rate)
        need(literals(quote,True)=={rate} and 0<=rate<=100,"Tỷ lệ không khớp hoặc trích dẫn có nhiều tỷ lệ")
    rank_limits={int(m[1]) for m in re.finditer(
        r"\b(?:top\s*|chọn\s+)([0-9]+)\b(?=\s*(?:người|hồ sơ|đơn|dòng|bản ghi|khách|nhà cung cấp|ứng viên|nhân viên|sản phẩm|[.,;]|$))",quote)}
    if re.search(r"\b(?:người đứng đầu|người xếp thứ nhất|người đứng nhất)\b",quote):
        rank_limits.add(1)
    if rank_limits:
        need("rank" in spec and len(rank_limits)==1 and spec.get("limit") in rank_limits,
             "Số dòng xếp hạng chưa khớp quy định")
    low_first=bool(re.search(r"\b(?:thấp nhất|thấp hơn cả|nhỏ nhất|nhỏ hơn cả|ít nhất theo|ít hơn cả|tăng dần|rẻ nhất|rẻ hơn cả)\b",quote))
    if low_first:
        need("rank" in spec and not re.search(r"\b(?:cao nhất|lớn nhất|giảm dần|đứng đầu)\b",quote),
             "Thứ tự xếp hạng chưa rõ")
    result={}
    for key,row in rows.items():
        checks=[clause(row,cond,quote,thresholds) for cond in conditions]
        result[key]={"match":all(checks)}
    output={"rows":result}
    selected={k for k,item in result.items() if item["match"]}
    if "rank" in spec:
        field=spec['rank']
        top=spec.get('limit',len(rows))
        need(type(top)==int and 0<top<=200,"Sai số dòng xếp hạng")
        need(isinstance(field,str) and field.strip() and all(field in r for r in rows.values()),"Cần cột xếp hạng")
        scores={k:number(rows[k][field]) for k,x in result.items() if x["match"]}
        ordered=sorted(scores,key=scores.get,reverse=not low_first)
        if len(ordered)>top:
            need(scores[ordered[top-1]]!=scores[ordered[top]],"Đồng hạng tại ngưỡng, tra tiêu chí phụ")
        output["ranked"]=ordered[:top]
        selected=set(output["ranked"])
    elif "limit" in spec:raise ValueError("Cần cột rank")
    if rate is not None:
        for key,row in rows.items():
            amount=number(row[base])
            need(amount>=0 and amount==int(amount),"Cần số tiền nguyên không âm")
            with localcontext() as context:
                context.prec=40
                exact=amount*rate/100 if key in selected else Decimal(0)
            need(exact==int(exact),"Cần xác định cách làm tròn theo tài liệu")
            result[key]['amount']=int(exact)
        output["total"]=sum(x['amount'] for x in result.values())
    return output
