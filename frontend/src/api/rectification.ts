/** 整改工作单富工作流 API：场景包、工单详情、意见追溯与动作回执。 */
import { request } from './client'

export interface WorkflowResult {
  ok: boolean
  message: string
  entry?: any
  [key: string]: any
}

async function readJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json()
      if (body?.detail) detail = String(body.detail)
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

export function fetchScenario(reportNo: string): Promise<any> {
  return readJson(`/api/rectification/scenario/${encodeURIComponent(reportNo)}`)
}

export function fetchOrderDetail(orderKey: string | number): Promise<any> {
  return readJson(`/api/rectification/order/${encodeURIComponent(String(orderKey))}`)
}

export function fetchOpinionTrace(opinionNo: string): Promise<any> {
  return readJson(`/api/rectification/opinion/${encodeURIComponent(opinionNo)}`)
}

/** 走统一资源动作接口；额外字段（内容/照片编号/复验人等）随动作体一起提交。 */
export function postWorkflowAction(
  moduleKey: string,
  entryId: number,
  action: string,
  extra: Record<string, unknown> = {},
): Promise<WorkflowResult> {
  return readJson<WorkflowResult>(`/api/${moduleKey}/${entryId}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, ...extra }),
  })
}
