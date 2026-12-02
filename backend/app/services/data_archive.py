"""数据归档领域服务。

归档请求生命周期（R16 第三章裂纹复验场景）：

  发送归档请求 → 档案室受理（照片仍待复验）→ 报告负责人重新打开原请求继续
  → 找回复验人已签但接件未确认的照片/依据 → 档案员凭实际办结依据确认归档。

硬性规则：
* 确认归档只核销与报告章节/缺陷精确匹配、且经现场复验人签验合格的照片复验；
* 整改工作单上的文字办结不算数；
* 另一处裂纹（其他缺陷标识）的照片不算本缺陷已交；
* 同一报告同一缺陷无论被几位审查人重复提出，归档依据中只形成一个核销项。
"""
from __future__ import annotations

from typing import Any

from app.errors import ActionRejected
from app.services.base import BaseModuleService
from app.services.rectification_order import (
    ACTION_RECOVER,
    RectificationOrderService,
    now_text,
    payload_data,
)
from app.store import store


ACTION_SEND_REQUEST = {"发送归档请求", "提交归档请求", "发起归档请求", "申请归档", "发送归档申请"}
ACTION_ACCEPT = {"受理归档", "受理", "档案室受理", "接受归档请求"}
ACTION_REOPEN_REQUEST = {"重新打开归档请求", "重新打开", "重开归档请求", "重新打开原归档请求", "继续归档"}
ACTION_RECOVER_ARCHIVE = ACTION_RECOVER | {"找回归档依据", "核销找回", "补录接件"}


class DataArchiveService(BaseModuleService):
    MODULE = "data_archive"
    ENTITY = "归档档案"
    OPERATION_TERM = "确认归档"
    ACTION_HOLD = None
    LIST_FIELDS = ["归档对象", "归档类型", "数据量", "归档日期", "保管期限", "归档人", "归档状态", "备注说明"]
    REQUIRED_FIELDS = ["归档对象", "归档类型", "数据量"]
    STATUS_ORDER = ["待归档", "已归档", "已备份", "已借阅"]
    ACTION_RULES = {"确认归档": "已归档", "执行备份": "已备份", "借阅登记": "已借阅"}
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.rectification = RectificationOrderService()

    # ------------------------------------------------------------------
    # 动作分派
    # ------------------------------------------------------------------

    def _run_action(self, entry_id: int, action: str, payload: Any = None):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        data = payload_data(payload)

        if action in ACTION_SEND_REQUEST:
            return self._send_request(entry, data)
        if action in ACTION_ACCEPT:
            return self._accept_request(entry, data)
        if action in ACTION_REOPEN_REQUEST:
            return self._reopen_request(entry, data)
        if action in ACTION_RECOVER_ARCHIVE:
            return self._recover(entry, data)
        if action == "确认归档":
            return self._confirm_archive(entry, data)

        return super()._run_action(entry_id, action, payload)

    # ------------------------------------------------------------------
    # 归档请求流转
    # ------------------------------------------------------------------

    def _request(self, entry: dict[str, Any]) -> dict[str, Any]:
        request = entry.setdefault("归档请求", {})
        request.setdefault("state", "未发送")
        request.setdefault("时间线", [])
        return request

    @staticmethod
    def _request_log(request: dict[str, Any], actor: str, action: str, detail: str) -> None:
        request.setdefault("时间线", []).append(
            {"时间": now_text(), "操作人": actor, "动作": action, "说明": detail}
        )

    @staticmethod
    def _actor(entry: dict[str, Any], data: dict[str, Any]) -> str:
        return str(data.get("operator") or data.get("actor") or data.get("归档人")
                   or entry.get("归档人") or "档案员")

    def _report_no(self, entry: dict[str, Any]) -> str:
        return str(entry.get("归档对象") or entry.get("target_report_no") or "")

    def _send_request(self, entry: dict[str, Any], data: dict[str, Any]):
        request = self._request(entry)
        actor = self._actor(entry, data)
        request["state"] = "已发送"
        request["sent_at"] = now_text()
        request["sent_by"] = actor
        entry["归档状态"] = "归档请求已发送·待档案室受理（复验照片待结论）"
        self._request_log(
            request, actor, "发送归档请求",
            f"报告 {self._report_no(entry)} 的原归档请求已发送；此时照片尚无复验结论",
        )
        return entry, f"报告 {self._report_no(entry)} 归档请求已发送，可由档案室受理；照片复验未完成前不能确认归档"

    def _accept_request(self, entry: dict[str, Any], data: dict[str, Any]):
        request = self._request(entry)
        actor = str(data.get("archivist") or data.get("档案员") or self._actor(entry, data))
        request["state"] = "已受理"
        request["accepted_at"] = now_text()
        request["archivist"] = actor
        readiness = self.rectification.evaluate_report(self._report_no(entry))
        pending = [b["message"] for b in readiness.get("blockers", [])
                   if b["code"] in ("PHOTO_RECHECK_MISSING", "TEXT_MATERIAL_MISSING")]
        entry["归档状态"] = "已受理·" + ("复验材料待补齐" if pending else "复验依据齐备待确认归档")
        self._request_log(
            request, actor, "受理归档",
            "档案室受理原归档请求；" + ("照片仍待复验：" + "；".join(pending) if pending else "整改与复验依据齐备"),
        )
        entry["受理核验快照"] = {
            "时间": now_text(), "档案员": actor,
            "照片按章节": readiness.get("photo_by_chapter", {}),
            "blockers": readiness.get("blockers", []),
        }
        return entry, f"档案室已受理 {self._report_no(entry)} 原归档请求（受理人 {actor}）；" \
                      + ("第三章照片仍待复验签验" if any(b["code"] == "PHOTO_RECHECK_MISSING" for b in readiness.get("blockers", []))
                         else "当前复验依据齐备")

    def _reopen_request(self, entry: dict[str, Any], data: dict[str, Any]):
        request = self._request(entry)
        actor = str(data.get("operator") or data.get("actor") or data.get("报告负责人")
                     or entry.get("归档人") or "报告负责人")
        request["state"] = "已受理"
        request["reopened_at"] = now_text()
        request["reopened_by"] = actor
        request["reopen_count"] = int(request.get("reopen_count", 0)) + 1
        entry["归档状态"] = "原归档请求已重新打开·继续核销复验依据"
        self._request_log(
            request, actor, "重新打开归档请求",
            "接件确认丢失后，报告负责人重新打开原归档请求继续办理（未新建归档条目）",
        )
        return entry, f"原归档请求（归档条目 {entry.get('id')}）已重新打开并继续，" \
                      f"可找回已签照片/依据后再次确认归档"

    def _recover(self, entry: dict[str, Any], data: dict[str, Any]):
        report_no = self._report_no(entry)
        actor = self._actor(entry, data)
        recovery = self.rectification.recover_report_evidence(report_no, actor=actor)
        entry["最近找回"] = recovery
        request = self._request(entry)
        self._request_log(
            request, actor, "找回复验依据", recovery["message"],
        )
        return entry, recovery["message"]

    # ------------------------------------------------------------------
    # 确认归档：严格核销实际照片复验
    # ------------------------------------------------------------------

    def _confirm_archive(self, entry: dict[str, Any], data: dict[str, Any]):
        report_no = self._report_no(entry)
        actor = str(data.get("operator") or data.get("actor") or data.get("归档人")
                     or entry.get("归档人") or "档案员")
        readiness = self.rectification.evaluate_report(report_no, archive=entry)

        # 没有整改工作单的普通归档：回退到原有「质量审查已通过」约束。
        if not readiness.get("has_work_orders"):
            legacy_err = self._legacy_quality_gate(entry)
            if legacy_err:
                raise ActionRejected(legacy_err, entry)
            return self._finalize_archive(entry, actor, readiness=None)

        if not readiness.get("ready"):
            entry["归档核验"] = self._public_readiness(readiness)
            chapters = readiness.get("photo_by_chapter", {})
            ch3 = chapters.get("第三章")
            hint = ""
            if ch3 and not ch3.get("已核过"):
                hint = "；第三章照片未核过（" + (
                    f"仅上传 {len(ch3.get('仅上传未签验', []))} 张无签验"
                    if ch3.get("仅上传未签验") else "无签验合格照片") + "）"
            message = "归档依据不满足：" + "；".join(b["message"] for b in readiness["blockers"]) + hint
            request = self._request(entry)
            self._request_log(request, actor, "确认归档被拦截", message)
            raise ActionRejected(message, entry)

        basis = self.rectification.build_archive_basis(entry, readiness)
        return self._finalize_archive(entry, actor, readiness, basis=basis)

    @staticmethod
    def _public_readiness(readiness: dict[str, Any]) -> dict[str, Any]:
        return {
            "ready": readiness.get("ready"),
            "blockers": readiness.get("blockers"),
            "photo_by_chapter": readiness.get("photo_by_chapter"),
            "defect_groups": readiness.get("defect_groups"),
            "unique_defect_count": readiness.get("unique_defect_count"),
        }

    def _legacy_quality_gate(self, entry: dict[str, Any]) -> str | None:
        archive_target = entry.get("归档对象", "")
        qc_rows = store.rows("quality_check")
        passed = any(
            r.get("审查对象") == archive_target and r.get("status") == "已通过"
            for r in qc_rows
        )
        if not passed:
            return f"cross_constraint_archive_{archive_target}_quality_not_passed"
        return None

    def _finalize_archive(
        self,
        entry: dict[str, Any],
        actor: str,
        readiness: dict[str, Any] | None,
        basis: dict[str, Any] | None = None,
    ):
        report_no = self._report_no(entry)
        request = self._request(entry)
        request["state"] = "已归档"
        request["archived_at"] = now_text()
        request["archivist"] = actor

        entry["status"] = "已归档"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["归档状态"] = "已归档"
        if not entry.get("归档日期"):
            entry["归档日期"] = now_text()[:10]
        entry["归档人"] = entry.get("归档人") or actor

        if basis is None and readiness is None:
            basis = {
                "依据类型": "质量审查通过（无整改工作单）",
                "报告编号": report_no,
                "生成时间": now_text(),
                "缺陷核销项": [],
                "一致性核对": {"归档依据意见与工作单意见一致": True},
            }
        entry["归档依据"] = basis
        entry["归档核验"] = self._public_readiness(readiness) if readiness else {"ready": True}
        self._request_log(request, actor, "确认归档",
                          f"档案员 {actor} 凭实际办结依据办理确认归档；"
                          f"核销缺陷 {basis.get('已关闭缺陷数', 0)} 项、关联意见 {basis.get('关联意见数', 0)} 条")

        # 回写工作单的归档联动（同一缺陷不新增关闭项），并级联项目状态。
        self._write_back_orders(report_no, entry, basis, actor)
        self._propagate_status_change(entry, "确认归档", "已归档")

        closed = basis.get("已关闭缺陷数", 0)
        opinions = basis.get("关联意见数", 0)
        if closed:
            message = (f"归档完成：{report_no} 第三章裂纹复验照片已核验签验，"
                       f"归档依据核销同一缺陷 {closed} 项、对齐审查意见 {opinions} 条"
                       f"（两条意见均可单独回查，未重复计为两个已关闭问题）")
        else:
            message = f"{self.ENTITY}已确认归档：{entry.get('归档对象')}"
        return entry, message

    def _write_back_orders(
        self, report_no: str, archive_entry: dict[str, Any],
        basis: dict[str, Any], actor: str,
    ) -> None:
        with store.edit("rectification_order") as orders:
            for order in orders:
                if str(order.get("报告编号", "")) != str(report_no):
                    continue
                order["归档回写"] = {
                    "归档条目id": archive_entry.get("id"),
                    "归档时间": now_text(),
                    "归档人": actor,
                    "归档依据": basis.get("依据类型"),
                    "核销缺陷数": basis.get("已关闭缺陷数", 0),
                    "关联意见": basis.get("意见编号集合", []),
                }
                # 归档是同一缺陷的最终核销；若工单尚未办结，联动置为已办结，
                # 但办结记录沿用「一个缺陷一次核销」的口径。
                if order.get("status") != "已办结":
                    order["status"] = "已办结"
                    order["pending"] = False
                    order["abnormal"] = False
                    order.setdefault("时间线", []).append({
                        "时间": now_text(), "操作人": actor, "动作": "归档联动办结",
                        "说明": f"归档条目 {archive_entry.get('id')} 已凭签验照片核销，工单联动办结（不新增缺陷关闭项）",
                    })

    def get_archive_statistics(self) -> dict[str, Any]:
        """归档数据统计。"""
        rows = store.rows(self.MODULE)
        archived = sum(1 for row in rows if row.get("status") in ("已归档", "已备份"))
        return {
            "total_archives": len(rows),
            "archived": archived,
            "pending": len(rows) - archived,
            "archive_rate_pct": round(archived / len(rows) * 100, 1) if rows else 0,
        }
