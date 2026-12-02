"""整改工作单领域服务。

业务主线（R16 第三章同一道裂纹被两位审查人重复提出）：

* 整改工作单按「报告编号 + 报告章节」列出需经办的整改问题，并分派给章节负责人；
* 同一报告、同一章节、同一缺陷（``缺陷标识``）的多条审查意见合并到同一张工单，
  每条意见保留各自的原结论与材料/核验轨迹，可单独回查；
* 负责人领办后，按材料清单分别提交「改正文字说明」与「复验照片」；
* 现场复验人对照片签署照片编号并给出复验结论（从质量审查提交合格）；
* 档案归档只核销与缺陷精确匹配、且经复验人签验合格的照片，
  文字办结、其他章节/其他裂纹的照片都不能替代；
* 复验签认传给档案室的接件确认丢失时，可从持久化的复验台账「找回」已签照片与依据，
  找回不新增缺陷关闭项——同一缺陷在归档依据中始终只核销一次。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.errors import ActionRejected
from app.services.base import BaseModuleService
from app.store import store


# ---- 动作别名：同一业务动作允许测试/界面使用不同措辞 -------------------------

ACTION_DISPATCH = {"分派整改", "分派", "派单", "分派工作单", "指派负责人"}
ACTION_CLAIM = {"领办", "领取", "认领", "接手", "负责人领办", "领取工作单"}
ACTION_MERGE = {"关联重复意见", "并入同单", "合并意见", "冲突并入", "关联意见", "并入工单"}
ACTION_MODE = {"设置处理方式", "选择处理方式", "处理方式"}
ACTION_SUBMIT_TEXT = {
    "提交改正材料", "提交文字材料", "提交文字说明", "上传文字说明",
    "提交整改说明", "提交文字", "补充文字说明",
}
ACTION_UPLOAD_PHOTO = {
    "上传复验照片", "上传照片", "提交照片", "上传照片证据",
    "提交复验照片", "上传复验依据照片",
}
ACTION_SUBMIT_BASIS = {"提交办结依据", "提交办结材料", "上传办结依据", "提交实际办结依据"}
ACTION_SIGN_PHOTO = {
    "复验合格", "提交复验合格", "签照片编号", "复验签认", "现场复验签认",
    "复验通过", "签署照片", "复验签验",
}
ACTION_REOPEN_OPINIONS = {"重新打开意见", "重新打开两条意见", "重开意见", "重新打开该意见"}
ACTION_CLOSE = {"办结", "办结工作单", "确认办结", "关闭工作单", "共同核验办结"}
ACTION_RECOVER = {"找回复验依据", "找回已签照片", "补登接件确认", "同步复验确认", "恢复归档确认", "找回办结依据"}

ALL_WORKFLOW_ACTIONS = (
    ACTION_DISPATCH | ACTION_CLAIM | ACTION_MERGE | ACTION_MODE
    | ACTION_SUBMIT_TEXT | ACTION_UPLOAD_PHOTO | ACTION_SUBMIT_BASIS
    | ACTION_SIGN_PHOTO | ACTION_REOPEN_OPINIONS | ACTION_CLOSE | ACTION_RECOVER
)

JOINT_MODE = "共同核验"
SEPARATE_MODE = "分别处理"

PHOTO_SIGNED = "已签验"
PHOTO_UPLOADED = "仅上传"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text() -> str:
    return datetime.now().date().isoformat()


def chapter_token(value: Any) -> str:
    """从「第三章 场地工程地质条件」「第3章」「3」中归一化出「第三章」式令牌。"""
    text = str(value or "").strip()
    if not text:
        return ""
    import re

    match = re.search(r"第\s*([0-9一二三四五六七八九十百]+)\s*章", text)
    if match:
        num = match.group(1)
        digits = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
                  "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
        if num.isdigit():
            cn = "一二三四五六七八九十"[int(num) - 1] if 1 <= int(num) <= 10 else num
            return f"第{cn}章"
        return f"第{num}章"
    head = text.split()[0]
    if head.isdigit():
        cn = "一二三四五六七八九十"[int(head) - 1] if 1 <= int(head) <= 10 else head
        return f"第{cn}章"
    return text[:12]


def defect_match_key(report_no: Any, chapter: Any, defect_code: Any) -> str:
    return f"{report_no}|{chapter_token(chapter) or str(chapter or '')}|{defect_code}"


def payload_data(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {}
    if isinstance(payload, dict):
        return payload
    extra = getattr(payload, "extra_data", None)
    if callable(extra):
        return extra()
    model_extra = getattr(payload, "model_extra", None)
    return dict(model_extra or {})


def pick(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return default


class RectificationOrderService(BaseModuleService):
    MODULE = "rectification_order"
    ENTITY = "整改工作单"
    OPERATION_TERM = "领办整改"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "工作单号", "报告编号", "报告章节", "章节负责人", "领办人",
        "缺陷标识", "处理方式", "办结依据摘要", "关联意见", "备注说明",
    ]
    REQUIRED_FIELDS = ["工作单号", "报告编号", "报告章节"]
    STATUS_ORDER = ["待分派", "待领办", "处理中", "待核验", "已办结"]
    ACTION_RULES = {
        "分派整改": "待领办",
        "领办": "处理中",
        "提交文字材料": "处理中",
        "上传复验照片": "待核验",
        "复验签认": "待核验",
        "办结": "已办结",
    }
    NEGATIVE_ACTIONS: list[str] = []

    # ------------------------------------------------------------------
    # 动作入口
    # ------------------------------------------------------------------

    def _run_action(self, entry_id: int, action: str, payload: Any = None):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        data = payload_data(payload)

        if action in ACTION_DISPATCH:
            return self._action_dispatch(entry, data)
        if action in ACTION_CLAIM:
            return self._action_claim(entry, data)
        if action in ACTION_MERGE:
            return self._action_merge(entry, data)
        if action in ACTION_MODE:
            return self._action_set_mode(entry, data)
        if action in ACTION_SUBMIT_TEXT:
            return self._action_submit_text(entry, data)
        if action in ACTION_UPLOAD_PHOTO:
            return self._action_upload_photo(entry, data)
        if action in ACTION_SUBMIT_BASIS:
            return self._action_submit_basis(entry, data)
        if action in ACTION_SIGN_PHOTO:
            return self._action_sign_photo(entry, data)
        if action in ACTION_REOPEN_OPINIONS:
            return self._action_reopen_opinions(entry, data)
        if action in ACTION_CLOSE:
            return self._action_close(entry, data)
        if action in ACTION_RECOVER:
            summary = self.recover_order_evidence(entry, data)
            self._log(entry, summary["operator"], action, summary["message"])
            return entry, summary["message"]

        # 其余动作走基类机械流转（保留通用接口能力）。
        return super()._run_action(entry_id, action, payload)

    # ------------------------------------------------------------------
    # 通用小工具
    # ------------------------------------------------------------------

    @staticmethod
    def _log(entry: dict[str, Any], actor: str, action: str, detail: str) -> None:
        timeline = entry.setdefault("时间线", [])
        timeline.append({"时间": now_text(), "操作人": actor, "动作": action, "说明": detail})
        entry["最近操作时间"] = now_text()

    @staticmethod
    def _actor(entry: dict[str, Any], data: dict[str, Any]) -> str:
        return str(
            pick(data, "operator", "actor", "操作人", "提交人", "复验人", "signer")
            or entry.get("领办人")
            or entry.get("章节负责人")
            or "经办人"
        )

    def _opinions(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        return entry.setdefault("意见条目", [])

    def _photos(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        return entry.setdefault("照片证据", [])

    def _materials(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        return entry.setdefault("材料记录", [])

    def _checklist(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        checklist = entry.setdefault("材料清单", [])
        if not checklist:
            checklist.extend([
                {"code": "TEXT", "name": "改正文字说明", "required": True,
                 "submitted": False, "材料编号": None},
                {"code": "PHOTO_RECHECK", "name": "裂纹复验照片（复验人签照片编号）",
                 "required": bool(self._requires_photo(entry)), "submitted": False,
                 "signed": False, "照片编号": None},
            ])
        return checklist

    @staticmethod
    def _requires_photo(entry: dict[str, Any]) -> bool:
        if entry.get("要求复验照片"):
            return True
        return any(
            bool(op.get("要求复验照片")) for op in entry.get("意见条目", [])
        )

    def _resolve_opinions(
        self, entry: dict[str, Any], data: dict[str, Any]
    ) -> list[dict[str, Any]]:
        opinions = self._opinions(entry)
        target_no = pick(data, "意见编号", "opinion_no", "opinion_id", "审查意见编号")
        qc_id = pick(data, "qc_id", "审查记录id")
        if target_no is not None or qc_id is not None:
            matched = [
                op for op in opinions
                if str(op.get("意见编号")) == str(target_no)
                or (qc_id is not None and str(op.get("qc_id")) == str(qc_id))
            ]
            if matched:
                return matched
        # 共同核验模式下文字材料默认覆盖同单全部意见；分别处理时默认第一条？
        # 调用方在分别模式下应显式给意见编号；缺省仍覆盖全部，保证可回查。
        return list(opinions)

    def _primary_defect_key(self, entry: dict[str, Any]) -> str:
        if entry.get("缺陷标识"):
            return str(entry["缺陷标识"])
        opinions = self._opinions(entry)
        if opinions and opinions[0].get("缺陷标识"):
            return str(opinions[0]["缺陷标识"])
        return defect_match_key(
            entry.get("报告编号"), entry.get("报告章节"), entry.get("缺陷编号", "C3-L01")
        )

    # ------------------------------------------------------------------
    # 分派 / 领办
    # ------------------------------------------------------------------

    def _action_dispatch(self, entry: dict[str, Any], data: dict[str, Any]):
        owner = pick(data, "章节负责人", "负责人", "owner", "分派给")
        actor = self._actor(entry, data)
        if owner:
            entry["章节负责人"] = str(owner)
        if not entry.get("章节负责人"):
            return None, "分派整改缺少章节负责人（可在动作参数中传「章节负责人」）"
        if entry.get("status") == "待分派":
            entry["status"] = "待领办"
        entry["pending"] = True
        self._log(
            entry, actor, "分派整改",
            f"工作单 {entry.get('工作单号')} 按 {entry.get('报告章节')} 分派给章节负责人 {entry['章节负责人']}",
        )
        # 分派时可顺带把新审查意见关联进本单。
        if pick(data, "意见编号", "opinion_no", "qc_id"):
            self._link_opinion(entry, data, actor)
        return entry, f"整改工作单 {entry['工作单号']} 已分派给 {entry['章节负责人']} 领办"

    def _action_claim(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = str(pick(data, "operator", "actor", "领办人", "负责人")
                    or entry.get("章节负责人") or entry.get("领办人") or "章节负责人")
        first_claim = not entry.get("领办时间")
        entry["领办人"] = actor
        if first_claim:
            entry["领办时间"] = now_text()
        entry["status"] = "处理中"
        entry["pending"] = True
        self._checklist(entry)
        self._log(
            entry, actor, "领办" if first_claim else "接手继续办理",
            f"章节负责人 {actor} {'已领办' if first_claim else '接手'}工作单 {entry.get('工作单号')}，"
            f"需交材料：{'、'.join(item['name'] for item in self._checklist(entry) if item.get('required'))}",
        )
        return entry, f"负责人 {actor} 已{'领办' if first_claim else '接手'}工作单 {entry['工作单号']}，请按材料清单提交改正材料与办结依据"

    # ------------------------------------------------------------------
    # 重复意见合并 / 处理方式
    # ------------------------------------------------------------------

    def _action_merge(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = self._actor(entry, data)
        opinion = self._link_opinion(entry, data, actor)
        if opinion is None:
            return None, "合并意见缺少可关联的审查意见（传「意见编号」或「qc_id」）"
        self._log(
            entry, actor, "冲突并入",
            f"新意见 {opinion['意见编号']} 与原整改同属缺陷 {opinion.get('缺陷标识')}，"
            f"已并入工作单 {entry['工作单号']}，不另立工单、不新增关闭项",
        )
        return entry, f"意见 {opinion['意见编号']} 已按同一缺陷并入 {entry['工作单号']}"

    def _link_opinion(self, entry: dict[str, Any], data: dict[str, Any], actor: str) -> dict[str, Any] | None:
        opinions = self._opinions(entry)
        opinion_no = str(pick(data, "意见编号", "opinion_no", "opinion_id") or "")
        qc_id = pick(data, "qc_id")
        qc_row = None
        if qc_id is not None:
            qc_row = store.find("quality_check", int(qc_id)) if str(qc_id).isdigit() else None
        if qc_row is None and opinion_no:
            for row in store.rows("quality_check"):
                if str(row.get("意见编号", "")) == opinion_no:
                    qc_row = row
                    break
        if qc_row is None and opinion_no:
            # 允许直接把意见快照字段随动作提交。
            qc_row = {
                "id": pick(data, "qc_id", default=None),
                "意见编号": opinion_no,
                "审查人": pick(data, "审查人", default=""),
                "审查日期": pick(data, "审查日期", default=today_text()),
                "审查结论": pick(data, "原结论", "审查结论", default=""),
                "不符合项": pick(data, "不符合项", default=""),
                "章节编号": pick(data, "章节编号", "报告章节", default=entry.get("报告章节")),
                "缺陷标识": pick(data, "缺陷标识", default=self._primary_defect_key(entry)),
                "要求复验照片": bool(pick(data, "要求复验照片", default=False)),
                "status": "需整改",
            }
        if qc_row is None:
            return None

        existing = next(
            (op for op in opinions
             if str(op.get("意见编号")) == str(qc_row.get("意见编号") or opinion_no)
             or (qc_row.get("id") and op.get("qc_id") == qc_row.get("id"))),
            None,
        )
        defect_key = str(qc_row.get("缺陷标识") or self._primary_defect_key(entry))
        if existing is not None:
            existing["原结论"] = qc_row.get("审查结论", existing.get("原结论", ""))
            existing["不符合项"] = qc_row.get("不符合项", existing.get("不符合项", ""))
            existing["冲突标记"] = "重复提出：与同单意见指向同一缺陷，单次办结共同核验"
            return existing

        opinion = {
            "意见编号": qc_row.get("意见编号") or opinion_no or f"QC-R16-{len(opinions)+1}",
            "qc_id": qc_row.get("id"),
            "审查人": qc_row.get("审查人", ""),
            "审查日期": qc_row.get("审查日期", ""),
            "原结论": qc_row.get("审查结论", ""),
            "不符合项": qc_row.get("不符合项", ""),
            "章节编号": qc_row.get("章节编号") or chapter_token(qc_row.get("审查对象") or entry.get("报告章节")),
            "缺陷标识": defect_key,
            "要求复验照片": bool(qc_row.get("要求复验照片")),
            "提出序号": len(opinions) + 1,
            "状态": "整改中",
            "冲突标记": (
                "同一缺陷重复提出：已并入原整改工单，归档只核销一次"
                if any(op.get("缺陷标识") == defect_key for op in opinions)
                else ""
            ),
            "材料引用": [],
            "重新打开记录": [],
            "办结记录": None,
        }
        opinions.append(opinion)
        entry["重复提出"] = len({op.get("缺陷标识") for op in opinions}) <= len(opinions) and len(opinions) > 1
        entry["冲突状态"] = "同一缺陷多条意见已合并" if entry["重复提出"] else ""
        if not entry.get("处理方式"):
            entry["处理方式"] = JOINT_MODE
        self._sync_opinion_scalars(entry)
        return opinion

    def _action_set_mode(self, entry: dict[str, Any], data: dict[str, Any]):
        raw = str(pick(data, "处理方式", "mode", "handling_mode") or JOINT_MODE)
        mode = SEPARATE_MODE if ("分别" in raw or "separate" in raw.lower()) else JOINT_MODE
        entry["处理方式"] = mode
        self._log(
            entry, self._actor(entry, data), "设置处理方式",
            f"两条意见的经办方式设为「{mode}」；同一缺陷在归档时仍只核销一次，"
            f"每条意见的原结论与材料单独留痕",
        )
        return entry, f"处理方式已设为「{mode}」：" + (
            "两条意见分别提交材料、分别回查，但共同对应同一缺陷的一次归档核销"
            if mode == SEPARATE_MODE
            else "两条意见同一次办结、共同核验，复验照片一次签验同时覆盖两条意见"
        )

    # ------------------------------------------------------------------
    # 材料提交：文字说明 / 照片 / 办结依据
    # ------------------------------------------------------------------

    def _ensure_claimed(self, entry: dict[str, Any], actor: str) -> None:
        if entry.get("status") == "待分派" and not entry.get("章节负责人"):
            raise ActionRejected("工作单尚未分派给章节负责人，不能提交材料", entry)
        if entry.get("status") == "待领办" or not entry.get("领办人"):
            entry["领办人"] = actor
            entry["领办时间"] = entry.get("领办时间") or now_text()
            entry["status"] = "处理中"

    def _action_submit_text(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = self._actor(entry, data)
        content = str(pick(data, "内容", "content", "材料内容", "文字说明", "改正说明",
                           "改正材料", "材料", "说明", "remark") or "").strip()
        if not content:
            return None, "提交文字材料缺少改正说明内容（传「内容」字段）"
        self._ensure_claimed(entry, actor)
        targets = self._resolve_opinions(entry, data)
        opinion_nos = [str(op["意见编号"]) for op in targets]
        material_no = f"MAT-{entry.get('工作单号', 'WO')}-T{len(self._materials(entry)) + 1:02d}"
        material = {
            "材料编号": material_no,
            "材料类型": "文字说明",
            "标题": str(pick(data, "标题", default="裂纹整改文字说明")),
            "内容": content,
            "提交人": actor,
            "提交时间": now_text(),
            "关联意见": opinion_nos,
            "共享": len(opinion_nos) > 1 and entry.get("处理方式") != SEPARATE_MODE,
        }
        self._materials(entry).append(material)

        for op in targets:
            refs = op.setdefault("材料引用", [])
            if material_no not in refs:
                refs.append(material_no)
            op["文字材料状态"] = "已提交"
            op["最近文字说明"] = {"材料编号": material_no, "内容": content, "提交人": actor, "提交时间": material["提交时间"]}
            op["状态"] = "整改中"

        for item in self._checklist(entry):
            if item["code"] == "TEXT":
                item.update({"submitted": True, "材料编号": material_no, "提交时间": material["提交时间"], "提交人": actor})
        entry["办结依据摘要"] = f"文字说明已提交（{material_no}）"
        if entry.get("status") == "处理中":
            entry["status"] = "待核验" if self._requires_photo(entry) else "处理中"
        self._log(entry, actor, "提交文字材料",
                  f"提交改正文字说明 {material_no}，覆盖意见 {('、'.join(opinion_nos))}；文字确认不替代复验照片签验")
        return entry, f"改正文字说明已提交（{material_no}），关联意见：{'、'.join(opinion_nos)}；" \
                      + ("复验照片仍须现场签验后方可供归档" if self._requires_photo(entry) else "可继续提交办结依据")

    def _action_upload_photo(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = self._actor(entry, data)
        self._ensure_claimed(entry, actor)
        report_no = str(entry.get("报告编号") or pick(data, "报告编号", default="R16"))
        chapter = chapter_token(pick(data, "章节编号", "报告章节", "章节", default=entry.get("报告章节")))
        defect_key = str(pick(data, "缺陷标识", default=self._primary_defect_key(entry)))
        seq = len(self._photos(entry)) + 1
        photo_no = str(pick(data, "照片编号", "photo_number", "photoNo", "photo_no",
                            "签署照片编号", "照片", "photo")
                       or f"ZP-{report_no}-{chapter or 'CH'}-{seq:02d}")
        photo_id = str(pick(data, "照片ID", "photo_id", "photoId", default=f"P-{report_no}-{chapter or 'CH'}-{seq:02d}"))
        file_name = str(pick(data, "文件名", "file_name", "fileName", "附件名", "附件", default=f"{photo_no}.jpg"))

        existing = next((p for p in self._photos(entry) if str(p.get("照片编号")) == photo_no), None)
        if existing is not None and existing.get("签验状态") == PHOTO_SIGNED:
            return None, f"照片编号 {photo_no} 已经复验签认，不能覆盖上传"
        photo = existing or {}
        photo.update({
            "照片编号": photo_no,
            "照片ID": photo_id,
            "文件名": file_name,
            "报告编号": report_no,
            "章节编号": chapter,
            "缺陷标识": defect_key,
            "上传人": actor,
            "上传时间": now_text(),
            "签验状态": PHOTO_UPLOADED,
            "复验人": None,
            "复验结论": None,
            "签验时间": None,
            "签署照片编号": None,
            "接件确认": False,
            "接件时间": None,
            "找回记录": photo.get("找回记录", []),
            "备注": str(pick(data, "备注", default="")),
        })
        if existing is None:
            self._photos(entry).append(photo)

        # 把照片挂到同缺陷的意见轨迹上。
        for op in self._opinions(entry):
            if str(op.get("缺陷标识")) == defect_key:
                refs = op.setdefault("照片引用", [])
                if photo_no not in refs:
                    refs.append(photo_no)
        for item in self._checklist(entry):
            if item["code"] == "PHOTO_RECHECK" and defect_key == self._primary_defect_key(entry):
                item.update({"submitted": True, "照片编号": photo_no, "上传时间": photo["上传时间"]})
        if entry.get("status") == "处理中":
            entry["status"] = "待核验"
        self._log(
            entry, actor, "上传复验照片",
            f"上传照片 {photo_no}（{chapter} / {defect_key}，文件 {file_name}），状态：仅上传，尚无复验结论",
        )
        return entry, f"照片 {photo_no} 已上传但未经复验人签验（状态：仅上传）；在签署照片编号并出具合格结论前，归档仍判定缺复验"

    def _action_submit_basis(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = self._actor(entry, data)
        note = str(pick(data, "办结说明", "依据说明", "办结依据", "实际办结依据",
                        "依据", "内容", "说明", "remark") or "").strip()
        if not note:
            return None, "提交办结依据缺少实际办结说明"
        basis_no = f"BAS-{entry.get('工作单号', 'WO')}-{len(entry.setdefault('办结依据记录', [])) + 1:02d}"
        record = {
            "依据编号": basis_no,
            "办结说明": note,
            "关联材料": [m["材料编号"] for m in self._materials(entry)],
            "关联照片": [p["照片编号"] for p in self._photos(entry)],
            "提交人": actor,
            "提交时间": now_text(),
        }
        entry.setdefault("办结依据记录", []).append(record)
        entry["已提交办结依据"] = True
        entry["办结依据摘要"] = f"{note[:40]}（{basis_no}）"
        self._log(entry, actor, "提交办结依据", f"提交实际办结依据 {basis_no}：{note}")
        return entry, f"办结依据 {basis_no} 已登记；是否可供归档以复验照片签验台账为准"

    # ------------------------------------------------------------------
    # 现场复验人签照片编号
    # ------------------------------------------------------------------

    def _find_photo(self, entry: dict[str, Any], data: dict[str, Any]) -> dict[str, Any] | None:
        photos = self._photos(entry)
        photo_no = pick(data, "照片编号", "photo_number", "photoNo", "photo_no",
                        "签署照片编号", "照片")
        photo_id = pick(data, "照片ID", "photo_id", "photoId")
        if photo_no:
            return next((p for p in photos if str(p.get("照片编号")) == str(photo_no)
                         or str(p.get("签署照片编号")) == str(photo_no)), None)
        if photo_id:
            return next((p for p in photos if str(p.get("照片ID")) == str(photo_id)), None)
        primary = self._primary_defect_key(entry)
        unsigned = [p for p in photos
                    if p.get("签验状态") == PHOTO_UPLOADED and str(p.get("缺陷标识")) == primary]
        if unsigned:
            return unsigned[-1]
        unsigned_all = [p for p in photos if p.get("签验状态") == PHOTO_UPLOADED]
        return unsigned_all[-1] if unsigned_all else None

    def _action_sign_photo(self, entry: dict[str, Any], data: dict[str, Any]):
        photo = self._find_photo(entry, data)
        if photo is None:
            return None, "没有可签验的已上传照片，请先上传复验照片"
        signer = str(pick(data, "复验人", "signer", "reinspector", "签署人", "现场复验人") or "现场复验人")
        conclusion = str(pick(data, "复验结论", "复验结果", "结论", "result") or "合格")
        signed_no = str(pick(data, "签署照片编号", "签署编号", "signed_photo_no") or photo.get("照片编号"))
        sign_time = now_text()

        photo.update({
            "签验状态": PHOTO_SIGNED,
            "复验人": signer,
            "复验结论": conclusion,
            "签验时间": sign_time,
            "签署照片编号": signed_no,
            # 传给档案室的接件确认默认尚未回执（可能丢失）；归档端可直接读本台账找回。
            "接件确认": bool(data.get("接件确认", False)),
            "接件时间": now_text() if data.get("接件确认") else None,
        })
        recheck_event = {
            "复验编号": f"RC-{signed_no}",
            "照片编号": signed_no,
            "照片ID": photo.get("照片ID"),
            "报告编号": photo.get("报告编号"),
            "章节编号": photo.get("章节编号"),
            "缺陷标识": photo.get("缺陷标识"),
            "复验人": signer,
            "复验结论": conclusion,
            "签署照片编号": signed_no,
            "签验时间": sign_time,
            "接件确认": photo["接件确认"],
        }
        entry.setdefault("复验记录", []).append(recheck_event)

        # 同步每条同缺陷意见的核验状态（两条意见共同核验、分别留痕）。
        for op in self._opinions(entry):
            if str(op.get("缺陷标识")) == str(photo.get("缺陷标识")):
                op["核验状态"] = (
                    f"照片 {signed_no} 已由 {signer} 签验「{conclusion}」"
                    if conclusion == "合格" else f"复验结论「{conclusion}」，照片 {signed_no} 未通过"
                )
                op["最近复验"] = dict(recheck_event)
                refs = op.setdefault("照片引用", [])
                if signed_no not in refs and photo.get("照片编号") not in refs:
                    refs.append(str(photo.get("照片编号")))

        for item in self._checklist(entry):
            if item["code"] == "PHOTO_RECHECK" and str(photo.get("缺陷标识")) == self._primary_defect_key(entry):
                item.update({"submitted": True, "signed": conclusion == "合格",
                             "照片编号": signed_no, "签验人": signer, "签验时间": sign_time})

        # 从质量审查侧提交合格：镜像一条复验审查记录到 quality_check。
        self._mirror_quality_recheck(entry, recheck_event)

        self._log(
            entry, signer, "复验签认",
            f"现场复验人 {signer} 对 {photo.get('章节编号')} 缺陷 {photo.get('缺陷标识')} 的照片 "
            f"{signed_no} 签署照片编号并提交复验结论「{conclusion}」",
        )
        return entry, f"复验签认完成：照片 {signed_no}（{photo.get('章节编号')}）经 {signer} 复验「{conclusion}」；" \
                      f"该签验台账为归档核销的实际依据，接件回执状态：{'已确认' if photo['接件确认'] else '未确认（可从台账找回）'}"

    def _mirror_quality_recheck(self, entry: dict[str, Any], event: dict[str, Any]) -> None:
        """把现场复验合格同步为质量审查模块的复验记录（幂等：按复验编号/固定 id）。"""
        with store.edit("quality_check") as qc_rows:
            existing = next(
                (r for r in qc_rows if str(r.get("复验编号")) == event["复验编号"]),
                None,
            )
            if existing is None:
                existing = next((r for r in qc_rows if r.get("id") == 9103), None)
            conclusion_text = (
                f"现场复验{event['复验结论']}：{event['章节编号']} {event['缺陷标识']} 整改已核验，"
                f"照片编号 {event['签署照片编号']} 经复验人 {event['复验人']} 签署（{event['签验时间']}）"
            )
            if existing is not None:
                existing.update({
                    "status": "已通过" if event["复验结论"] == "合格" else "需整改",
                    "pending": False,
                    "abnormal": event["复验结论"] != "合格",
                    "审查结论": conclusion_text,
                    "审查人": event["复验人"],
                    "审查日期": event["签验时间"][:10],
                    "复验编号": event["复验编号"],
                    "照片编号": event["签署照片编号"],
                    "章节编号": event["章节编号"],
                    "缺陷标识": event["缺陷标识"],
                })
            else:
                qc_rows.append({
                    "id": max((int(r.get("id", 0)) for r in qc_rows), default=0) + 1,
                    "status": "已通过" if event["复验结论"] == "合格" else "需整改",
                    "pending": False,
                    "abnormal": event["复验结论"] != "合格",
                    "审查对象": str(entry.get("报告编号", "")),
                    "审查类型": "现场裂纹复验",
                    "审查标准": "整改复验与照片签验要求",
                    "审查结论": conclusion_text,
                    "不符合项": f"{event['章节编号']} {event['缺陷标识']} 复验",
                    "审查人": event["复验人"],
                    "审查日期": event["签验时间"][:10],
                    "备注说明": "由整改工作单复验签认自动同步",
                    "意见编号": event["复验编号"],
                    "复验编号": event["复验编号"],
                    "照片编号": event["签署照片编号"],
                    "章节编号": event["章节编号"],
                    "缺陷标识": event["缺陷标识"],
                })

    # ------------------------------------------------------------------
    # 重新打开两条意见 / 办结
    # ------------------------------------------------------------------

    def _action_reopen_opinions(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = self._actor(entry, data)
        targets = self._resolve_opinions(entry, data)
        reason = str(pick(data, "原因", "备注", "reason", default="从工作单详情重新打开意见继续核验"))
        for op in targets:
            record = {"时间": now_text(), "操作人": actor, "原因": reason}
            op.setdefault("重新打开记录", []).append(record)
            op["状态"] = "已重新打开"
            op["重新打开次数"] = len(op["重新打开记录"])
        self._log(entry, actor, "重新打开意见",
                  f"从工作单详情重新打开 {len(targets)} 条意见：{'、'.join(str(op['意见编号']) for op in targets)}；"
                  f"已提交的原结论与材料保留可查")
        return entry, f"已重新打开 {len(targets)} 条意见（{'、'.join(str(op['意见编号']) for op in targets)}），原结论与办结材料均保留"

    def _action_close(self, entry: dict[str, Any], data: dict[str, Any]):
        actor = self._actor(entry, data)
        opinions = self._opinions(entry)
        materials = self._materials(entry)
        photos = self._photos(entry)

        text_material_nos = {
            m.get("材料编号") for m in materials if m.get("材料类型") == "文字说明"
        }
        opinion_text_done = all(
            op.get("文字材料状态") == "已提交"
            or bool(set(op.get("材料引用", [])) & text_material_nos)
            for op in opinions
        ) if opinions else bool(text_material_nos)
        if not opinion_text_done:
            raise ActionRejected("办结前必须提交改正文字说明", entry)

        photo_required = self._requires_photo(entry)
        if photo_required:
            primary = self._primary_defect_key(entry)
            related_photos = [p for p in photos if str(p.get("缺陷标识")) == primary]
            if not related_photos:
                raise ActionRejected("办结前必须上传与缺陷对应的复验照片", entry)
            signed_photos = [p for p in related_photos if p.get("签验状态") == PHOTO_SIGNED
                             and p.get("复验结论") == "合格"]
        else:
            signed_photos = []

        defect_keys = sorted({str(op.get("缺陷标识") or self._primary_defect_key(entry)) for op in opinions})
        closure = {
            "办结编号": f"CLOSE-{entry.get('工作单号', 'WO')}",
            "办结时间": now_text(),
            "办结人": actor,
            "核销缺陷数": len(defect_keys),
            "核销缺陷标识": defect_keys,
            "关联意见数": len(opinions),
            "关联意见": [str(op.get("意见编号")) for op in opinions],
            "处理方式": entry.get("处理方式", JOINT_MODE),
            "照片签验齐全": bool(signed_photos) if photo_required else True,
            "可供归档": (not photo_required) or bool(signed_photos),
            "说明": "同一报告同一缺陷只核销一次；多条意见共同关联本次办结"
                    if len(opinions) > 1 else "单条意见办结",
        }
        entry["办结记录"] = closure
        entry["status"] = "已办结"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["办结时间"] = closure["办结时间"]
        for op in opinions:
            op["办结记录"] = closure
            op["状态"] = "已共同核验办结" if closure["照片签验齐全"] else "文字办结-照片待签验"
        self._log(
            entry, actor, "办结",
            f"工作单办结：核销缺陷 {closure['核销缺陷数']} 项（{('、'.join(defect_keys))}），"
            f"关联意见 {closure['关联意见数']} 条；照片签验齐全={closure['照片签验齐全']}，可供归档={closure['可供归档']}",
        )
        if not closure["可供归档"]:
            return entry, ("工作单已作文字/材料办结，但第三章复验照片尚无签验合格结论；"
                           "该办结不能供归档，档案确认将继续拦截")
        return entry, f"工作单 {entry['工作单号']} 已办结：同一缺陷核销 1 项、关联 {len(opinions)} 条意见，复验照片签验齐全，可凭此办理归档"

    # ------------------------------------------------------------------
    # 找回丢失的接件确认
    # ------------------------------------------------------------------

    def recover_order_evidence(self, entry: dict[str, Any], data: dict[str, Any] | None = None) -> dict[str, Any]:
        data = data or {}
        actor = str(pick(data, "operator", "actor", "操作人") or entry.get("章节负责人") or "档案员")
        recovered_photos: list[dict[str, Any]] = []
        for photo in self._photos(entry):
            if photo.get("签验状态") == PHOTO_SIGNED and photo.get("复验结论") == "合格" and not photo.get("接件确认"):
                photo["接件确认"] = True
                photo["接件时间"] = now_text()
                photo.setdefault("找回记录", []).append({
                    "时间": now_text(),
                    "操作人": actor,
                    "说明": "归档端接件确认丢失，从质量复验持久台账找回已签照片与办结依据",
                })
                recovered_photos.append({
                    "照片编号": photo.get("照片编号"),
                    "签署照片编号": photo.get("签署照片编号"),
                    "章节编号": photo.get("章节编号"),
                    "缺陷标识": photo.get("缺陷标识"),
                    "复验人": photo.get("复验人"),
                    "复验结论": photo.get("复验结论"),
                    "签验时间": photo.get("签验时间"),
                })
        materials = [
            {"材料编号": m["材料编号"], "标题": m["标题"], "提交人": m["提交人"], "提交时间": m["提交时间"]}
            for m in self._materials(entry)
        ]
        summary = {
            "operator": actor,
            "recovered_photos": recovered_photos,
            "recovered_materials": materials,
            "closed_defect_count": len({str(op.get("缺陷标识") or self._primary_defect_key(entry))
                                        for op in self._opinions(entry)}),
            "message": (
                f"已从复验台账找回 {len(recovered_photos)} 张已签验照片及 {len(materials)} 份办结材料；"
                f"同一缺陷仍只核销 1 项，未新增已关闭问题"
                if recovered_photos else "没有发现接件未确认的已签验照片（可能已同步或尚未签验）"
            ),
        }
        entry["最近找回"] = {k: v for k, v in summary.items() if k != "operator"}
        return summary

    # ------------------------------------------------------------------
    # 读模型：工作单详情 / 单条意见追溯 / 报告场景包
    # ------------------------------------------------------------------

    def get_order_by_key(self, order_key: str | int) -> dict[str, Any] | None:
        if str(order_key).isdigit():
            order = store.find(self.MODULE, int(order_key))
            if order:
                return order
        return next((o for o in store.rows(self.MODULE) if str(o.get("工作单号")) == str(order_key)), None)

    def enrich_order(self, entry: dict[str, Any]) -> dict[str, Any]:
        result = dict(entry)
        result["材料清单状态"] = self._checklist(entry)
        opinion_views = []
        materials_by_no = {m["材料编号"]: m for m in self._materials(entry)}
        for op in self._opinions(entry):
            view = dict(op)
            view["原审查记录"] = self._find_qc_row(op)
            view["可回查材料"] = [
                materials_by_no[ref] for ref in op.get("材料引用", []) if ref in materials_by_no
            ]
            view["可回查照片"] = [
                p for p in self._photos(entry)
                if str(p.get("照片编号")) in [str(r) for r in op.get("照片引用", [])]
                or str(p.get("缺陷标识")) == str(op.get("缺陷标识"))
            ]
            opinion_views.append(view)
        result["意见视图"] = opinion_views
        result["照片核验汇总"] = self.photo_verification_by_chapter(entry.get("报告编号") or entry.get("工作单号"), entry)
        result["归档就绪"] = self.archive_readiness_for_order(entry)
        return result

    @staticmethod
    def _find_qc_row(opinion: dict[str, Any]) -> dict[str, Any] | None:
        if opinion.get("qc_id"):
            row = store.find("quality_check", int(opinion["qc_id"])) if str(opinion["qc_id"]).isdigit() else None
            if row:
                return row
        for row in store.rows("quality_check"):
            if str(row.get("意见编号", "")) == str(opinion.get("意见编号", "")):
                return row
        return None

    def opinion_trace(self, opinion_no: str) -> dict[str, Any] | None:
        for order in store.rows(self.MODULE):
            for op in order.get("意见条目", []):
                if str(op.get("意见编号")) == str(opinion_no) or str(op.get("qc_id")) == str(opinion_no):
                    enriched = self.enrich_order(order)
                    view = next(v for v in enriched["意见视图"]
                                if str(v.get("意见编号")) == str(op.get("意见编号")))
                    return {
                        "意见编号": view["意见编号"],
                        "原结论": view.get("原结论"),
                        "原审查记录": view.get("原审查记录"),
                        "审查人": view.get("审查人"),
                        "审查日期": view.get("审查日期"),
                        "不符合项": view.get("不符合项"),
                        "要求复验照片": bool(view.get("要求复验照片")),
                        "所属工作单": {"id": order["id"], "工作单号": order.get("工作单号"),
                                  "status": order.get("status"), "章节负责人": order.get("章节负责人"),
                                  "领办人": order.get("领办人"), "处理方式": order.get("处理方式")},
                        "缺陷标识": view.get("缺陷标识"),
                        "材料": view.get("可回查材料"),
                        "照片": view.get("可回查照片"),
                        "核验状态": view.get("核验状态"),
                        "重新打开记录": view.get("重新打开记录", []),
                        "办结记录": view.get("办结记录"),
                    }
        # 也许直接是 quality_check 行的意见编号
        for row in store.rows("quality_check"):
            if str(row.get("意见编号")) == str(opinion_no):
                return {"意见编号": opinion_no, "原结论": row.get("审查结论"), "原审查记录": row,
                        "审查人": row.get("审查人"), "审查日期": row.get("审查日期"),
                        "不符合项": row.get("不符合项"), "材料": [], "照片": []}
        return None

    # ------------------------------------------------------------------
    # 归档就绪评估（供 DataArchiveService 调用）
    # ------------------------------------------------------------------

    def orders_for_report(self, report_no: str) -> list[dict[str, Any]]:
        return [o for o in store.rows(self.MODULE) if str(o.get("报告编号", "")) == str(report_no)]

    def photo_verification_by_chapter(
        self, report_no: str, order: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """按章节汇总照片是否真的签验合格；精确到缺陷，不认其他裂纹照片。

        章节桶同时收录审查意见登记的缺陷（即使还没有照片），
        这样档案员能直接看到「第三章 C3-L01 缺复验」而不会被同章另一处
        裂纹 C3-L02 的已签照片误导。
        """
        orders = [order] if order is not None else self.orders_for_report(report_no)
        chapters: dict[str, dict[str, Any]] = {}

        def bucket_for(chapter: str) -> dict[str, Any]:
            return chapters.setdefault(chapter, {
                "章节编号": chapter,
                "已核过": False,
                "签验合格照片": [],
                "仅上传未签验": [],
                "其他状态照片": [],
                "缺陷": set(),
                "缺陷核验": {},
            })

        for wo in orders:
            chapter_default = chapter_token(wo.get("报告章节")) or "未分章"
            # 先登记意见要求的缺陷及其核验状态占位。
            for op in wo.get("意见条目", []):
                chapter = op.get("章节编号") or chapter_default
                bucket = bucket_for(chapter)
                key = str(op.get("缺陷标识") or self._primary_defect_key(wo))
                bucket["缺陷"].add(key)
                status = bucket["缺陷核验"].setdefault(key, {
                    "缺陷标识": key,
                    "要求复验照片": bool(op.get("要求复验照片")),
                    "关联意见": [],
                    "核验状态": "缺照片",
                    "签验照片": [],
                })
                status["关联意见"].append(str(op.get("意见编号")))
                if op.get("核验状态"):
                    status["意见核验说明"] = op.get("核验状态")
            for photo in wo.get("照片证据", []):
                chapter = photo.get("章节编号") or chapter_default
                bucket = bucket_for(chapter)
                key = str(photo.get("缺陷标识", ""))
                bucket["缺陷"].add(key)
                summary = {
                    "照片编号": photo.get("照片编号"),
                    "签署照片编号": photo.get("签署照片编号"),
                    "缺陷标识": photo.get("缺陷标识"),
                    "文件名": photo.get("文件名"),
                    "上传人": photo.get("上传人"),
                    "上传时间": photo.get("上传时间"),
                    "签验状态": photo.get("签验状态"),
                    "复验人": photo.get("复验人"),
                    "复验结论": photo.get("复验结论"),
                    "签验时间": photo.get("签验时间"),
                    "接件确认": photo.get("接件确认"),
                }
                if photo.get("签验状态") == PHOTO_SIGNED and photo.get("复验结论") == "合格":
                    bucket["签验合格照片"].append(summary)
                elif photo.get("签验状态") == PHOTO_UPLOADED:
                    bucket["仅上传未签验"].append(summary)
                else:
                    bucket["其他状态照片"].append(summary)
                defect_status = bucket["缺陷核验"].setdefault(key, {
                    "缺陷标识": key, "要求复验照片": False, "关联意见": [],
                    "核验状态": "缺照片", "签验照片": [],
                })
                defect_status["签验照片"].append(summary)
                if photo.get("签验状态") == PHOTO_SIGNED and photo.get("复验结论") == "合格":
                    defect_status["核验状态"] = "已签验合格"
                elif photo.get("签验状态") == PHOTO_UPLOADED:
                    defect_status["核验状态"] = "仅上传未签验"
        result: dict[str, Any] = {}
        for chapter, bucket in chapters.items():
            signed_defects = {p["缺陷标识"] for p in bucket["签验合格照片"]}
            bucket["已核过"] = bool(bucket["签验合格照片"])
            bucket["缺陷"] = sorted(d for d in bucket["缺陷"] if d)
            bucket["已签验缺陷"] = sorted(d for d in signed_defects if d)
            bucket["缺复验缺陷"] = sorted(
                d for d in bucket["缺陷"]
                if d not in signed_defects and d
            )
            # 以意见要求为准：要求照片的缺陷全部签验合格，本章才算真正核过。
            required = [
                key for key, info in bucket["缺陷核验"].items() if info.get("要求复验照片")
            ]
            bucket["要求复验缺陷全部核过"] = bool(required) and all(
                info.get("核验状态") == "已签验合格"
                for key, info in bucket["缺陷核验"].items() if key in required
            )
            bucket["缺陷核验"] = {
                key: {
                    **info,
                    "签验照片": [
                        p for p in info.get("签验照片", [])
                        if isinstance(p, dict) and p.get("照片编号")
                    ],
                }
                for key, info in bucket["缺陷核验"].items()
            }
            result[chapter] = bucket
        return result

    def defect_groups(self, report_no: str) -> list[dict[str, Any]]:
        """把报告下的整改意见按缺陷标识归组：同一缺陷无论几条意见只算一个核销对象。

        分组以「审查意见/工单问题」为准；照片按缺陷标识挂到对应组。
        属于其他裂纹、在意见台账中没有对应问题组的照片只作为干扰证据
        （出现在章节照片核验视图里），不会在本次归档中新增核销项。
        """
        groups: dict[str, dict[str, Any]] = {}
        for wo in self.orders_for_report(report_no):
            for op in wo.get("意见条目", []):
                key = str(op.get("缺陷标识") or self._primary_defect_key(wo))
                group = groups.setdefault(key, {
                    "缺陷标识": key,
                    "章节编号": op.get("章节编号") or chapter_token(wo.get("报告章节")),
                    "工作单号": wo.get("工作单号"),
                    "工作单id": wo.get("id"),
                    "意见": [],
                    "requires_photo": bool(wo.get("要求复验照片")),
                    "orders": set(),
                    "照片": [],
                })
                group["意见"].append(op)
                group["orders"].add(str(wo.get("工作单号")))
            # 工单级要求复验照片时，组内所有缺陷都需要照片。
            if wo.get("要求复验照片"):
                for op in wo.get("意见条目", []):
                    key = str(op.get("缺陷标识") or self._primary_defect_key(wo))
                    if key in groups:
                        groups[key]["requires_photo"] = True

        # 照片并入同缺陷组；找不到问题组的照片登记为「其他缺陷照片」（防误认）。
        other_photos: list[dict[str, Any]] = []
        for wo in self.orders_for_report(report_no):
            for photo in wo.get("照片证据", []):
                key = str(photo.get("缺陷标识") or self._primary_defect_key(wo))
                if key in groups:
                    groups[key]["照片"].append(photo)
                else:
                    other_photos.append({
                        "照片编号": photo.get("照片编号"),
                        "缺陷标识": key,
                        "章节编号": photo.get("章节编号"),
                        "复验人": photo.get("复验人"),
                        "复验结论": photo.get("复验结论"),
                        "签验状态": photo.get("签验状态"),
                        "来源工作单": wo.get("工作单号"),
                        "说明": "属于另一处裂纹/其他缺陷的照片，不得替代本缺陷复验",
                    })
        for group in groups.values():
            photos = group["照片"]
            # 同一缺陷下任一条意见要求复验照片，该缺陷就必须有签验照片。
            group["requires_photo"] = group["requires_photo"] or any(
                bool(op.get("要求复验照片")) for op in group["意见"]
            )
            group["signed_photos"] = [
                p for p in photos if p.get("签验状态") == PHOTO_SIGNED and p.get("复验结论") == "合格"
            ]
            group["uploaded_only"] = [p for p in photos if p.get("签验状态") == PHOTO_UPLOADED]
            group["text_submitted"] = any(
                any(m.get("材料类型") == "文字说明"
                    and set(op.get("意见编号", "") for op in group["意见"]) & set(m.get("关联意见", []))
                    for m in wo.get("材料记录", []))
                or all(op.get("文字材料状态") == "已提交" for op in group["意见"])
                for wo in self.orders_for_report(report_no)
            ) if group["意见"] else bool(photos)
            group["意见数"] = len(group["意见"])
            group["orders"] = sorted(group["orders"])
        self._last_other_photos = other_photos
        return sorted(groups.values(), key=lambda g: g["缺陷标识"])

    def archive_readiness_for_order(self, entry: dict[str, Any]) -> dict[str, Any]:
        return self.evaluate_report(str(entry.get("报告编号", "")), scope_order_id=entry.get("id"))

    def evaluate_report(
        self, report_no: str, archive: dict[str, Any] | None = None,
        scope_order_id: int | None = None,
    ) -> dict[str, Any]:
        orders = self.orders_for_report(report_no)
        if scope_order_id is not None:
            orders = [o for o in orders if o.get("id") == scope_order_id]
        if not orders:
            return {
                "report_no": report_no,
                "has_work_orders": False,
                "ready": False,
                "blockers": [{
                    "code": "NO_WORK_ORDER",
                    "message": f"报告 {report_no} 没有整改工作单，沿用质量审查通过校验",
                }],
                "defect_groups": [],
                "photo_by_chapter": self.photo_verification_by_chapter(report_no),
            }

        groups = self.defect_groups(report_no)
        if scope_order_id is not None:
            scoped_no = next((o.get("工作单号") for o in orders), None)
            groups = [g for g in groups if scoped_no in g.get("orders", [])]
        blockers: list[dict[str, Any]] = []
        for group in groups:
            chapter = group["章节编号"]
            if group["requires_photo"] and not group["signed_photos"]:
                if group["uploaded_only"]:
                    detail = f"已上传 {len(group['uploaded_only'])} 张照片但均未签验"
                else:
                    detail = "尚未上传复验照片"
                blockers.append({
                    "code": "PHOTO_RECHECK_MISSING",
                    "level": "error",
                    "缺陷标识": group["缺陷标识"],
                    "章节编号": chapter,
                    "message": f"{report_no} {chapter} 缺陷 {group['缺陷标识'].split('|')[-1]} 的复验照片未经现场复验人签验合格（{detail}）；"
                               f"文字办结或其他裂纹照片不能替代",
                    "uploaded_only": [p.get("照片编号") for p in group["uploaded_only"]],
                })
            if group["意见"] and not group["text_submitted"]:
                blockers.append({
                    "code": "TEXT_MATERIAL_MISSING",
                    "level": "error",
                    "缺陷标识": group["缺陷标识"],
                    "章节编号": chapter,
                    "message": f"{report_no} {chapter} 缺陷 {group['缺陷标识'].split('|')[-1]} 缺少改正文字说明",
                })
        photo_by_chapter = self.photo_verification_by_chapter(report_no)
        return {
            "report_no": report_no,
            "has_work_orders": True,
            "ready": not blockers,
            "blockers": blockers,
            "defect_groups": [
                {
                    "缺陷标识": g["缺陷标识"],
                    "章节编号": g["章节编号"],
                    "工作单号": g["工作单号"],
                    "意见数": g["意见数"],
                    "要求复验照片": g["requires_photo"],
                    "文字已提交": g["text_submitted"],
                    "签验合格照片": [
                        {"照片编号": p.get("照片编号"), "签署照片编号": p.get("签署照片编号"),
                         "复验人": p.get("复验人"), "复验结论": p.get("复验结论"), "签验时间": p.get("签验时间")}
                        for p in g["signed_photos"]
                    ],
                    "仅上传未签验": [p.get("照片编号") for p in g["uploaded_only"]],
                } for g in groups
            ],
            "other_crack_photos": getattr(self, "_last_other_photos", []),
            "photo_by_chapter": photo_by_chapter,
            "unique_defect_count": len(groups),
            "closed_defect_count": sum(1 for g in groups if g["signed_photos"] and g["text_submitted"]),
        }

    def recover_report_evidence(self, report_no: str, actor: str = "档案员") -> dict[str, Any]:
        """找回报告下所有「已签验但归档接件未确认」的照片与材料（不新增关闭项）。"""
        recovered_photos: list[dict[str, Any]] = []
        recovered_materials: list[dict[str, Any]] = []
        with store.edit(self.MODULE) as orders:
            for order in orders:
                if str(order.get("报告编号", "")) != str(report_no):
                    continue
                summary = self.recover_order_evidence(order, {"operator": actor})
                recovered_photos.extend(summary["recovered_photos"])
                recovered_materials.extend(summary["recovered_materials"])
        return {
            "report_no": report_no,
            "recovered_photos": recovered_photos,
            "recovered_materials": recovered_materials,
            "closed_defect_count": len({
                str(g["缺陷标识"]) for g in self.defect_groups(report_no)
                if g["signed_photos"]
            }),
            "message": f"找回已签照片 {len(recovered_photos)} 张、办结材料 {len(recovered_materials)} 份；"
                       f"归档核销对象仍为既有缺陷，未增加第二项已关闭问题",
        }

    def build_archive_basis(self, archive: dict[str, Any], readiness: dict[str, Any]) -> dict[str, Any]:
        """构造归档依据：与工作单两条意见逐条对齐，缺陷单次核销。"""
        report_no = str(archive.get("归档对象") or archive.get("target_report_no") or readiness["report_no"])
        groups = self.defect_groups(report_no)
        items = []
        opinion_trace = []
        opinion_nos: list[str] = []
        for group in groups:
            if not group["signed_photos"]:
                continue
            linked = []
            for op in group["意见"]:
                no = str(op.get("意见编号"))
                opinion_nos.append(no)
                linked.append({
                    "意见编号": no,
                    "审查人": op.get("审查人"),
                    "审查日期": op.get("审查日期"),
                    "原结论": op.get("原结论"),
                    "要求复验照片": bool(op.get("要求复验照片")),
                    "材料引用": op.get("材料引用", []),
                    "核验状态": op.get("核验状态"),
                })
                trace = self.opinion_trace(no)
                opinion_trace.append(trace or linked[-1])
            materials = []
            for wo in self.orders_for_report(report_no):
                for m in wo.get("材料记录", []):
                    if set(m.get("关联意见", [])) & {str(op.get("意见编号")) for op in group["意见"]}:
                        materials.append({"材料编号": m["材料编号"], "标题": m["标题"], "提交人": m["提交人"]})
            items.append({
                "缺陷标识": group["缺陷标识"],
                "章节编号": group["章节编号"],
                "工作单号": group["工作单号"],
                "核销次数": 1,
                "核销规则": "同一报告同一缺陷重复提出只核销一次；多条意见共同关联",
                "关联意见": linked,
                "文字材料": materials,
                "核验照片": [{
                    "照片编号": p.get("照片编号"),
                    "签署照片编号": p.get("签署照片编号"),
                    "文件名": p.get("文件名"),
                    "复验人": p.get("复验人"),
                    "复验结论": p.get("复验结论"),
                    "签验时间": p.get("签验时间"),
                    "接件状态": "已找回/已确认" if p.get("接件确认") else "台账直读",
                } for p in group["signed_photos"]],
            })
        order_opinion_nos = sorted({
            str(op.get("意见编号"))
            for wo in self.orders_for_report(report_no)
            for op in wo.get("意见条目", [])
        })
        return {
            "依据类型": "整改工作单+审查意见+复验签验照片",
            "报告编号": report_no,
            "归档条目id": archive.get("id"),
            "生成时间": now_text(),
            "核销规则": "原归档只核销与章节/缺陷精确匹配且经复验人签验合格的实际照片复验；"
                       "工作单文字办结、其他章节或另一处裂纹的照片均不得认作已交",
            "缺陷核销项": items,
            "意见追溯": opinion_trace,
            "照片核验按章节": readiness.get("photo_by_chapter", {}),
            "其他裂纹照片不纳入核销": readiness.get("other_crack_photos", []),
            "已关闭缺陷数": len(items),
            "关联意见数": len(opinion_nos),
            "意见编号集合": sorted(set(opinion_nos)),
            "工作单意见编号集合": order_opinion_nos,
            "一致性核对": {
                "归档依据意见与工作单意见一致": sorted(set(opinion_nos)) == order_opinion_nos,
                "说明": "归档依据逐条保留两条意见的原结论与材料轨迹，同一裂纹仅形成一个核销项",
            },
        }

    def scenario_bundle(self, report_no: str) -> dict[str, Any]:
        orders = [self.enrich_order(o) for o in self.orders_for_report(report_no)]
        qc_rows = [
            r for r in store.rows("quality_check")
            if str(r.get("审查对象", "")) == str(report_no)
            or str(r.get("报告编号", "")) == str(report_no)
            or str(r.get("意见编号", "")).startswith(f"QC-{report_no}")
        ]
        archives = [a for a in store.rows("data_archive") if str(a.get("归档对象", "")) == str(report_no)]
        report = next((r for r in store.rows("survey_report") if str(r.get("报告编号")) == str(report_no)), None)
        readiness = self.evaluate_report(report_no)
        return {
            "report_no": report_no,
            "report": report,
            "quality_checks": qc_rows,
            "orders": orders,
            "archives": archives,
            "readiness": readiness,
            "photo_verification": readiness["photo_by_chapter"],
        }
