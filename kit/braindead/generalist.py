"""Task-local planning, grounded arithmetic and independent output readback."""
from __future__ import annotations
import json, re
from decimal import DecimalException
from . import actions, rules, special

PLAN=special._tool("work_plan",
    "Lập hoặc sửa kế hoạch theo đề và bằng chứng. Chọn general nếu khác nghiệp vụ, chính sách, mẫu báo cáo hoặc bố cục. "
    "Chọn assisted khi đã kiểm tra công cụ chuyên biệt phù hợp. Chỉ lưu ghi chú, chưa thực hiện nghiệp vụ.",
    {"mode":{"type":"string","enum":["general","assisted"]},
     "steps":{"type":"array","items":{"type":"string"},"minItems":1,"maxItems":8},
     "facts":{"type":"string","description":"Căn cứ, đối tượng, giới hạn và đầu ra cần kiểm tra. Không ghi thông tin xác thực."}},
    ["mode","steps","facts"])
APPLY=special._tool("apply_rules",
    'Tính thử quy tắc trên dữ liệu đã đọc, không thay đổi ứng dụng. spec_json là JSON chứa quote trích nguyên câu từ đề, PDF chữ hoặc chính sách đã đọc, '
    'rows là các object có id chuỗi duy nhất, conditions là danh sách [tên cột, phép so sánh == != < <= > >=, giá trị] cùng phải đúng. '
    'Tùy chọn join là bảng cùng id, base là tên cột tiền, percent là số % của khoản được hưởng theo quote, rank là tên cột xếp giảm dần (tăng dần nếu nguồn yêu cầu giá thấp nhất), limit là số dòng lấy. '
    'Tự xét phủ định, ngoại lệ và ưu tiên trước. Tỷ lệ và ngưỡng phải thấy trong câu trích.',
    {"spec_json":{"type":"string"}},["spec_json"])
VERIFY=special._tool("verify_work",
    'Đọc lại đầu ra trên đĩa, kiểm tra cấu trúc và so giá trị các trường với phép tính độc lập gần nhất nếu có. '
    'checks_json là chuỗi JSON dạng [[["khoá trên","khoá con"],["rows","mã","amount"]],[["tổng"],["total"]]]. '
    'Dùng [] khi chỉ kiểm tra cấu trúc. Phải kiểm tra ứng dụng riêng qua giao diện.',
    {"checks_json":{"type":"string"}},["checks_json"])

def name(tool):
    return tool["function"]["name"]

def next_group(submitted,current,accepted):
    """Allow cumulative batches, but never revise a previous item silently."""
    rules.need(isinstance(submitted,dict) and set(current)<=set(submitted),"Thiếu mã thuộc nhóm hiện tại")
    for key in submitted.keys()-set(current):
        rules.need(key in accepted and type(submitted[key])==type(accepted[key]) and submitted[key]==accepted[key],
                   "Có mã ngoài nhóm hoặc xung đột dữ kiện cũ. Chỉ gửi mã hiện tại.")
    return {key:submitted[key] for key in current}


def resolve(obj,path):
    rules.need(isinstance(path,list) and 1<=len(path)<=10,"Cần đường dẫn trường")
    for key in path:
        rules.need((isinstance(obj,dict) and isinstance(key,str)) or
                   (isinstance(obj,list) and type(key)==int and key>=0),"Sai khóa hoặc chỉ số")
        obj=obj[key]
    return obj

def expected(checks,calculation):
    rules.need(isinstance(checks,list) and len(checks)<=200,"Cần danh sách đối chiếu")
    output=[]
    for target,origin in checks:
        value=resolve(calculation,origin)
        rules.need(isinstance(target,list) and 1<=len(target)<=10 and all(
            type(k)==str or type(k)==int and k>=0 for k in target),"Sai đường dẫn đầu ra")
        output.append([target,value])
    return output

_COMPARE=r"""
from pathlib import Path
import json
p=Path(path)
assert p.resolve()==p and p.is_file() and p.stat().st_size<=4000000
report=json.loads(p.read_text('utf-8-sig'))
wrong=[]
for i,(keys,wanted) in enumerate(checks):
    v=report
    try:
        for k in keys:v=v[k]
        if json.dumps(v,sort_keys=True)!=json.dumps(wanted,sort_keys=True):wrong.append(i)
    except (KeyError,TypeError,IndexError):wrong.append(i)
print(json.dumps(wrong))
"""

class Planner:
    def __init__(self,delivery):
        self.d=delivery
        self.env=delivery.env
        self.env.tools.extend([PLAN,APPLY,VERIFY])
        self.plan={}
        self.sources=[rules.normalize(self.env.task)]
        self.calculation={}
        self.audit={"plans":0,"calculations":0,"checked_fields":0,"failed_checks":0}
        self.failures=0
        self.route=None
        self.pending=False
        self.last_error=False
        self.failed_values=set()
        self.rule_failures=0
        self.rule_uses=0
        self.suggested_sources=set()
        self.packet_offers={}
        self.offered_pages=set()
        self.need_browser=False
        self.seen_browser=False
        self.verify_error=False

    def start(self,evidence):
        d=self.d
        if d.guided:
            self.route=getattr(d.workflow,"kind",None) or "prepared"
            # The policy comes from the task reader, never from the generated plan.
            data=getattr(d.workflow,'data',None)
            if isinstance(data,dict) and isinstance(data.get('policy'),str):
                self.sources.append(rules.normalize(data['policy']))
        elif d.specialized or d.price.enabled or d.archive.active or d.receipts:
            self.route="prepared"
        self.pending=bool(self.route or (len(self.env.task)>240 and d.max_steps>=8))
        if self.route in ("refund","claims","promo") and getattr(d.workflow,"spec",None):
            facts=getattr(d.workflow,"data",{})
            if facts.get("policy") and facts.get("records") and not d.workflow.spec.get("read_only"):
                self.plan={"mode":"assisted","steps":["Đối chiếu quy định và chứng từ","Tính lại độc lập","Kiểm tra giao dịch và báo cáo"],"facts":""}
                self.audit.update(route="assisted",local_plan=True)
                self.pending=False
        if (d.guided and (getattr(d.workflow,'kind',None) in ('orders','cash','voucher','warranty','tender','match','profiles','supplier') or hasattr(d.workflow,'plan_it'))) or d.price.enabled or d.archive.active:
            self.pending=False
            self.plan={"mode":"assisted","steps":["Lập đủ danh sách từ nguồn","Xác minh từng mã trước và sau ghi"],"facts":""}
            self.audit.update(route="assisted",local_plan=True)
        if d.gui and d.ledger.scope and not d.specialized:
            self.pending=False
            self.plan={"mode":"general","steps":["Đối chiếu tất cả mã đang chờ của phòng","Chỉ lưu khi có quyết định từng phiếu"],"facts":""}
            self.audit.update(route="general",local_plan=True)
        self.audit["specialist_available"]=bool(self.route)
        self.audit['forced_general']=self.d.general_only

    def observe(self,fn,result):
        if fn=="browser_step":
            self.seen_browser=True
            self.need_browser=False
        if isinstance(result,str) and result.startswith("Phiên đã có sẵn."):
            self.need_browser=True
        if fn=="apply_rules":
            self.rule_uses+=1
            self.rule_failures=self.rule_failures+1 if isinstance(result,str) and result.startswith("Chưa") else 0
        if fn=="document":
            text=' '.join(item.get("text","") for item in result) if isinstance(result,list) else str(result)
            if not text.startswith(("Exit ","Lỗi ","Sai công cụ")):
                self.sources.append(rules.normalize(text[:40000]))
                self.sources=self.sources[:2]+self.sources[2:][-18:]
        if fn not in ("work_plan","verify_work","apply_rules"):
            self.last_error=isinstance(result,str) and result.startswith((
                "Sai công cụ","Chưa thể","Exit ","Lỗi ","Chưa có ảnh","Cần kiểm tra lại","Sai cú pháp","Không đọc được"))
            self.failures=self.failures+1 if self.last_error else 0

    def offer(self,tools,hint,index,remaining):
        if self.d.guided and getattr(self.d.workflow,'mail_session',None):
            # Keep the actual forms and evidence available throughout the desktop task.
            return tools,hint
        if self.d.guided and getattr(self.d.workflow,'kind',None)=='voucher':return tools,hint
        left=self.d.max_steps-index
        packet=self.d.packet
        if packet and getattr(packet,'needs_repair',False) and not getattr(packet,'locked',False):
            if packet.repairs<2:
                repair=[t for t in self.env.tools if name(t)=="assemble_files"]
                if repair:return repair,"Sửa bản nháp theo lỗi đã phát hiện. Gửi lại đủ files_json và json_text đúng mốc, không gửi thư ở bước này."
            return [t for t in self.env.tools if name(t) in ("read_packet","document")],"Không gửi hồ sơ còn mâu thuẫn."
        if self.d.gui and (self.d.ledger.scope or self.d.ledger.cash) and not self.d.specialized:
            # Scope must survive general fallback and late-budget tool selection.
            allowed={'work_queue','gui','write_json','finish','record_queue','document'}
            kept=[t for t in tools if name(t) in allowed]
            if not kept:kept=[t for t in self.env.tools if name(t) in ('work_queue','write_json')]
            return kept,hint+" Chỉ ghi bằng write_json, sau khi đã lưu mọi phiếu và mở lại bảng kết quả."
        if {name(t) for t in tools}=={"record_queue"}:
            return tools,hint
        if self.audit.get("local_plan") and {name(t) for t in tools}=={"settle_requests"} and self.failures<2:
            return tools,hint+" Ghi phương án đúng chứng từ để so độc lập. Mỗi dòng trong JSON phải khớp lời giải thích. Nếu thực sự thiếu chứng từ để lập phương án, dùng plan_json là {} và chỉ rõ phần thiếu, không suy đoán."
        if self.verify_error and len(tools)>1 and any(name(t)=="verify_work" for t in tools):
            tools=[t for t in tools if name(t)!="verify_work"]
            hint+=" Lần đối chiếu vừa rồi sai tham số. Đọc lại dữ liệu và so sánh qua công cụ phù hợp, không gửi lại giao dịch."
        if self.failed_values and tools:
            allowed={"verify_work","write_json","python","apply_rules","work_plan"}
            repair=[t for t in self.env.tools if name(t) in allowed]
            return repair,"Vẫn còn trường sai. Sửa rồi so sánh lại chính các trường này với verify_work."
        if left<=3 or remaining<60 or not tools or {name(t) for t in tools}=={"finish"}:
            return tools,hint
        if self.pending and index>=2 and not (self.d.ledger.interrupted or self.d.ledger.sent or self.d.ledger.checked):
            self.d.use_general()
            self.pending=False
            self.route=None
            self.audit["route"]="general_fallback"
            tools=[t for t in self.env.tools if name(t) in set(self.env.by_name)|{"work_queue","gui_steps","read_packet","record_catalog","assemble_files","browser_step","apply_rules","write_json","verify_work","work_plan"}]
            hint="Kế hoạch chưa hợp lệ. Chỉ dùng công cụ chung để hoàn thành nhiệm vụ, xác minh trước khi ghi."
        if self.pending and index<2:
            choice=("Có công cụ hỗ trợ. Kiểm tra quy tắc, định dạng và phạm vi trước khi chọn assisted. "+hint
                    if self.route else "Chọn general. Kết hợp công cụ theo dữ liệu thực tế.")
            return [PLAN],"Lập kế hoạch ngắn bằng work_plan, không giả định đã xử lý. "+choice
        if self.d.packet and self.d.packet.catalog and not self.d.guided:
            from .packet import group_sources
            if (not self.d.packet.assembled and self.d.packet.assembly_attempts<2 and group_sources(self.d)
                    and any(name(t)=="assemble_files" for t in tools)):
                return [t for t in tools if name(t)=="assemble_files"],(
                      "Đã đọc hết ảnh. Căn cứ ghi chú, ảnh và danh mục để gọi assemble_files. "
                      "files_json chỉ gồm mã loại được nộp và số thứ tự nguồn. Đối chiếu các điều kiện, cộng ngày chính xác. "
                      "json_text phải đúng các trường đề bài. Dùng tên gốc khi báo tệp trùng. Không lấy số lưu trữ làm mã.")
            if self.d.packet.assembled and self.d.ledger.draft and self.d.packet.locked:
                return [t for t in self.env.tools if name(t) in ('browser_step','finish')],(
                    "Hồ sơ đã lập. Chỉ đọc lại thư đi và gọi finish để kiểm tra thư gốc, người nhận và xuất JSON. Không gửi lại.")
            if self.d.packet.assembled and (self.d.browser_available or self.d.static_browser) and any(name(t)=="browser_step" for t in tools):
                return [t for t in tools if name(t)=="browser_step"],(
                       "Tệp đã lưu. Hoàn thành yêu cầu trên giao diện. Nếu chưa gửi, dùng browser_step mode read mở menu hộp thư, "
                       "click mã thư gốc, click Trả lời rồi inspect cùng lượt. Xem name trường và tên nút. "
                       "Sau đó dùng mode commit lặp đúng thao tác mở, chỉ fill nội dung khi thông tin trả lời đã có sẵn. "
                       "Giữ nguyên người nhận, mã thư và tiêu đề tự động. Dùng đúng nhãn đề yêu cầu. "
                       "Nếu kiểm tra chưa chấp nhận, xem phép tính ngày trong calendar_lookup và đối chiếu nguồn trước khi sửa. "
                       "Chỉ submit một lần. Nếu đã gửi, "
                       "dùng mode read mở menu hộp thư rồi click Thư đã gửi để đối chiếu. Không lặp giao dịch.")
        if self.d.browser_available and not self.d.guided and any(name(t)=="browser_step" for t in tools):
            if self.need_browser or (not self.seen_browser and self.d.packet and self.d.packet.cache
                                    and self.d.checked=="valid_structure"):
                return [t for t in tools if name(t)=="browser_step"],(
                    "Mở biểu mẫu cần xử lý bằng browser_step mode read. Dùng nhãn chính xác, inspect xem tên trường. "
                    "Nếu đã xem mẫu, thực hiện đúng nhiệm vụ qua browser_step. Mỗi lượt bắt đầu từ trang chủ.")
            hint+=" Dùng browser_step read để xem giao diện rồi browser_step commit khi đã kiểm tra, sau cùng read để đối chiếu. Tuyệt đối không tự nạp phiên."
        if self.d.packet and not self.d.guided and any(name(t)=="read_packet" for t in tools):
            if (self.d.packet.needs_catalog and self.d.packet.catalog_attempts<2 and not self.d.packet.catalog
                    and any(not path.startswith("/") for path in self.d.packet.proof)
                    and any(name(t)=="record_catalog" for t in tools)):
                return [t for t in tools if name(t)=="record_catalog"],(
                    "Phóng đọc cột mã loại và tên tệp bắt buộc từ bảng đã thấy. Gọi record_catalog. "
                    "Chép từng từ, giữ nguyên cả dấu gạch dưới. Mã từ bảng gốc, không tự viết tắt lại. Ghi các điều kiện vào note.")
            if self.d.packet.catalog:
                hint+=" Dùng mã loại từ record_catalog. Số lưu trữ chỉ để đối chiếu bản trùng. Kiểm tệp và bản nháp trước khi gửi, đối chiếu thư đi rồi finish."
            for path,page in self.d.packet.continuations.items():
                attempt=(path,page)
                count=self.packet_offers.get(attempt,0)
                retry=(self.d.packet.needs_catalog and count<3 and
                       self.d.packet.read_failures.get(path,0)<2)
                if left>=8 and (retry or attempt not in self.offered_pages):
                    self.packet_offers[attempt]=count+1
                    self.offered_pages.add(attempt)
                    return [t for t in tools if name(t)=="read_packet"],(
                        f"Đọc tiếp ngay với source={path!r}, start={page}. Đây là số bảng ảnh. "
                        "Ghi vào note mã, giá trị và kết luận từng tệp vừa đọc, kể cả bản lặp. Không trích xuất lại PDF.")
            task=self.env.task.casefold()
            folders=set(re.findall(r"(?<![\w./])/app/[\w-]+/",self.env.task))-{"/app/output/","/app/tests/","/app/solution/","/app/verifier/","/app/logs/"}
            options=[]
            if (self.d.packet.spa and "hộp thư" in task and
                re.search(r"(?:mọi|tất cả|toàn bộ) (?:các )?tệp đính kèm",task)):
                options.append("Hộp thư")
            if len(folders)==1 and re.search(r"các tài liệu|các tệp (?:ảnh|pdf)|hồ sơ (?:scan|quét)",task):
                options.extend(folders)
            for source in options:
                key=source.rstrip("/")
                # A gateway timeout consumes a step without performing the read.
                # Only an actual observation satisfies a pending catalogue source.
                count=self.packet_offers.get((key,1),0)
                retry=(count<3 and self.d.packet.needs_catalog and left>=8 and not self.d.packet.assembled
                       and self.d.packet.read_failures.get(key,0)<2 and key not in self.d.packet.proof
                       and (not self.d.packet.catalog or key==self.d.packet.catalog_folder()))
                if retry or (index<=3 and key not in self.d.packet.cache and source not in self.suggested_sources):
                    self.packet_offers[(key,1)]=count+1
                    self.suggested_sources.add(source)
                    return [t for t in tools if name(t)=="read_packet"],(
                        f"Đọc nguồn được yêu cầu trước. Gọi read_packet với source={source!r}, start=1. "
                        "Trong note ghi các yêu cầu và mã đã đọc. Nếu không có ảnh, đổi cách đọc, không kết luận thiếu.")
            if not self.d.packet.cache:
                hint+=" Nếu cần đọc nhiều tệp hoặc tệp đính kèm, ưu tiên read_packet(source, start=1, note) cho từng nguồn. Khi cần đọc cả hộp thư JavaScript, source là tên menu, ví dụ Hộp thư. Thư mục nguồn là đường dẫn nguyên văn trong đề."
            elif self.d.packet.continuations:
                hint+=" Đọc tiếp bảng ảnh theo start còn lại, ghi số tệp và kết luận vào note. Khi đủ hãy thực hiện qua giao diện và Python, đối chiếu tệp và trạng thái."
            else:
                hint+=" Đã xem hết bảng ảnh các nguồn đã gọi. Tổng hợp ghi chú và các trang cuối, đối chiếu mã trùng theo manifest. Ưu tiên tạo tệp và thư mục kết quả ngay bằng Python. Không chạy lại pdftotext hay tách ảnh đã đọc. Sau đó hoàn tất thao tác trên ứng dụng và xác minh."
        if self.d.gui and not self.d.guided:
            hint+=" Có thể dùng work_queue để gộp bấm, nhập và chụp qua giao diện. Dựa trên vị trí đang thấy, kiểm tra lại sau lưu."
        if self.d.guided and getattr(self.d.workflow,'kind',None)=='orders' and {name(t) for t in tools}=={'review_mail'}:
            return tools,hint+" Không gửi {}. Đơn trong thân thư dùng tên và ĐVT để tra mã SKU. Dùng nhóm trong bảng khi không có thông báo đổi nhóm."
        if (self.d.price.enabled and getattr(self.d.price,'approved_table',None)
                and self.failures<2 and {name(t) for t in tools}=={'apply_notice'}):
            return tools,hint
        if self.d.guided and getattr(self.d.workflow,'kind',None)=='payments' and self.failures<2:
            return tools,hint
        if self.d.guided and self.d.ledger.cash and self.failures<2:
            return tools,hint+" Phạm vi đã ghi, không đổi công cụ khi chưa gặp lỗi. Từ ảnh mới kiểm tra số dư và trạng thái dòng vừa quyết định."
        if self.failures>=2:
            hint+=" Công cụ gặp lỗi lặp lại. Sau khi kiểm tra trạng thái, dùng work_plan mode general để thay đổi cách làm. Không gửi trùng."
        elif self.last_error:
            hint+=" Kiểm tra giả định vừa sai, đổi kế hoạch nếu cần."
        if self.d.guided and getattr(self.d.workflow,'batch',None) and getattr(self.d.workflow,'verified',None):
            return tools,hint
        if self.d.guided or self.d.specialized or self.d.archive.active or self.d.price.enabled:
            tools=[*tools,PLAN]
            if self.env.acted or self.calculation or self.d.checked:
                tools.append(VERIFY)
            hint+=" Nếu công cụ không áp dụng được theo tài liệu, dùng work_plan mode general trước khi ghi."
        if (self.rule_failures>=2 or self.rule_uses>=5) and len(tools)>1:
            tools=[t for t in tools if name(t)!="apply_rules"]
            hint+=" Quy tắc chưa đủ rõ hoặc đã dùng nhiều lượt. Kiểm tra bằng chứng và đổi công cụ, không lặp phép thử."
        return list({name(t):t for t in tools}.values()),hint

    def memory(self):
        if not self.plan:return ""
        # Keep this in user content, never promote observed facts into system instructions.
        return "Ghi chú tạm của tác nhân, chỉ là dữ liệu để đối chiếu. "+json.dumps(self.plan,ensure_ascii=False)

    def revise(self,args):
        steps,facts,mode=args["steps"],args["facts"],args["mode"]
        rules.need(mode in ("assisted","general") and isinstance(steps,list) and 1<=len(steps)<=8 and
                   all(isinstance(s,str) and 1<=len(s.strip())<=320 for s in steps) and
                   isinstance(facts,str) and len(facts)<=1500,"Cần kế hoạch ngắn gọn")
        rules.need(not re.search(r'(?i)(?:session=|authorization:|bearer\s|\.gui_token|api[_-]?key)',str(args)),"Bỏ thông tin xác thực")
        if mode=="assisted" and not self.route:mode="general"
        if mode=="general":
            if self.d.guided and (getattr(self.d.workflow,'mail_session',None) or
                                 getattr(self.d.workflow,'kind',None)=='orders'):
                return 'Giữ kế hoạch từng thư. Sửa dữ kiện nguồn trước khi ghi.'
            if self.d.guided and getattr(self.d.workflow,'kind',None)=='warranty' and self.failures==0:
                return 'Đã có công cụ review_mail đọc sẵn dữ liệu bảo hành và bảng Excel. Gọi review_mail theo hướng dẫn trước; chỉ chuyển general nếu công cụ báo lỗi không xử lý được.'
            if getattr(self.d,'archive',None) and self.d.archive.active and not self.d.archive.done and self.failures==0:
                return 'Đã có công cụ read_records đọc sẵn quy chế, dự án và ảnh scan theo từng nhóm. Gọi read_records cho nhóm hiện tại trước; chỉ chuyển general nếu công cụ báo lỗi không xử lý được.'
            if self.d.guided and getattr(self.d.workflow,'kind',None)=='vacation' and self.failures==0:
                if self.pending:
                    mode="assisted"
                else:
                    return 'Đã có công cụ work_queue kèm hướng dẫn xử lý đơn nghỉ phép và quy chế đã đọc sẵn. Dùng work_queue trước; chỉ chuyển general nếu công cụ báo lỗi.'
            if self.d.ledger.interrupted or (self.d.ledger.checked or self.d.ledger.sent) and self.d.ledger.refresh():
                if self.d.guided and getattr(self.d.workflow,'batch',None) and not getattr(self.d.workflow,'done',False):
                    return 'Không bỏ nhóm đang ghi dở. Gọi ngay review_mail với data là {"confirm":true} để xử lý lô kế tiếp.'
                return "Không bỏ nhóm đang ghi dở. Đọc lại từng mã trước."
            if mode=="general":
                self.d.use_general()
                self.route=None
        self.plan={"mode":mode,"steps":steps,"facts":facts}
        self.audit["plans"]+=1
        self.audit["route"]=mode
        self.pending=False
        self.failures=0
        return "Đã lưu kế hoạch "+mode+". Dùng ngay công cụ phù hợp. Kiểm tra các thay đổi có thể đã được lưu trước đó, không gửi trùng."

    async def call(self,fn,args):
        try:
            self.verify_error=False
            if fn=="finish" and self.failed_values:
                return "Chưa thể kết thúc. Còn sai lệch giá trị, hãy sửa và đối chiếu bằng verify_work với các trường đã tính."
            if fn=="work_plan":return self.revise(args)
            if fn=="apply_rules":
                self.calculation={}
                spec=json.loads(args["spec_json"])
                self.calculation=rules.apply(spec,self.sources)
                self.audit["calculations"]+=1
                return actions.clip(json.dumps(self.calculation,ensure_ascii=False))
            if fn=="verify_work":
                if not self.env.artifacts:return "Không có tệp cần kiểm tra. Xem lại trạng thái đã lưu qua giao diện."
                raw_checks=json.loads(args["checks_json"])
                if raw_checks and not self.calculation:
                    self.verify_error=True
                    return "Chưa có phép tính từ apply_rules để so trường. Đừng dùng tệp làm chuẩn cho chính nó. Đọc lại ứng dụng rồi đối chiếu bằng Python. Chỉ kiểm tra cấu trúc thì truyền checks_json là []."
                checks=expected(raw_checks,self.calculation)
                if await self.d.probe()!="valid_structure":
                    self.audit["failed_checks"]+=1
                    return "Chưa xác nhận được tệp. Kiểm tra lại đường dẫn và cấu trúc."
                if not checks:
                    if self.d.ledger.expected is not None and self.d.json_path:
                        expected_obj=json.loads(self.d.ledger.expected)
                        checks=[([k],v) for k,v in expected_obj.items()] if isinstance(expected_obj,dict) else []
                    if not checks:return "Đã đọc lại cấu trúc. Chưa đối chiếu giá trị hoặc trạng thái ứng dụng."
                rules.need(self.d.json_path and len([p for p in self.d.files if p.endswith('.json')])==1,"Cần đúng một tệp JSON")
                src=f"path={self.d.json_path!r}\nchecks={checks!r}\n"+_COMPARE
                raw=await self.env._exec(actions.program(src,isolated=True),seconds=9)
                wrong=json.loads(raw)
                rules.need(isinstance(wrong,list) and all(type(i)==int and 0<=i<len(checks) for i in wrong),"Không xác minh được dữ liệu")
                self.audit["checked_fields"]+=len(checks)
                self.audit["failed_checks"]+=len(wrong)
                for i,(keys,_) in enumerate(checks):
                    if i in wrong:self.failed_values.add(tuple(keys))
                    else:self.failed_values.discard(tuple(keys))
                if wrong:
                    self.d.checked="missing_or_invalid"
                    return "Giá trị khác phép tính tại chỉ số đối chiếu "+str(wrong)+". Xác minh lại trước khi sửa."
                return "Đã đọc lại, khớp "+str(len(checks))+" giá trị với phép tính. Cần kiểm tra riêng trạng thái ứng dụng."
        except (IndexError,KeyError,ValueError,TypeError,AttributeError,DecimalException,RecursionError,RuntimeError,TimeoutError,OSError) as exc:
            if fn=='verify_work':self.verify_error=True
            return "Chưa thực hiện. "+(str(exc)[:135] if type(exc)==ValueError else "Kiểm tra lại tham số, nguồn và kiểu dữ liệu.")
        return await self.d.call(fn,args)
