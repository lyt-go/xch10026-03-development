"""整改工作单的富读模型与场景编排端点。

通用资源路由 ``/api/rectification_order`` 已提供列表/详情/动作；
本路由补充按报告聚合的工作单视图、单条意见追溯和 R16 场景重置，
供前端整改详情面板与端到端核对使用。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.scenario import reset_r16_scenario
from app.services.rectification_order import RectificationOrderService

router = APIRouter(prefix="/api/rectification", tags=["整改工作单"])

_service = RectificationOrderService()


class ResetBody(BaseModel):
    report_no: str = "R16"


@router.get("/scenario/{report_no}")
def scenario_bundle(report_no: str) -> dict:
    """报告整改场景包：报告、两条审查意见、工作单（含意见视图/照片）、归档条目、归档就绪。"""
    return _service.scenario_bundle(report_no)


@router.get("/orders/{report_no}")
def orders_for_report(report_no: str) -> dict:
    orders = [_service.enrich_order(o) for o in _service.orders_for_report(report_no)]
    return {"report_no": report_no, "total": len(orders), "items": orders}


@router.get("/order/{order_key}")
def order_detail(order_key: str) -> dict:
    order = _service.get_order_by_key(order_key)
    if order is None:
        raise HTTPException(status_code=404, detail=f"整改工作单 {order_key} 不存在")
    return _service.enrich_order(order)


@router.get("/opinion/{opinion_no}")
def opinion_trace(opinion_no: str) -> dict:
    trace = _service.opinion_trace(opinion_no)
    if trace is None:
        raise HTTPException(status_code=404, detail=f"审查意见 {opinion_no} 不存在")
    return trace


@router.post("/scenario/reset")
def reset_scenario(body: ResetBody | None = None) -> dict:
    """把 R16 演练场景恢复到初始夹具（幂等），便于重复端到端核对。"""
    report_no = (body.report_no if body else "R16") or "R16"
    reset_r16_scenario()
    return {"ok": True, "message": f"报告 {report_no} 整改归档场景已重置为初始状态",
            "bundle": _service.scenario_bundle(report_no)}
