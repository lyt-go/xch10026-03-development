"""Durable module records; a write transaction holds its snapshot through validation.

事务模型：
- ``edit(module)`` 保持原有单模块写法；
- ``transaction(*modules)`` 打开一个 SQLite 写事务并装载多个模块的记录，
  工作流可以在同一次事务里同时改工作单、质量审查、归档等多个模块；
- 事务进行中再调用 ``edit(other_module)`` 会加入当前事务（而不是另开连接抢锁），
  因此各服务 ``_propagate_status_change`` 里的跨模块级联不会再自锁。
"""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class _Txn:
    """一次跨模块写事务的上下文状态。"""

    def __init__(self, db: sqlite3.Connection, records: dict[str, list]):
        self.db = db
        self.records = records


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        self.txn = ContextVar["_Txn | None"]("workbench_multi_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def _persist(self, db: sqlite3.Connection, module: str, records: list) -> None:
        db.execute(
            "UPDATE modules SET records=? WHERE name=?",
            (json.dumps(records, ensure_ascii=False), module),
        )

    @contextmanager
    def transaction(self, *modules: str):
        """在单个写事务中装载并持久化一个或多个模块的记录。

        yield 的值是 ``{module: records_list}`` 字典；调用方直接改列表即可，
        退出时所有被装载（或通过 ``edit`` 加入）的模块统一写回。
        """
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = {module: self.read(db, module) for module in modules}
            txn = _Txn(db, records)
            token = self.txn.set(txn)
            # 兼容旧的 active 上下文：rows() 在同模块事务内直接返回内存快照。
            first = modules[0] if modules else ""
            active_token = self.active.set((db, first, records.get(first, [])))
            try:
                yield records
                for module, module_records in records.items():
                    self._persist(db, module, module_records)
            finally:
                self.active.reset(active_token)
                self.txn.reset(token)

    @contextmanager
    def edit(self, module):
        """单模块写事务；若已处于 ``transaction`` 中则加入该事务。"""
        txn = self.txn.get()
        if txn is not None:
            if module not in txn.records:
                txn.records[module] = self.read(txn.db, module)
            yield txn.records[module]
            return

        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield records
                self._persist(db, module, records)
            finally:
                self.active.reset(token)

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        txn = self.txn.get()
        if txn is not None:
            if module in txn.records:
                return txn.records[module]
            # 事务内读取尚未装载的模块：走同一连接，可看到本事务的改动。
            return self.read(txn.db, module)
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def upsert_rows(self, module: str, rows: list[dict]) -> None:
        """按固定 id 幂等写入场景夹具（启动引导用）。"""
        with self.transaction(module) as loaded:
            current = loaded[module]
            by_id = {row.get("id"): idx for idx, row in enumerate(current)}
            for row in rows:
                row_id = row.get("id")
                if row_id in by_id:
                    current[by_id[row_id]] = row
                else:
                    current.append(row)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
