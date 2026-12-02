<template>
  <div class="rect-panel" data-testid="rect-panel">
    <p v-if="loading" class="rp-hint">正在加载整改工作单台账…</p>
    <template v-else-if="detail">
      <!-- 回执 -->
      <div v-if="notice" class="rp-notice" :class="notice.ok ? 'ok' : 'err'" data-testid="rect-notice">
        {{ notice.text }}
      </div>

      <!-- 工单头与领办 -->
      <section class="rp-card">
        <div class="rp-head-row">
          <div>
            <h4>
              {{ detail['工作单号'] }}
              <span class="rp-status" :data-status="detail.status">{{ detail.status }}</span>
              <span v-if="detail['重复提出']" class="rp-tag warn" data-testid="dup-flag">同一缺陷重复提出·已合并</span>
            </h4>
            <p class="rp-meta">
              {{ detail['报告编号'] }} · {{ detail['报告章节'] }} · 缺陷 {{ detail['缺陷标识'] }}
            </p>
            <p class="rp-meta">
              章节负责人：<strong>{{ detail['章节负责人'] || '未分派' }}</strong>
              ｜领办人：<strong>{{ detail['领办人'] || '尚未领办' }}</strong>
              <template v-if="detail['领办时间']">（{{ detail['领办时间'] }} 领办）</template>
            </p>
          </div>
          <div class="rp-head-actions">
            <label class="rp-inline-field">
              <span>经办人</span>
              <input v-model="actor" data-testid="rect-actor" />
            </label>
            <button class="btn primary" data-testid="rect-claim" :disabled="busy !== ''"
                    @click="claim">领办 / 接手</button>
          </div>
        </div>
        <div class="rp-mode-row">
          <span>两条意见的经办方式：</span>
          <button class="btn small" :class="{ primary: mode === '共同核验' }"
                  data-testid="mode-joint" :disabled="busy !== ''"
                  @click="setMode('共同核验')">同一次办结·共同核验</button>
          <button class="btn small" :class="{ primary: mode === '分别处理' }"
                  data-testid="mode-separate" :disabled="busy !== ''"
                  @click="setMode('分别处理')">分别处理·各自留痕</button>
          <span class="rp-hint">无论哪种方式，同一缺陷归档时只核销一次。</span>
        </div>
      </section>

      <!-- 材料清单 -->
      <section class="rp-card" data-testid="material-checklist">
        <h4>负责人需提交的材料</h4>
        <div class="rp-checklist">
          <div v-for="item in checklist" :key="item.code" class="rp-check-item"
               :data-code="item.code" :data-done="item.submitted">
            <span class="rp-check-icon">{{ item.submitted ? '✓' : '○' }}</span>
            <div>
              <strong>{{ item.name }}</strong>
              <p class="rp-meta">
                <template v-if="item.code === 'TEXT'">
                  {{ item.submitted ? `已提交 ${item['材料编号']}（${item['提交时间'] || ''}）` : '待提交改正文字说明' }}
                </template>
                <template v-else>
                  {{ item.signed ? `已签验 ${item['照片编号']}（${item['签验人']}）`
                    : item.submitted ? `已上传 ${item['照片编号']}，但尚无复验签验结论`
                    : '待上传复验照片并由复验人签署照片编号' }}
                </template>
              </p>
            </div>
          </div>
        </div>

        <div class="rp-form-grid">
          <fieldset class="rp-form">
            <legend>① 提交改正文字材料</legend>
            <input v-model="textForm.title" placeholder="材料标题" data-testid="text-title" />
            <textarea v-model="textForm.content" rows="3" placeholder="填写裂纹整改的文字说明、成因分析与处置措施…"
                      data-testid="text-content"></textarea>
            <div class="rp-form-row">
              <input v-model="textForm.submitter" placeholder="提交人" data-testid="text-submitter" />
              <select v-model="textForm.opinionNo" data-testid="text-opinion">
                <option value="">关联全部意见（共同核验）</option>
                <option v-for="op in opinions" :key="op['意见编号']" :value="op['意见编号']">
                  仅 {{ op['意见编号'] }}（{{ op['审查人'] }}）
                </option>
              </select>
              <button class="btn primary" data-testid="submit-text" :disabled="busy === '提交文字材料'"
                      @click="submitText">提交文字说明</button>
            </div>
          </fieldset>

          <fieldset class="rp-form">
            <legend>② 上传复验照片（上传≠签验）</legend>
            <div class="rp-form-row">
              <input v-model="photoForm.photoNo" placeholder="照片编号（如 ZP-R16-C3-01）" data-testid="photo-no" />
              <input v-model="photoForm.fileName" placeholder="文件名" data-testid="photo-file" />
            </div>
            <div class="rp-form-row">
              <input v-model="photoForm.chapter" placeholder="章节（默认工单章节）" data-testid="photo-chapter" />
              <input v-model="photoForm.defectKey" placeholder="缺陷标识（默认工单缺陷）" data-testid="photo-defect" />
              <input v-model="photoForm.uploader" placeholder="上传人" data-testid="photo-uploader" />
            </div>
            <button class="btn primary" data-testid="upload-photo" :disabled="busy === '上传复验照片'"
                    @click="uploadPhoto">上传照片（仅上传状态）</button>
          </fieldset>
        </div>
      </section>

      <!-- 两条审查意见：原结论单独回查 -->
      <section class="rp-card">
        <h4>
          审查意见（{{ opinions.length }} 条，原结论与材料分别可回查）
          <button class="btn small" data-testid="reopen-all-opinions" :disabled="busy !== ''"
                  @click="reopenOpinions('')">从详情重新打开两条意见</button>
        </h4>
        <div class="rp-opinion-grid">
          <article v-for="op in opinions" :key="op['意见编号']" class="rp-opinion"
                   :data-opinion="op['意见编号']" data-testid="opinion-card">
            <header>
              <strong>{{ op['意见编号'] }}</strong>
              <span class="rp-tag">{{ op['审查人'] }} · {{ op['审查日期'] }}</span>
              <span v-if="op['要求复验照片']" class="rp-tag warn">要求复验照片</span>
            </header>
            <p class="rp-original" data-testid="opinion-original">
              <label>原结论：</label>{{ op['原结论'] }}
            </p>
            <p class="rp-meta"><label>不符合项：</label>{{ op['不符合项'] }}</p>
            <p class="rp-meta">缺陷：{{ op['缺陷标识'] }}｜状态：{{ op['状态'] || '整改中' }}
              <template v-if="op['核验状态']">｜核验：{{ op['核验状态'] }}</template>
            </p>
            <div v-if="op['可回查材料'] && op['可回查材料'].length" class="rp-trace">
              <span class="rp-trace-title">实际材料：</span>
              <span v-for="m in op['可回查材料']" :key="m['材料编号']" class="rp-chip"
                    :title="m['内容'] || m['标题']">
                {{ m['材料编号'] }}·{{ m['标题'] || m['材料类型'] }}（{{ m['提交人'] }}）
              </span>
            </div>
            <div v-if="op['可回查照片'] && op['可回查照片'].length" class="rp-trace">
              <span class="rp-trace-title">关联照片：</span>
              <span v-for="p in op['可回查照片']" :key="p['照片编号']" class="rp-chip"
                    :class="{ signed: p['签验状态'] === '已签验' }">
                {{ p['照片编号'] }}·{{ p['签验状态'] }}<template v-if="p['复验人']">·{{ p['复验人'] }}签</template>
              </span>
            </div>
            <p v-if="op['重新打开记录'] && op['重新打开记录'].length" class="rp-meta reopen">
              已重新打开 {{ op['重新打开记录'].length }} 次：
              {{ op['重新打开记录'].slice(-1)[0]['时间'] }} {{ op['重新打开记录'].slice(-1)[0]['操作人'] }}
            </p>
            <button class="btn small" :data-testid="`reopen-${op['意见编号']}`" :disabled="busy !== ''"
                    @click="reopenOpinions(String(op['意见编号']))">重新打开该意见</button>
          </article>
        </div>
      </section>

      <!-- 照片台账与复验签认 -->
      <section class="rp-card">
        <h4>照片复验台账（按缺陷精确匹配）</h4>
        <div class="rp-table-scroll">
          <table class="data-table rp-photo-table">
            <thead>
              <tr>
                <th>照片编号</th><th>章节/缺陷</th><th>文件</th><th>上传</th><th>签验状态</th>
                <th>复验人/结论/签署编号</th><th>归档接件</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in photos" :key="p['照片编号']" :data-photo="p['照片编号']">
                <td>{{ p['照片编号'] }}</td>
                <td>{{ p['章节编号'] }}<br /><span class="rp-meta">{{ p['缺陷标识'] }}</span></td>
                <td>{{ p['文件名'] }}</td>
                <td>{{ p['上传人'] }}<br /><span class="rp-meta">{{ p['上传时间'] }}</span></td>
                <td>
                  <span class="rp-status" :data-status="p['签验状态']">{{ p['签验状态'] }}</span>
                  <span v-if="p['已单独闭环']" class="rp-tag">另一处裂纹·已闭环</span>
                </td>
                <td>
                  <template v-if="p['签验状态'] === '已签验'">
                    {{ p['复验人'] }} · {{ p['复验结论'] }}<br />
                    <span class="rp-meta">签署 {{ p['签署照片编号'] }}（{{ p['签验时间'] }}）</span>
                  </template>
                  <span v-else class="rp-meta">尚无复验结论</span>
                </td>
                <td>
                  <span :class="p['接件确认'] ? 'rp-ok-text' : 'rp-err-text'">
                    {{ p['接件确认'] ? '已确认' : '未确认（可找回）' }}
                  </span>
                </td>
              </tr>
              <tr v-if="!photos.length"><td colspan="7" class="empty-state">暂无照片</td></tr>
            </tbody>
          </table>
        </div>
        <div class="rp-form-grid">
          <fieldset class="rp-form">
            <legend>③ 现场复验人签署照片编号（从质量审查提交合格）</legend>
            <div class="rp-form-row">
              <select v-model="signForm.photoNo" data-testid="sign-photo-select">
                <option value="">自动选择本缺陷最新仅上传照片</option>
                <option v-for="p in unsignedPhotos" :key="p['照片编号']" :value="p['照片编号']">
                  {{ p['照片编号'] }}（{{ p['缺陷标识'] }}）
                </option>
              </select>
              <input v-model="signForm.signer" placeholder="复验人" data-testid="signer" />
              <select v-model="signForm.conclusion" data-testid="sign-conclusion">
                <option value="合格">合格</option>
                <option value="不合格">不合格</option>
              </select>
              <input v-model="signForm.signedNo" placeholder="签署照片编号（默认同照片编号）" data-testid="signed-no" />
              <button class="btn primary" data-testid="sign-photo" :disabled="busy === '复验签认'"
                      @click="signPhoto">复验签认</button>
            </div>
          </fieldset>
          <fieldset class="rp-form rp-basis-form">
            <legend>④ 提交实际办结依据 / 办结工作单</legend>
            <div class="rp-form-row">
              <input v-model="basisNote" placeholder="办结依据说明（实际整改与核验情况）" data-testid="basis-note" />
              <button class="btn" data-testid="submit-basis" :disabled="busy === '提交办结依据'"
                      @click="submitBasis">提交办结依据</button>
              <button class="btn primary" data-testid="close-order" :disabled="busy === '办结'"
                      @click="closeOrder">办结工作单</button>
            </div>
            <p class="rp-hint">工作单文字办结不等于归档依据；归档只认与本缺陷匹配的签验合格照片。</p>
          </fieldset>
        </div>
      </section>

      <!-- 档案归档核验 -->
      <section v-if="archive" class="rp-card rp-archive-card" data-testid="archive-panel">
        <h4>档案员确认归档（原归档请求 {{ archive['归档对象'] }} / 条目 {{ archive.id }}）</h4>
        <div class="rp-archive-state">
          <span>归档条目状态：<strong>{{ archive.status }}</strong></span>
          <span>归档请求：<strong>{{ archive['归档请求']?.state || '未发送' }}</strong></span>
          <span>归档状态字段：{{ archive['归档状态'] || '—' }}</span>
        </div>

        <div v-if="readiness" class="rp-readiness" :data-ready="readiness.ready" data-testid="archive-readiness">
          <p :class="readiness.ready ? 'rp-ok-text' : 'rp-err-text'">
            归档核验结论：{{ readiness.ready ? '依据齐备，可确认归档' : '尚不满足归档条件' }}
          </p>
          <ul v-if="readiness.blockers && readiness.blockers.length" class="rp-blockers">
            <li v-for="(b, i) in readiness.blockers" :key="i" :data-code="b.code">{{ b.message }}</li>
          </ul>
          <div v-if="chapterEntries.length" class="rp-chapter-grid">
            <div v-for="[chapter, info] in chapterEntries" :key="chapter" class="rp-chapter"
                 :data-chapter="chapter">
              <strong>{{ chapter }} 照片核验</strong>
              <span :class="info['要求复验缺陷全部核过'] ? 'rp-ok-text' : 'rp-err-text'">
                要求复验缺陷全部核过：{{ info['要求复验缺陷全部核过'] ? '是' : '否' }}
              </span>
              <ul>
                <li v-for="(d, key) in info['缺陷核验']" :key="String(key)" :data-defect="String(key)">
                  {{ String(key).split('|').slice(-1)[0] }}：
                  <span :class="d['核验状态'] === '已签验合格' ? 'rp-ok-text' : 'rp-err-text'">{{ d['核验状态'] }}</span>
                  <template v-if="d['关联意见'] && d['关联意见'].length">（{{ d['关联意见'].join('、') }}）</template>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <div class="rp-form-row rp-archive-actions">
          <label class="rp-inline-field"><span>报告负责人</span>
            <input v-model="archiveActor.send" data-testid="archive-actor-send" />
          </label>
          <button class="btn" data-testid="send-archive-request" :disabled="busy !== ''"
                  @click="archiveAction('发送归档请求', archiveActor.send, 'send')">发送归档请求</button>
          <button class="btn" data-testid="accept-archive" :disabled="busy !== ''"
                  @click="archiveAction('受理归档', archiveActor.accept, 'accept')">档案室受理</button>
          <label class="rp-inline-field"><span>档案员</span>
            <input v-model="archiveActor.accept" data-testid="archive-actor-accept" />
          </label>
        </div>
        <div class="rp-form-row rp-archive-actions">
          <label class="rp-inline-field"><span>报告负责人</span>
            <input v-model="archiveActor.reopen" data-testid="archive-actor-reopen" />
          </label>
          <button class="btn" data-testid="reopen-archive-request" :disabled="busy !== ''"
                  @click="archiveAction('重新打开归档请求', archiveActor.reopen, 'reopen')">重新打开原归档请求</button>
          <button class="btn" data-testid="recover-evidence" :disabled="busy !== ''"
                  @click="archiveAction('找回复验依据', archiveActor.recover, 'recover')">找回已签照片与办结依据</button>
          <button class="btn primary" data-testid="confirm-archive" :disabled="busy !== ''"
                  @click="archiveAction('确认归档', archiveActor.confirm, 'confirm')">凭办结依据确认归档</button>
        </div>

        <div v-if="archive['归档依据']" class="rp-basis" data-testid="archive-basis">
          <h5>归档依据（与两条意见一致）</h5>
          <p class="rp-meta">
            已关闭缺陷数：<strong>{{ archive['归档依据']['已关闭缺陷数'] }}</strong>
            ｜关联意见数：<strong>{{ archive['归档依据']['关联意见数'] }}</strong>
            ｜一致性：
            <span :class="archive['归档依据']['一致性核对']?.['归档依据意见与工作单意见一致'] ? 'rp-ok-text' : 'rp-err-text'">
              {{ archive['归档依据']['一致性核对']?.['归档依据意见与工作单意见一致'] ? '归档依据与工作单两条意见一致' : '不一致' }}
            </span>
          </p>
          <ul class="rp-basis-items">
            <li v-for="(item, i) in archive['归档依据']['缺陷核销项']" :key="i" data-testid="basis-item">
              <strong>{{ item['缺陷标识'] }}</strong>（{{ item['章节编号'] }}）核销 {{ item['核销次数'] }} 次；
              意见：{{ (item['关联意见'] || []).map((o: any) => o['意见编号']).join('、') }}；
              照片：{{ (item['核验照片'] || []).map((p: any) => `${p['照片编号']}(${p['复验人']}签${p['复验结论']})`).join('、') }}
            </li>
          </ul>
          <p v-if="archive['归档依据']['其他裂纹照片不纳入核销']?.length" class="rp-meta">
            未纳入核销的其他裂纹照片：
            <span v-for="p in archive['归档依据']['其他裂纹照片不纳入核销']" :key="p['照片编号']" class="rp-chip">
              {{ p['照片编号'] }}（{{ p['缺陷标识'] }}）
            </span>
          </p>
        </div>
      </section>

      <section v-else class="rp-card">
        <p class="rp-hint">该工单所属报告「{{ detail['报告编号'] }}」暂无归档条目；可在「数据归档」模块登记归档对象为该报告编号后，回到此处办理归档核验。</p>
      </section>

      <!-- 时间线 -->
      <section class="rp-card">
        <h4>办理时间线</h4>
        <ol class="rp-timeline">
          <li v-for="(e, i) in detail['时间线'] || []" :key="i">
            <span class="rp-tl-time">{{ e['时间'] }}</span>
            <span class="rp-tl-actor">{{ e['操作人'] }}</span>
            <span class="rp-tl-action">{{ e['动作'] }}</span>
            <span class="rp-tl-detail">{{ e['说明'] }}</span>
          </li>
        </ol>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { fetchOrderDetail, fetchScenario, postWorkflowAction } from '@/api/rectification'

const props = defineProps<{ orderId: number }>()
const emit = defineEmits<{ (e: 'changed'): void }>()

const loading = ref(true)
const detail = ref<any>(null)
const bundle = ref<any>(null)
const notice = ref<{ ok: boolean; text: string } | null>(null)
const busy = ref('')
const actor = ref('林砚')
const mode = ref('共同核验')
const basisNote = ref('')

const textForm = reactive({ title: '裂纹整改文字说明', content: '', submitter: '林砚', opinionNo: '' })
const photoForm = reactive({ photoNo: '', fileName: '', chapter: '', defectKey: '', uploader: '林砚' })
const signForm = reactive({ photoNo: '', signer: '祁连山', conclusion: '合格', signedNo: '' })
const archiveActor = reactive({ send: '林砚', accept: '孟秋', reopen: '林砚', recover: '孟秋', confirm: '孟秋' })

const opinions = computed<any[]>(() => detail.value?.['意见视图'] || detail.value?.['意见条目'] || [])
const photos = computed<any[]>(() => detail.value?.['照片证据'] || [])
const checklist = computed<any[]>(() => detail.value?.['材料清单状态'] || detail.value?.['材料清单'] || [])
const unsignedPhotos = computed<any[]>(() => photos.value.filter((p) => p['签验状态'] === '仅上传'))
const archive = computed<any | null>(() => bundle.value?.archives?.[0] || null)
const readiness = computed<any | null>(() => bundle.value?.readiness || null)
const chapterEntries = computed<[string, any][]>(() => Object.entries(readiness.value?.photo_by_chapter || {}))

async function load() {
  loading.value = true
  notice.value = null
  try {
    const order = await fetchOrderDetail(props.orderId)
    detail.value = order
    mode.value = order['处理方式'] || '共同核验'
    actor.value = order['领办人'] || order['章节负责人'] || '林砚'
    textForm.submitter = order['领办人'] || order['章节负责人'] || '林砚'
    photoForm.uploader = order['领办人'] || order['章节负责人'] || '林砚'
    photoForm.chapter = order['章节编号'] || ''
    photoForm.defectKey = order['缺陷标识'] || ''
    const reportNo = String(order['报告编号'] || '')
    if (reportNo) {
      try {
        bundle.value = await fetchScenario(reportNo)
      } catch {
        bundle.value = null
      }
    }
  } catch (error) {
    notice.value = { ok: false, text: error instanceof Error ? error.message : '工作单详情加载失败' }
  } finally {
    loading.value = false
  }
}

async function runOrderAction(action: string, extra: Record<string, unknown> = {}) {
  if (!detail.value) return
  busy.value = action
  notice.value = null
  try {
    const res = await postWorkflowAction('rectification_order', Number(detail.value.id), action, extra)
    notice.value = { ok: !!res.ok, text: res.message || (res.ok ? '操作完成' : '操作未通过') }
    await load()
    emit('changed')
  } catch (error) {
    notice.value = { ok: false, text: error instanceof Error ? error.message : '操作失败' }
  } finally {
    busy.value = ''
  }
}

async function runArchiveAction(action: string, operator: string) {
  if (!archive.value) return
  busy.value = action
  notice.value = null
  try {
    const res = await postWorkflowAction('data_archive', Number(archive.value.id), action, { operator })
    notice.value = { ok: !!res.ok, text: res.message || (res.ok ? '操作完成' : '操作未通过') }
    await load()
    emit('changed')
  } catch (error) {
    notice.value = { ok: false, text: error instanceof Error ? error.message : '归档操作失败' }
  } finally {
    busy.value = ''
  }
}

function claim() {
  void runOrderAction('领办', { operator: actor.value || detail.value?.['章节负责人'] })
}

function setMode(next: string) {
  void runOrderAction('设置处理方式', { 处理方式: next, operator: actor.value })
}

function submitText() {
  if (!textForm.content.trim()) {
    notice.value = { ok: false, text: '请先填写改正文字说明内容' }
    return
  }
  void runOrderAction('提交文字材料', {
    operator: textForm.submitter,
    标题: textForm.title,
    内容: textForm.content,
    ...(textForm.opinionNo ? { 意见编号: textForm.opinionNo } : {}),
  }).then(() => {
    textForm.content = ''
  })
}

function uploadPhoto() {
  void runOrderAction('上传复验照片', {
    operator: photoForm.uploader,
    ...(photoForm.photoNo ? { 照片编号: photoForm.photoNo } : {}),
    ...(photoForm.fileName ? { 文件名: photoForm.fileName } : {}),
    ...(photoForm.chapter ? { 章节编号: photoForm.chapter } : {}),
    ...(photoForm.defectKey ? { 缺陷标识: photoForm.defectKey } : {}),
  })
}

function signPhoto() {
  void runOrderAction('复验签认', {
    复验人: signForm.signer,
    复验结论: signForm.conclusion,
    ...(signForm.photoNo ? { 照片编号: signForm.photoNo } : {}),
    ...(signForm.signedNo ? { 签署照片编号: signForm.signedNo } : {}),
  })
}

function submitBasis() {
  if (!basisNote.value.trim()) {
    notice.value = { ok: false, text: '请填写办结依据说明' }
    return
  }
  void runOrderAction('提交办结依据', { operator: actor.value, 办结说明: basisNote.value }).then(() => {
    basisNote.value = ''
  })
}

function closeOrder() {
  void runOrderAction('办结', { operator: actor.value })
}

function reopenOpinions(opinionNo: string) {
  void runOrderAction('重新打开意见', opinionNo ? { operator: actor.value, 意见编号: opinionNo } : { operator: actor.value })
}

function archiveAction(action: string, operator: string, _role: string) {
  void runArchiveAction(action, operator)
}

onMounted(load)
watch(() => props.orderId, () => {
  void load()
})
</script>

<style scoped>
.rect-panel { display: flex; flex-direction: column; gap: 12px; text-align: left; }
.rp-hint { color: var(--muted, #50665e); font-size: 12px; margin: 4px 0; }
.rp-notice { padding: 10px 12px; border-radius: 8px; font-size: 13px; border: 1px solid; }
.rp-notice.ok { background: #e9f5ec; border-color: #9cc7a6; color: #166534; }
.rp-notice.err { background: #fdeceb; border-color: #f0b4ae; color: #b42318; }
.rp-card { border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 14px; background: #fbfdfb; }
.rp-card h4 { margin: 0 0 10px; font-size: 15px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.rp-card h5 { margin: 10px 0 6px; font-size: 14px; }
.rp-head-row { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.rp-head-actions { display: flex; gap: 8px; align-items: flex-end; flex-wrap: wrap; }
.rp-meta { font-size: 12px; color: var(--muted, #50665e); margin: 3px 0; line-height: 1.6; }
.rp-status { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; font-weight: 700; background: #e6ede7; color: #344e40; }
.rp-status[data-status='处理中'], .rp-status[data-status='待核验'] { background: #dbeafe; color: #1e40af; }
.rp-status[data-status='已办结'], .rp-status[data-status='已签验'] { background: #dcfce7; color: #166534; }
.rp-status[data-status='仅上传'], .rp-status[data-status='待领办'], .rp-status[data-status='待分派'] { background: #fef3c7; color: #92400e; }
.rp-tag { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 11px; background: #eef2f0; color: #344e40; }
.rp-tag.warn { background: #fdeceb; color: #b42318; }
.rp-mode-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 10px; font-size: 13px; }
.btn.small { min-height: auto; padding: 4px 10px; font-size: 12px; }
.rp-inline-field { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--muted, #50665e); }
.rp-inline-field input { width: 110px; padding: 6px 8px; border: 1px solid #9eafa4; border-radius: 6px; font: inherit; }
.rp-checklist { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 10px; }
.rp-check-item { display: flex; gap: 8px; align-items: flex-start; border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 8px 10px; background: #fff; }
.rp-check-item[data-done='true'] { border-color: #9cc7a6; background: #f4faf5; }
.rp-check-icon { font-size: 16px; color: #708c70; }
.rp-form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.rp-form { border: 1px dashed var(--border, #cfdbd5); border-radius: 8px; padding: 10px; margin: 0; display: flex; flex-direction: column; gap: 8px; background: #fff; }
.rp-form legend { font-size: 13px; font-weight: 700; padding: 0 6px; color: #173c32; }
.rp-form input, .rp-form textarea, .rp-form select { width: 100%; border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 9px; font: inherit; font-size: 13px; }
.rp-form-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.rp-form-row input, .rp-form-row select { flex: 1 1 120px; min-width: 110px; }
.rp-form-row .btn { flex: 0 0 auto; }
.rp-opinion-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.rp-opinion { border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 10px; background: #fff; display: flex; flex-direction: column; gap: 6px; }
.rp-opinion header { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.rp-original { font-size: 13px; line-height: 1.7; background: #f6f8f5; border-left: 3px solid #708c70; padding: 8px 10px; border-radius: 0 6px 6px 0; margin: 0; }
.rp-original label { color: #173c32; font-weight: 700; }
.rp-trace { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.rp-trace-title { font-size: 12px; color: var(--muted, #50665e); }
.rp-chip { display: inline-block; padding: 1px 8px; border-radius: 10px; background: #e6ede7; color: #344e40; font-size: 11px; }
.rp-chip.signed { background: #dcfce7; color: #166534; }
.rp-opinion .reopen { color: #92400e; }
.rp-table-scroll { overflow-x: auto; border: 1px solid var(--border, #cfdbd5); border-radius: 8px; margin-bottom: 10px; }
.rp-photo-table { font-size: 12px; }
.rp-ok-text { color: #166534; font-weight: 700; }
.rp-err-text { color: #b42318; font-weight: 700; }
.rp-archive-card { border-color: #b9c9bd; background: #f7faf7; }
.rp-archive-state { display: flex; gap: 16px; flex-wrap: wrap; font-size: 13px; margin-bottom: 8px; }
.rp-readiness { border-radius: 8px; padding: 10px; background: #fff; border: 1px solid var(--border, #cfdbd5); margin-bottom: 10px; }
.rp-blockers { margin: 6px 0; padding-left: 18px; color: #b42318; font-size: 12.5px; line-height: 1.7; }
.rp-chapter-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
.rp-chapter { border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 8px 10px; background: #fbfdfb; font-size: 12px; }
.rp-chapter ul { margin: 6px 0 0; padding-left: 16px; line-height: 1.7; }
.rp-archive-actions { margin-top: 8px; }
.rp-basis { border-top: 1px dashed var(--border, #cfdbd5); margin-top: 10px; padding-top: 8px; }
.rp-basis-items { margin: 6px 0; padding-left: 18px; font-size: 12.5px; line-height: 1.8; }
.rp-timeline { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.rp-timeline li { display: grid; grid-template-columns: 150px 90px 130px 1fr; gap: 8px; font-size: 12px; line-height: 1.6; border-bottom: 1px solid #eef2f0; padding-bottom: 6px; }
.rp-tl-time { color: var(--muted, #50665e); font-family: monospace; }
.rp-tl-actor { font-weight: 700; }
.rp-tl-action { color: #175849; font-weight: 700; }
.rp-tl-detail { color: #374151; }
@media (max-width: 900px) {
  .rp-checklist, .rp-form-grid, .rp-opinion-grid { grid-template-columns: 1fr; }
  .rp-timeline li { grid-template-columns: 1fr; gap: 2px; }
}
</style>
