"""Read-only output probes and a narrow, model-driven JSON writer for Track 2."""
from __future__ import annotations

import hashlib
import json
import re

from .actions import program
from . import gui_steps, table_output, folder_check, photo_read, desk, pricing, archive
from .report_shape import matches_report,strict_json
from .safety import ScreenProof


def _reject_constant(value):
    raise ValueError("Non-finite JSON constant")


class Delivery:
    def __init__(self, env, max_steps, *, general_only=False):
        self.general_only=env.general_only=general_only
        self.env = env
        from .lifecycle import Ledger
        self.ledger=Ledger(env.task)
        self.max_steps = max_steps
        self.checked = None
        self.needs_probe = False
        self.gui = "gui" in env.by_name
        self.require_proof()
        self.static_browser=False
        self.interacted = False
        self.typed = False
        self.proof=ScreenProof()
        self.env.gui_seen = False
        self.desk=desk.Desk(self)
        self.price=pricing.Pricing(self)
        self.specialized=False
        self.workflow=None
        self.archive=archive.Review(self)
        self.folder = not general_only and folder_check.applies(env.task)
        self.folder_hint = ""
        self.photo = None if general_only else photo_read.schema(env.task)
        self.photo_detail = False
        self.receipts = False
        if self.photo:
            env.tools.append(self.photo)
        self.last_screen = None
        self.same_screen = False
        self.last_click = None
        self.blocked_click = False
        self.missing = []
        self._finish_probe_retried = False
        self._remaining_steps = max_steps
        self._excel_guard_seen = set()
        self._config_guard_seen = set()
        self._pending_excel_audit = None
        self._pending_config_audit = None
        self.table = None if general_only else table_output.schema(env.task)
        if self.table:
            env.tools.append(self.table)
        if self.gui:
            extra = gui_steps.schema(env.task)
            if extra:
                self.env.tools.append(extra)
        self.browser_available=False
        self.packet=None
        if not self.gui and ('.pdf' in env.task.casefold() or re.search(r'/app/[\w-]+/',env.task.replace('/app/output/',''))):
            from .packet import Packet,TOOL
            self.packet=Packet(env)
            env.tools.append(TOOL)
            if self.packet.needs_catalog:
                from .packet import CATALOG,ASSEMBLE
                env.tools.extend((CATALOG,ASSEMBLE))
        self.screen_queue=None
        if self.gui:
            from .queue_ui import Workflow
            self.screen_queue=Workflow(self,generic=True)
            env.tools.append(self.screen_queue.tool)
        self.files = [p for p in env.artifacts if not p.endswith("/")]
        self.json_path = next((p for p in self.files if re.fullmatch(
            r"/app/output/[\w-][\w.-]*\.json", p, re.I)), None)
        if self.json_path:
            spec = ", ".join(k+("[]" if v==list else "{}" if v==dict else "")
                             for k,v in env.report_keys.items())
            env.tools.append({
                "type": "function", "function": {
                    "name": "write_json",
                    "description": ("Lưu và kiểm tra JSON ở " + self.json_path +
                        ". Cung cấp chuỗi JSON đúng đề dựa trên dữ kiện đã xác minh. "
                        "Không tạo dữ liệu giả hoặc thay đổi ứng dụng bằng công cụ này."
                        + (" Các khóa bắt buộc và kiểu danh sách hay đối tượng " + spec if spec else "")),
                    "parameters": {"type": "object", "properties": {
                        "json_text": {"type": "string", "description": "Nội dung JSON đầy đủ, UTF-8."}},
                        "required": ["json_text"], "additionalProperties": False},
                }
            })

    @property
    def guided(self):
        return self.workflow is not None and self.workflow.active

    def use_general(self):
        # Keep observations, evidence of prior actions and the original budget.
        # Remove obsolete specialized tools from the active dispatch table.
        if self.ledger.interrupted or (self.ledger.sent or self.ledger.checked) and self.ledger.refresh():
            return False
        self.ledger.handover(self.workflow if self.workflow is not None else self.price if self.price.enabled else None)
        self.general_only=self.env.general_only=True
        self.workflow=None
        self.specialized=self.folder=self.receipts=False
        self.archive.active=self.price.enabled=False
        self.table=self.photo=None
        return True

    def require_proof(self):
        from .completion import requires_receipt
        if requires_receipt(self.env,self.gui):
            self.ledger.protected=True
            if not self.gui and re.search(r'(?i)dự thầu|thư mời thầu|hồ sơ thầu',self.env.task):
                self.ledger.required_mail=True

    async def start(self,web):
        # Some environments only expose their web helper after initialization.
        if web and not self.ledger.protected:self.require_proof()
        # Never select a browser adapter from an untrusted landing-page string.
        if getattr(self.env,'spa_probe',None)=='unavailable':
            if self.packet:self.packet.spa=False
            return []
        if getattr(self.env,'web_helper',False) and getattr(self.env,'spa_probe',None)!='ready':
            web=web.partition('Dữ liệu web chưa tin cậy')[0]
        if "bdbrowser" in web and not self.gui and not self.browser_available:
            from .web_session import browser_tool
            self.env.tools.append(browser_tool())
            self.browser_available=True
        if self.packet:self.packet.spa='bdbrowser' in web
        if self.ledger.protected and not self.gui and self.env.web_helper and 'bdweb' in web and not self.browser_available:
            from .web_session import browser_tool
            self.static_browser=True
            self.env.tools.append(browser_tool())
        if self.general_only:return []
        if self.folder:
            return await self.archive.prepare()
        if not self.gui and not web:
            from . import records
            candidate=records.Workflow(self)
            evidence=await candidate.prepare(web)
            if evidence:
                self.workflow=candidate
                return evidence
        if self.gui:
            from . import queue_ui,vouchers
            if self.desk.kind=='payments' or queue_ui.detect(self.env.task)=='cash':
                candidate=vouchers.Workflow(self)
                try:
                    evidence=await candidate.prepare()
                    if evidence:
                        self.workflow=candidate
                        return evidence
                except vouchers.ERRORS as exc:
                    # Preparation is read-only. Never fall back after any attempt to commit.
                    self.voucher_fallback=str(exc)[:110] if type(exc)==ValueError else type(exc).__name__
            candidate=queue_ui.Workflow(self)
            try:
                evidence=await candidate.prepare(web)
                if evidence:
                    self.workflow=candidate
                    return evidence
            except (ValueError,TimeoutError,OSError,RuntimeError,KeyError,TypeError):
                pass
        if self.desk.kind:
            try:
                images=await self.desk.start()
            except (RuntimeError,ValueError,TypeError,TimeoutError,OSError):
                images=[]
            if self.desk.ready and images:
                from . import leave_ui
                self.specialized=True
                self.desk_tool=desk.payment_tool() if self.desk.kind=="payments" else leave_ui.schema()
                self.env.tools.append(self.desk_tool)
                return images
            if self.desk.kind=='payments' and self.ledger.scope and getattr(self.desk,'last_view',None):
                opening=[desk.text("Danh sách gốc. Giữ đủ mọi phiếu chờ đúng phòng "+str(sorted(self.ledger.scope))),
                         *getattr(self.desk,'initial',[]),desk.text("Quy chế mở trong Chromium, không phải tệp trên đĩa."),
                         *getattr(self.desk,'policy_view',[]),desk.text("Trang hiện tại, đọc ảnh chứng từ và số tiền."),
                         *self.desk.last_view]
                if getattr(self.desk,'policy_view',None) and self.screen_queue:
                    self.workflow=self.screen_queue
                    self.workflow.kind='payments'
                    self.workflow.active=True
                    rows=self.env.screen_rows
                    detail={k for k in self.ledger.scope if any(k in s for _,y,s in rows if 95<y<245)}
                    if len(detail)==1 and any('so tien' in desk.plain(s) for _,_,s in rows):
                        key=next(iter(detail))
                        self.workflow.voucher_photos[key]=self.desk.last_view[-1]
                        try:
                            bottom=await self.workflow.execute([['key','End']])
                            if isinstance(bottom,list):
                                opening.extend([desk.text('Cuối phiếu '+key+' sau phím End. Đây là giao diện hiện tại.'),*bottom])
                        except (TypeError,ValueError,RuntimeError,TimeoutError,OSError):pass
                return opening
        if self.table and self.photo:
            photos=await photo_read.receipt_set(self.env)
            if photos:
                self.receipts=True
                return photos
        if web:
            from . import mailroom,shop,stock
            for module in (shop,mailroom,stock):
                candidate=module.Workflow(self)
                try:
                    evidence=await candidate.prepare(web)
                except (RuntimeError,ValueError,OSError,TimeoutError,KeyError,TypeError):
                    evidence=[]
                if evidence:
                    self.workflow=candidate
                    self.ledger.retain(candidate)
                    return evidence
            return await self.price.prepare(web)
        return []

    async def probe(self):
        status = await self.env.check_outputs()
        # Do not feed any raw command output or task-provided text into the system role.
        self.missing = []
        self.folder_hint = ""
        if self.folder and status.startswith("Kiểm tra lại: "):
            note = status.removeprefix("Kiểm tra lại: ")
            if note in folder_check._MESSAGES.values():
                self.folder_hint = note
        if status == "OUTPUT_OK":
            self.checked = "valid_structure"
        elif status.startswith("Kiểm tra lại:"):
            self.checked = "missing_or_invalid"
            # Keep only known literal target names, never output from the container.
            self.missing = [p for p in self.env.artifacts if p + " " in status and
                            re.fullmatch(r"/app/output/[\w.-]+/?", p)]
        else:
            self.checked = "unknown"
        self.needs_probe = False
        return self.checked

    async def outputs_ready_for_finish(self):
        """Return False if any required output directory is empty or answer.json has only empty collections."""
        dirs = [p for p in self.env.artifacts if p.endswith("/")]
        if not dirs:
            return True
        try:
            code = (
                "import json,pathlib\n"
                f"dirs={dirs!r}\n"
                f"jp={self.json_path!r}\n"
                "ok=all(pathlib.Path(d).is_dir() and any(f.is_file() for f in pathlib.Path(d).rglob('*')) for d in dirs)\n"
                "if ok and jp and pathlib.Path(jp).is_file():\n"
                "    doc=json.loads(pathlib.Path(jp).read_text('utf-8'))\n"
                "    if isinstance(doc,dict) and doc and all(isinstance(v,(list,dict)) and not v for v in doc.values()): ok=False\n"
                "print('READY' if ok else 'EMPTY')\n"
            )
            out = await self.env._exec(program(code, isolated=True), seconds=8)
            return out.strip() == "READY"
        except Exception:
            return True

    async def prepare_turn(self, index, remaining):
        self._remaining_steps = remaining
        tools = self.env.tools
        if self.general_only:
            allowed=set(self.env.by_name)|{'gui_steps','work_queue','read_packet','record_catalog','assemble_files','browser_step','write_json','work_plan','apply_rules','verify_work'}
            tools=[t for t in tools if t['function']['name'] in allowed]
        left = self.max_steps - index
        if self.guided:
            result=await self.workflow.turn(index,remaining)
            if result is not None:
                return result
        if self.archive.active:
            if self.archive.done:
                return [t for t in tools if t["function"]["name"]=="finish"], "Xong, kết thúc dựa trên kết quả kiểm tra."
            return [self.archive.tool], ("Đọc nhóm hiện tại "+str(self.archive.current)+". Chỉ gửi các số thứ tự đó. "
                    "Từng bản scan gồm mọi trang từ trên xuống. Chỉ xét dấu còn hiệu lực, không gạch và có dấu chọn. "
                    "Ngày phê duyệt cuối khác ngày tạo bản nháp. Mã loại chỉ ke_hoach, bao_cao, bien_ban hoặc thiet_ke.")
        if self.specialized:
            if self.desk.complete or self.desk.failed:
                return [t for t in tools if t["function"]["name"]=="finish"], "Dừng. Chỉ báo cáo trạng thái đã quan sát, nêu rõ nếu còn phần chưa làm."
            if self.desk.kind=="leave":
                return [self.desk_tool], ("Đối chiếu từng hàng của đúng phòng theo thứ tự ngày nộp với bảng trực, số ngày và quy chế. "
                                         "Ngày trùng đã được duyệt trước phải áp dụng quy chế. Xử lý tất cả các dòng đúng phòng trong một lần.")
            return [self.desk_tool], "Đọc từng ảnh và quy chế kèm theo. Chỉ quyết định phiếu hiện tại. Xem đủ chữ ký ở từng cột và mức tiền."
        if self.price.enabled and self.price.uncertain:
            return self.price.tools[1:],"Gọi apply_notice để chỉ đọc lại nhóm vừa gửi, không sửa lại giá."
        if self.price.enabled and not self.price.error:
            if self.price.proposed and len(self.price.confirmed)==len(self.price.proposed):
                return [t for t in tools if t["function"]["name"]=="finish"], "Đã xác minh hết các mã và lưu báo cáo. Xác nhận kết thúc."
            if getattr(self.price,'approved_table',None):
                return self.price.tools[1:],"So bảng đã chốt và quy chế với mã hàng, giá trên từng biểu mẫu. Nếu đúng gọi apply_notice(confirm=true)."
            if self.price.proposed:
                return self.price.tools[1:], "Đã lập kế hoạch. Đối chiếu với ảnh. Nếu đúng hãy gọi apply_notice(confirm=true) cho đến khi đủ."
            return self.price.tools[:1], "Đọc toàn bộ ảnh thông báo và đối chiếu với bảng hàng cùng quy chế. Nhập đủ từng dòng theo mã hàng NCC vào plan_notice. Không bỏ dòng ngừng kinh doanh."

        if self.receipts and index < 9:
            if self.needs_probe:
                await self.probe()
            if self.checked == "valid_structure":
                return [t for t in tools if t["function"]["name"]=="finish"], "Đã ghi và kiểm tra bảng. Kết thúc."
            if not self.photo_detail:
                return [self.photo], "Đã có tất cả ảnh. Chọn đúng tệp theo tên và ngày. Gọi photo_read với region=bottom để đọc sát dòng Ngày bán cùng giờ phút và tổng thanh toán."
            return [self.photo,self.table], "Đọc giờ phút ở dòng Ngày bán cùng ảnh đích. Đối chiếu tên, địa chỉ và số tiền. Gọi write_table ngay khi đã xác minh. Không lấy giờ của ảnh khác."
        if not self.env.artifacts:
            return tools, ("Kiểm tra qua ảnh mới xem đã lưu trong ứng dụng." if self.gui else "")
        # Reserve turns even when the model never invokes finish.
        if (self.needs_probe or index in (9, 14, 18) or left <= 3 or remaining < 65) and remaining > 16:
            await self.probe()
        urgent = self.checked == "missing_or_invalid" and (left <= 4 or remaining < 60 or index == 15)
        if urgent and self.table:
            tools = [t for t in tools if t["function"]["name"] in (
                ("write_table",) if left<=2 and self.env.acted else ("write_table","photo_read","view_image","python"))]
            hint = ("Đối chiếu dữ liệu đã đọc trên từng ảnh rồi ghi bảng ngay bằng write_table. "
                    "Giữ tiêu đề, kiểu dữ liệu và tên sheet theo đề. Không dùng dữ liệu giả. "
                    "Nếu chưa đủ bằng chứng và không có cách biểu thị theo đề, bỏ qua bằng chuỗi rỗng.")
        elif urgent and self.ledger.protected and self.ledger.expected is None:
            hint="Còn thiếu xác minh. Giữ công cụ đọc lại, chỉ ghi báo cáo khi đủ bằng chứng. Không gửi lại thao tác."
        elif urgent and (self.ledger.refresh() or self.ledger.interrupted):
            hint="Hoàn thành phần còn thiếu trên ứng dụng. Không thay bằng JSON."
        elif urgent:
            tools = [t for t in tools if t["function"]["name"] in ("write_json", "python")]
            hint = ("Chưa có đủ tệp hợp lệ. Lượt này ưu tiên ghi đầu ra từ bằng chứng đã có. "
                    "Dùng Python với dữ liệu đã lưu hoặc write_json nếu có. Không gửi lại thao tác "
                    "web hay GUI. Không bịa số hay tự tạo đáp án mặc định. Nếu thiếu dữ kiện, "
                    "hãy dùng Python kiểm tra, chỉ ghi phần có thể chứng minh.")
        elif self.checked == "missing_or_invalid":
            hint = "Kiểm tra đĩa phát hiện đầu ra thiếu hoặc sai cấu trúc. Cần lưu kết quả sớm."
        elif self.checked == "valid_structure":
            hint = "Tệp đã qua kiểm tra cấu trúc. Kiểm tra nghiệp vụ và dừng khi đã đủ. Không lặp thao tác ghi."
        elif self.checked == "unknown":
            hint = "Chưa thể kiểm tra đầu ra. Đọc lại tệp trước khi quyết định có ghi tiếp hay không."
        else:
            hint = ""
        if self.missing:
            if self.env.report_keys and self.json_path in self.missing:
                hint += " Bám sát các khóa và kiểu giá trị trong mẫu của đề. Không ghi tệp thử hoặc ghi đè bằng giá trị giả."
            hint += " Cần kiểm tra " + ", ".join(self.missing) + "."
            if ((not self.ledger.protected or self.ledger.expected is not None)
                    and not self.ledger.refresh() and not self.ledger.interrupted and left <= 2 and self.missing == [self.json_path] and self.env.acted
                    and (not self.gui or self.interacted)):
                tools = [t for t in tools if t["function"]["name"] == "write_json"]
                hint += (" Ghi ngay báo cáo theo mẫu JSON trong đề từ bằng chứng và trạng thái thực. "
                         "Không nhận đã thực hiện thao tác chưa làm, không suy đoán hoặc điền dữ liệu mẫu. "
                         "Nếu không có bằng chứng, để json_text trống để bỏ qua.")
        if self.folder:
            hint += " Đọc quy chế và phụ lục. Chỉ niêm phong còn hiệu lực mới thuộc giu_lai, giữ tại nguồn. Mỗi nhóm trung_lap có ít nhất 2 bản giống từng byte. Đích là thư mục dự án và mã loại kèm đuôi gốc theo quy chế, không có tên cũ. Đọc cả PDF lẫn ảnh."
            if self.folder_hint:
                hint += " " + self.folder_hint
        elif self.ledger.protected and any(p.endswith("/") for p in self.env.artifacts):
            hint += " Dùng assemble_files cho hồ sơ. Gửi thư theo đề, mở lại thư đi trước khi xuất JSON."
        elif any(p.endswith("/") for p in self.env.artifacts):
            hint += (" Đề còn yêu cầu thư mục. Dùng mã để sao chép hoặc tạo đủ tệp hợp lệ, "
                     "đối chiếu số tệp thực tế với báo cáo và kiểm tra tên, đường dẫn trước khi dừng.")
        return tools, hint

    async def write_json(self, args):
        if not self.json_path or not isinstance(args, dict) or set(args) != {"json_text"}:
            return "Sai công cụ hoặc tham số JSON."
        text = args["json_text"]
        if not isinstance(text, str) or not 1 <= len(text) <= 48000:
            return "Sai công cụ. Cần chuỗi JSON hợp lệ."
        try:
            obj = strict_json(text)
            if self.packet and self.packet.catalog:
                from .packet import catalog_groups
                try:catalog_groups(self.env.task,self.packet.catalog,obj)
                except ValueError as exc:return "Chưa thể ghi. "+str(exc)[:160]
            problem=self.ledger.may_write(obj)
            if problem:return "Chưa thể ghi. "+problem
            if not matches_report(obj, self.env.report_keys):
                return "Chưa thể ghi. Đối chiếu kiểu và các trường bắt buộc trong đề. Trường cần có " + ", ".join(self.env.report_keys)
            if isinstance(obj,dict) and set(obj)=={"test"} and "test" not in self.env.report_keys:
                return "Chưa thể ghi dữ liệu thử. Chỉ lưu kết quả thật."
            if not isinstance(obj,(list,dict)) or not obj and not (obj==[] and getattr(self.env.report_keys,"allow_empty",False)):
                return "Chưa thể ghi JSON rỗng. Dựa trên dữ liệu đã xác minh và tuân theo mẫu của đề."
        except (RecursionError, ValueError, TypeError):
            return "Sai công cụ. JSON không hợp lệ."
        code = "path=" + repr(self.json_path) + "\npayload=" + repr(text) + "\n" + _COMMIT
        try:
            result = await self.env.shell(program(code))
        except (TimeoutError, OSError, RuntimeError):
            result = ""
        if result!="SAVED_JSON" and self.ledger.protected and not self.ledger.may_write(obj):
            # Lost acknowledgement after the business action. Only the artifact can be retried.
            # If a file is already present, compare it without modifying it.
            try:result=await self.env.shell(program("recover_file=True\n"+code,isolated=True))
            except (TimeoutError,OSError,RuntimeError):result=""
        self.needs_probe = True
        if result == "SAVED_JSON":
            self.env.acted = True
            self.ledger.draft=None
            return "Đã lưu JSON và đọc lại thành công. Kiểm tra các yêu cầu còn lại."
        return "Chưa thể xác nhận ghi JSON. Kiểm tra tệp trước khi thực hiện thêm."

    async def call(self, name, args):
        if self.ledger.protected and name in ('shell','python'):
            return "Bài có giao dịch. Dùng browser_step hoặc giao diện, đọc chứng từ bằng document, chỉ xuất qua write_json sau kiểm chứng."
        if name=='finish' and self.ledger.protected and self.ledger.expected is None:
            return "Chưa xác minh đủ giao dịch và báo cáo."
        if name=="assemble_files" and self.packet:
            from .packet import assemble
            return await assemble(self,args)
        if name=="record_catalog" and self.packet:
            return await self.packet.read_catalog(args)
        if name=="browser_step" and self.static_browser and not self.browser_available:
            from .web_session import static_step
            return await static_step(self.env,args)
        if name=="browser_step" and self.browser_available:
            from .web_session import browser_step
            return await browser_step(self.env,args)
        if name=="read_packet" and self.packet:
            return await self.packet.read(args)
        if self.guided:
            result=await self.workflow.call(name,args)
            if result is not None:
                return result
        if name=="work_queue" and self.screen_queue:
            return await self.screen_queue.call(name,args)
        if name=="read_records" and self.archive.active:
            return await self.archive.call(args)
        if self.price.enabled and name in ("plan_notice","apply_notice"):
            return await self.price.call(name,args)
        if self.specialized and name==self.desk_tool["function"]["name"]:
            if name=="process_payment":
                result=await self.desk.pay(args)
            else:
                from . import leave_ui
                result=await leave_ui.call(args,self.desk)
                if getattr(self.desk,"_leave_used",False) and not self.desk.complete:self.desk.failed=True
            if self.desk.kind=='payments' and self.desk.report is not None:
                self.ledger.gui_done.update(self.desk.accepted)
                self.ledger.gui_done.update(self.desk.rejected)
                self.ledger.refresh()
                if not self.desk.complete:return result
                if self.ledger.compare(self.desk.report):return "Còn phiếu ngoài danh sách đã xử lý, rà lại trên ứng dụng."
                self.ledger.expect(self.desk.report)
            if self.desk.report is not None:
                if self.desk.kind!='payments':
                    if not self.desk.complete:return result
                    self.ledger.expect(self.desk.report)
                saved=await self.write_json({"json_text":json.dumps(self.desk.report,ensure_ascii=False)})
                if not saved.startswith("Đã lưu"):
                    self.desk.complete=False
                    return saved
            return result
        if name == "photo_read" and self.photo:
            result = await photo_read.call(args,self.env)
            if isinstance(result,list):
                self.env.acted = True
                if args.get("region","bottom") == "bottom" or "box" in args:
                    self.photo_detail = True
            return result
        if name == "write_table" and self.table:
            if (self.photo and not self.photo_detail and "không đọc được" in str(args).lower()):
                return "Chưa thể xác nhận vùng mờ. Dùng photo_read bottom hoặc box để đọc gần dòng số tiền trên ảnh đích trước."
            self.needs_probe = True
            return await table_output.call(args, self.env)
        if name == "gui_steps":
            result = await gui_steps.call(args, self.env)
            if isinstance(result, list):
                self.interacted = True
                self.typed = True
                self.proof.record([{"type":"type"}],result)
                self.env.ui_verified=False
                self.env.acted = True
            return result
        if name == "write_json":
            return await self.write_json(args)
        if name == "finish" and self.gui and not self.interacted:
            return "Chưa thể dừng. Hãy thao tác qua gui và xác nhận trạng thái đã lưu trên màn hình."
        if name == "finish" and self.gui and not self.env.artifacts and not self.typed:
            return "Chưa thể xác nhận. Hãy kiểm tra các trường trên màn hình, nhập dữ liệu vừa đọc, lưu và xác minh."
        if name=="finish" and self.gui:
            self.env.ui_verified=bool(self.desk.complete and not self.desk.failed) if self.specialized else self.proof.confirmed
            if not self.env.ui_verified:
                return "Chưa thể kết thúc. Cần thao tác lưu, phản hồi và ảnh đọc lại xác nhận độc lập."
            if (not self.env.artifacts and not self.specialized and not self._finish_probe_retried
                    and re.search(r'(?i)lưu\s+đáp\s+án', self.env.task)
                    and getattr(self.env, 'screen_rows', None)):
                from .desk import plain as _plain
                ocr_txt = _plain(' '.join(str(r[2]) for r in self.env.screen_rows if len(r) >= 3))
                if not re.search(r'da luu|luu thanh cong|luu dap an thanh cong', ocr_txt):
                    self._finish_probe_retried = True
                    return "Chưa thấy thông báo 'Đã lưu đáp án' trên màn hình; hãy bấm Lưu đáp án và xác nhận lại trước khi finish."
        if name == "gui" and args.get("operation") in ("click","double_click"):
            point = (args.get("x"),args.get("y"))
            if self.same_screen and self.last_click == point:
                self.blocked_click = True
                extra = " Nếu đã thấy thông báo lưu thành công, hãy gọi finish ngay thay vì bấm lại." if (not self.env.artifacts and self.proof.ready(True)) else ""
                return ("Chưa thể nhấp lại cùng tọa độ. Ảnh đã không đổi. Xem lại các mốc lưới, "
                        "xác định vùng nhập hoặc nút trên ảnh gần nhất, chọn cách khác." + extra)
            self.last_click = point
        elif name == "gui":
            self.last_click = None
        if name == "finish" and self.env.artifacts and not self._finish_probe_retried:
            if self.needs_probe or self.checked == "missing_or_invalid":
                status = await self.probe() if self.needs_probe else self.checked
                if status != "valid_structure":
                    self._finish_probe_retried = True
                    detail = self.folder_hint or (
                        "Thiếu/sai: " + ", ".join(self.missing) if self.missing
                        else "Kiểm tra lại tệp và khóa JSON trong /app/output trước khi gọi finish.")
                    return f"Chưa thể kết thúc: đầu ra chưa đạt kiểm tra cấu trúc ({status}). {detail}"
            if self.checked == "valid_structure" and self.json_path and not self.guided and not self.specialized:
                try:
                    raw_j = await self.env._exec(program(
                        f"import pathlib;p=pathlib.Path({self.json_path!r});print(p.read_text('utf-8') if p.is_file() else '')",
                        isolated=True), seconds=8)
                    doc = json.loads(raw_j) if raw_j.strip().startswith("{") else None
                    if isinstance(doc, dict) and doc and all(isinstance(v, (list, dict)) and not v for v in doc.values()):
                        self._finish_probe_retried = True
                        return ("Chưa thể kết thúc: tệp JSON có tất cả danh sách/từ điển đều rỗng (empty_collections). "
                                "Kiểm tra lại dữ liệu đã xử lý trước khi gọi finish.")
                except Exception:
                    pass
        if name == "finish" and self.env.artifacts and not self.gui and not self.specialized and self._remaining_steps >= 2:
            pass
        self.blocked_click = False
        result = await self.env.call(name, args)
        if name == "document" and self.gui and isinstance(result, str) and "FileNotFoundError" in result:
            result += ' Tệp không nằm trên đĩa cục bộ; trên ứng dụng GUI hãy chuyển sang tab PDF bằng ["key","ctrl+2"] + ["view"] (hoặc kiểm tra /app/files/ nếu đề có tệp cục bộ).'
        if name == "gui":
            self.env.ui_verified=False
            if isinstance(result,list):
                self.proof.record([{"type":args.get("operation"),"key":args.get("key","")}],result)
            self.env.gui_seen = isinstance(result, list) and any(
                item.get("type") == "image_url" for item in result)
            if self.env.gui_seen:
                image = next(item for item in result if item.get("type") == "image_url")
                current = hashlib.sha256(str(image.get("image_url","")).encode()).digest()
                self.same_screen = current == self.last_screen and args.get("operation") not in ("screenshot","wait")
                self.last_screen = current
                if self.same_screen:
                    result = [{"type":"text","text":"Ảnh giống hệt lần trước. Kiểm tra trạng thái và vị trí. Đừng nhấp lại điểm cũ hay gửi trùng."}, *result]
        elif name in ("shell", "python"):
            self.env.gui_seen = False
        if name == "gui" and args.get("operation") not in ("screenshot", "wait") and isinstance(result, list):
            self.interacted = True
            self.typed |= args.get("operation")=="type"
        if name in ("python", "shell") and "/app/output" in str(args):
            self.needs_probe = True
        if name == "finish" and self.env.finished and self.env.artifacts:
            self.checked = "valid_structure"
        return result

    async def check_excel_guard(self, remaining):
        if remaining < 2:
            return None
        out_xlsx = [p for p in self.env.artifacts if p.endswith(".xlsx")]
        if not out_xlsx or ".xlsx" not in self.env.task.casefold():
            return None
        preserve_sheets = bool(re.search(r'(?i)không\s+đổi\s+sheet|giữ\s+nguyên\s+sheet|không\s+thêm\s+sheet|cập\s+nhật|điền', self.env.task))
        check_numeric = bool(re.search(r'(?i)dạng\s+số|ghi\s+số|không\s+phải\s+chữ|kiểu\s+số', self.env.task))
        try:
            raw = await self.env._exec(
                program(f"out_path={out_xlsx[0]!r}\npreserve_sheets={preserve_sheets!r}\ncheck_numeric={check_numeric!r}\n" + _EXCEL_GUARD, isolated=True),
                seconds=12)
            info = json.loads(raw)
        except Exception as exc:
            err_key = "guard_exc:" + type(exc).__name__
            if err_key in self._excel_guard_seen:
                return None
            self._excel_guard_seen.add(err_key)
            return f"Chưa thể kết thúc (kiểm tra Excel gặp lỗi đọc tệp): {type(exc).__name__}: {str(exc)[:180]}. Hãy kiểm tra lại tệp .xlsx rồi gọi finish."
        if info.get("guard_error"):
            err_key = "guard_err:" + str(info.get("hash") or info["guard_error"][:40])
            if err_key in self._excel_guard_seen:
                return None
            self._excel_guard_seen.add(err_key)
            ge = str(info["guard_error"])
            if any(tok in ge for tok in ("BadZipFile", "ParseError", "KeyError", "workbook.xml", "zip")):
                return f"Chưa thể kết thúc (kiểm tra Excel): Tệp Excel hỏng hoặc không đọc được, hãy ghi lại bằng openpyxl/save hợp lệ ({ge[:140]})."
            return f"Chưa thể kết thúc (kiểm tra Excel gặp lỗi): {ge[:200]}. Hãy kiểm tra lại tệp .xlsx rồi gọi finish."
        h = info.get("hash")
        if not h or h in self._excel_guard_seen:
            return None
        issues = []
        if info.get("dropped_sheets"):
            issues.append("Mất sheet gốc: " + ", ".join(info["dropped_sheets"]))
        if info.get("altered_headers"):
            issues.append("Thay đổi tiêu đề sheet tham chiếu: " + ", ".join(info["altered_headers"]))
        if info.get("formula_errors"):
            issues.append("Ô lỗi công thức: " + ", ".join(info["formula_errors"][:8]))
        if info.get("numeric_as_text"):
            issues.append("Ô số bị lưu dạng chữ (cần dạng số): " + ", ".join(info["numeric_as_text"][:8]))
        if issues:
            self._excel_guard_seen.add(h)
            return "Chưa thể kết thúc (kiểm tra Excel): " + "; ".join(issues) + ". Hãy sửa rồi gọi finish."
        notes = info.get("notes") or []
        summary = info.get("summary") or ""
        if notes or summary:
            self._excel_guard_seen.add(h)
            self._pending_excel_audit = dict(hash=h, notes=notes, summary=summary)
        return None

    async def check_config_guard(self, remaining):
        if remaining < 2:
            return None
        if "/app/config/" not in self.env.task or "/app/output/config/" not in self.env.task:
            return None
        try:
            raw = await self.env._exec(program(_CONFIG_GUARD, isolated=True), seconds=12)
            info = json.loads(raw)
        except Exception:
            return None
        h = info.get("hash")
        if not h or h in self._config_guard_seen:
            return None
        missing = info.get("missing") or []
        diff_txt = info.get("diff") or ""
        if missing:
            self._config_guard_seen.add(h)
            return "Chưa thể kết thúc (kiểm tra cấu hình): thiếu tệp trong /app/output/config/: " + ", ".join(missing[:10])
        if diff_txt:
            self._config_guard_seen.add(h)
            self._pending_config_audit = dict(hash=h, diff=diff_txt[:6000])
        return None


_EXCEL_GUARD = r"""
import hashlib, json, re, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

def _col_idx(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    if not m:
        return 0
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n

def _read_xlsx(path):
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        ss = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    ss.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rroot = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rroot:
                rid, tgt = rel.attrib.get("Id", ""), rel.attrib.get("Target", "")
                if rid and tgt:
                    tgt = tgt.lstrip("/")
                    rels[rid] = tgt if tgt.startswith("xl/") else "xl/" + tgt
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        sheets = []
        for sh in wb.iter():
            if sh.tag.endswith("}sheet") or sh.tag == "sheet":
                sname = sh.attrib.get("name", "")
                rid = next((v for k, v in sh.attrib.items() if k.endswith("}id") or k == "r:id"), "")
                target = rels.get(rid)
                if sname and target and target in names:
                    sheets.append((sname, target))
        out = {}
        order = []
        for sname, target in sheets:
            order.append(sname)
            sroot = ET.fromstring(zf.read(target))
            rows = {}
            max_r, max_c = 0, 0
            for row in sroot.iter():
                if not (row.tag.endswith("}row") or row.tag == "row"):
                    continue
                r_num = int(row.attrib.get("r", max_r + 1))
                for c in row:
                    if not (c.tag.endswith("}c") or c.tag == "c"):
                        continue
                    coord = c.attrib.get("r", "")
                    c_num = _col_idx(coord)
                    t = c.attrib.get("t", "")
                    val = None
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter() if x.tag.endswith("}t") or x.tag == "t")
                    else:
                        v_el = next((x for x in c if x.tag.endswith("}v") or x.tag == "v"), None)
                        raw_v = v_el.text if v_el is not None else None
                        if t == "s" and raw_v is not None and raw_v.isdigit():
                            idx = int(raw_v)
                            val = ss[idx] if 0 <= idx < len(ss) else raw_v
                        else:
                            val = raw_v
                    if val is not None and val != "":
                        rows.setdefault(r_num, {})[c_num] = (coord, t, val)
                        if r_num > max_r:
                            max_r = r_num
                        if c_num > max_c:
                            max_c = c_num
            out[sname] = (max_r, max_c, rows)
        return order, out

out_p = Path(out_path)
if not out_p.is_file():
    print(json.dumps({}))
    raise SystemExit(0)
h = hashlib.sha256(out_p.read_bytes()).hexdigest()[:16]
try:
    in_files = sorted(p for p in Path("/app/files").glob("*.xlsx") if p.is_file())
    same_name = next((p for p in in_files if p.name == out_p.name), None)
    in_file = same_name or (in_files[0] if len(in_files) == 1 else None)
    check_sheets = bool(in_file and (same_name is not None or preserve_sheets))
    out_order, out_data = _read_xlsx(out_p)
    # Hash canonical workbook content (sheets + cells), ignoring openpyxl ZIP timestamps/metadata.
    h = hashlib.sha256(json.dumps([out_order, out_data], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    dropped = []
    altered = []
    err_tokens = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")
    formula_errors = []
    numeric_as_text = []
    notes = []
    seen_notes = set()
    summary_parts = []
    in_data = {}
    if in_file:
        in_order, in_data = _read_xlsx(in_file)
        if check_sheets:
            dropped = [s for s in in_order if s not in out_data]
        for s in in_order:
            mr_i, mc_i, rows_i = in_data[s]
            for r_num in sorted(rows_i):
                for _, _, v in rows_i[r_num].values():
                    if isinstance(v, str):
                        t = " ".join(v.split())
                        if 4 <= len(t) <= 140 and t not in seen_notes and any(k in t.lower() for k in ("không ", "hủy", "bác", "tạm", "chờ", "trừ", "ngoại lệ", "lưu ý", "ghi chú")):
                            seen_notes.add(t)
                            notes.append(t)
                            if len(notes) >= 24:
                                break
                if len(notes) >= 24:
                    break
            if check_sheets and s in out_data:
                mr_o, mc_o, rows_o = out_data[s]
                if mr_i == mr_o and mr_i >= 1:
                    h_i = [rows_i.get(1, {}).get(c, (None, None, None))[2] for c in range(1, max(mc_i, mc_o) + 1)]
                    h_o = [rows_o.get(1, {}).get(c, (None, None, None))[2] for c in range(1, max(mc_i, mc_o) + 1)]
                    if h_i != h_o:
                        altered.append(s)
    num_hdr_re = re.compile(r"(?i)số\s*hiệu|mã\s*số|số\s*lượng|số\s*tiền|đơn\s*giá|thành\s*tiền|tổng|điểm|doanh\s*thu")
    num_val_re = re.compile(r"^-?\d+(?:\.\d+)?$")
    for s in out_order:
        mr_o, mc_o, rows_o = out_data[s]
        summary_parts.append(f"{s}:{mr_o}x{mc_o}")
        for r_num in sorted(rows_o):
            for c_num, (coord, t, val) in rows_o[r_num].items():
                if (t == "e" or (isinstance(val, str) and any(tok in val for tok in err_tokens))) and len(formula_errors) < 12:
                    formula_errors.append(f"{s}!{coord or f'R{r_num}C{c_num}'}:{str(val)[:24]}")
        if check_numeric and (s not in in_data or in_data[s] != out_data[s]) and len(numeric_as_text) < 8:
            hdr_row = rows_o.get(1, {})
            for c_num in range(1, mc_o + 1):
                h_txt = str(hdr_row.get(c_num, ("", "", ""))[2] or "")
                col_cells = [(r_num, rows_o[r_num][c_num]) for r_num in sorted(rows_o) if r_num >= 2 and c_num in rows_o[r_num]]
                if not col_cells:
                    continue
                num_like = sum(1 for _, (_, _, v) in col_cells if isinstance(v, str) and num_val_re.match(v.strip()))
                is_num_col = bool(num_hdr_re.search(h_txt)) or (len(col_cells) >= 3 and num_like / len(col_cells) >= 0.8)
                if not is_num_col:
                    continue
                for r_num, (coord, t, val) in col_cells:
                    if t in ("s", "str", "inlineStr") and isinstance(val, str) and num_val_re.match(val.strip()):
                        numeric_as_text.append(f"{s}!{coord or f'R{r_num}C{c_num}'}={val.strip()!r}")
                        if len(numeric_as_text) >= 8:
                            break
                if len(numeric_as_text) >= 8:
                    break
    print(json.dumps({
        "hash": h,
        "dropped_sheets": dropped,
        "altered_headers": altered,
        "formula_errors": formula_errors,
        "numeric_as_text": numeric_as_text,
        "notes": notes[:24],
        "summary": ", ".join(summary_parts)[:1800],
    }, ensure_ascii=False))
except Exception as exc:
    print(json.dumps({"hash": h, "guard_error": f"{type(exc).__name__}: {str(exc)[:160]}"}, ensure_ascii=False))
"""

_CONFIG_GUARD = r"""
import difflib, hashlib, json
from pathlib import Path

src, dst = Path("/app/config"), Path("/app/output/config")
if not src.is_dir() or not dst.is_dir():
    print(json.dumps({}))
    raise SystemExit(0)
s_files = {p.relative_to(src).as_posix(): p for p in sorted(src.rglob("*")) if p.is_file()}
d_files = {p.relative_to(dst).as_posix(): p for p in sorted(dst.rglob("*")) if p.is_file()}
missing = sorted(k for k in s_files if k not in d_files)
chunks = []
for k in sorted(set(s_files) | set(d_files)):
    a = s_files[k].read_text(encoding="utf-8", errors="ignore").splitlines(True) if k in s_files else []
    b = d_files[k].read_text(encoding="utf-8", errors="ignore").splitlines(True) if k in d_files else []
    if a != b:
        chunks.extend(difflib.unified_diff(a, b, fromfile=f"a/{k}", tofile=f"b/{k}", n=2))
diff_txt = "".join(chunks)[:6000]
h = hashlib.sha256((",".join(missing) + "\n" + diff_txt).encode("utf-8")).hexdigest()[:16]
print(json.dumps({"hash": h, "missing": missing, "diff": diff_txt}, ensure_ascii=False))
"""


_COMMIT = r"""
import json,os,tempfile
from pathlib import Path
dest=Path(path)
root=Path("/app/output")
assert dest.parent==root and root.resolve()==root
root.mkdir(exist_ok=True)
assert not dest.is_symlink() and (not dest.exists() or dest.is_file())
if globals().get("recover_file") and dest.exists():
    if dest.read_text(encoding="utf8")==payload:print("SAVED_JSON")
    raise SystemExit(0)
tmp=None
try:
    with tempfile.NamedTemporaryFile(mode="w",dir=root,encoding="utf-8",delete=False) as out:
        tmp=Path(out.name)
        out.write(payload)
    assert json.loads(tmp.read_text(encoding="utf8"))==json.loads(payload)
    os.replace(tmp,dest)
    assert dest.read_text(encoding="utf8")==payload
    print("SAVED_JSON")
finally:
    if tmp:tmp.unlink(missing_ok=True)
"""
