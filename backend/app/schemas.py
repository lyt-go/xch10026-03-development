"""统一接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    action: str
    remark: str | None = None
    # 工作流动作的通用操作者/材料字段；未显式声明的额外字段也会保留在 model_extra。
    operator: str | None = None
    actor: str | None = None
    owner: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    def extra_data(self) -> dict[str, Any]:
        data = dict(self.model_extra or {})
        if self.payload:
            data.update(self.payload)
        for key in ("operator", "actor", "owner", "remark"):
            value = getattr(self, key)
            if value:
                data.setdefault(key, value)
        return data
