# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 整改工作单与归档复验（R16 场景）

`rectification_order`（整改工作单）模块把质量审查意见按「报告编号 + 报告章节」分派给章节负责人：

- 工作单记录章节负责人、领办人、材料清单（改正文字说明、复验照片）、多条审查意见条目、
  照片复验台账与办理时间线；通用接口为 `/api/rectification_order`，富读模型为
  `/api/rectification/scenario/{报告编号}`、`/api/rectification/order/{工作单号}`、
  `/api/rectification/opinion/{意见编号}`。
- 同一报告同一缺陷（`缺陷标识`，如 `R16|第三章|C3-L01`）被多位审查人重复提出时，
  多条意见合并到同一张工作单、按一次办结共同核验；每条意见的原结论与材料轨迹仍可单独回查，
  归档时同一缺陷只形成一个核销项。
- 动作（`POST /api/{module}/{id}/actions`，动作名支持别名）：
  工单侧 `分派整改`、`领办/领取/接手`、`设置处理方式`（共同核验/分别处理）、
  `提交文字材料`、`上传复验照片`（仅上传状态）、`复验签认/复验合格/签照片编号`
  （现场复验人签署照片编号并同步质量审查复验记录）、`重新打开意见`、`提交办结依据`、`办结`、
  `找回复验依据`；归档侧（`data_archive`）`发送归档请求`、`受理归档/受理`、
  `重新打开归档请求`、`找回复验依据`、`确认归档`。
- 归档确认只核销与章节/缺陷精确匹配且经复验人签验合格的照片：
  工作单文字办结、仅上传未签验的照片、同章另一处裂纹（如 C3-L02）的已签照片都不能替代。
  复验签认后传给档案室的接件确认丢失时，`找回复验依据` 可从持久化复验台账找回已签照片与依据，
  不新增关闭项；只有上传没有签验时，归档继续拦截并显示缺复验。
- 启动时幂等引导 R16 夹具（项目/报告/两条审查意见/工作单 ZG-R16-03/归档条目 9300），
  `POST /api/rectification/scenario/reset` 可恢复初始场景。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/RectificationPanel.vue  整改工作单详情办理面板
│   ├── src/data/modules.ts              19个业务模块配置
│   ├── src/api/rectification.ts         整改工作单富工作流 API
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/rectification.py 整改场景富读模型端点
│   ├── app/services/rectification_order.py 整改工作单领域逻辑
│   ├── app/services/data_archive.py   归档请求与照片复验核销
│   ├── app/services/base.py     共享服务骨架
│   ├── app/scenario.py          R16 演练场景夹具
│   └── app/store.py          内存/ SQLite 数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 整改工作单 | `rectification_order` | 整改工作单 | 工作单号、报告编号、报告章节、章节负责人、领办人、缺陷标识、处理方式 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
