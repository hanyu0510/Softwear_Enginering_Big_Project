import { computed, onScopeDispose, ref, watch } from 'vue'
import { session } from '../api/session'
import { fetchRecommendation } from '../api/recommendation'
import {
  createVisualization, fetchVisualization, fetchVisualizationHistory, composeVisualization,
} from '../api/outfitVisualization'
import {
  buildVisualization, canCompose, matchesTask, statusLabels,
  creationStyles, unavailable, visualizationError, waiting,
} from '../visualization'

const pageSize = 8
const firstStyle = 'OUTFIT_COLLAGE'

// Store only the last task reference or the unresolved intent. Never replay a POST on mount.
function readRecord(key) {
  try { return JSON.parse(sessionStorage.getItem(key)) } catch { return null }
}

export function useVisualization(props) {
  const open = ref(false)
  const screen = ref('generate')
  const style = ref(firstStyle)
  const plan = ref(null)
  const task = ref(null)
  const list = ref([])
  const page = ref(1)
  const pages = ref(1)
  const problem = ref('')
  const notice = ref('')
  const busy = ref('')
  const pending = ref(null)
  const viewId = ref('')
  const owner = computed(() => session.user?.id)
  const key = computed(() => JSON.stringify(['yida.visual', owner.value, props.result?.id]))
  const blocked = computed(() => !owner.value ? '请先登录。' : unavailable(plan.value, style.value))
  const writing = computed(() => ['create', 'compose'].includes(busy.value))
  let request, timer, started, interval

  function stop() {
    clearTimeout(timer)
    request?.abort()
    request = null
    busy.value = ''
  }

  function reset() {
    stop()
    task.value = pending.value = null
    problem.value = notice.value = viewId.value = ''
  }

  function remember(record) {
    try {
      const records = readRecord(key.value) || {}
      if (record) records[style.value] = record
      else delete records[style.value]
      sessionStorage.setItem(key.value, JSON.stringify(records))
      return true
    } catch {
      problem.value = '请允许浏览器保存本次请求标识，以免重复生成。'
      return false
    }
  }

  // One in-flight operation per drawer. A response from a closed view cannot update another.
  async function run(type, action) {
    stop()
    const current = (request = new AbortController())
    const timeout = setTimeout(() => current.abort(), 30000)
    busy.value = type
    problem.value = ''
    try {
      const result = await action(current.signal)
      if (request !== current) return
      if (current.signal.aborted) throw Error('请求超时')
      return result
    } catch (e) {
      if (request !== current) return
      const uncertain = current.signal.aborted || !e.status || e.status >= 500 ||
        [408, 409].includes(e.status) || e.kind === 'protocol' || e.status < 400
      if (type === 'create' && !uncertain) {
        remember(task.value ? { id: task.value.taskId } : null)
        pending.value = null
      }
      problem.value = current.signal.aborted ? '请求超时，请稍后核对。' : visualizationError(e, type)
    } finally {
      clearTimeout(timeout)
      if (request === current) busy.value = ''
    }
  }

  function schedule() {
    clearTimeout(timer)
    if (!open.value || document.hidden || !waiting(task.value) || problem.value) return
    if (Date.now() - started > 180000) {
      problem.value = '等待时间较长，已暂停查询。稍后可在效果图历史中查看。'
      return
    }
    timer = setTimeout(() => readTask(false), interval)
    interval = Math.min(interval + 1000, 5000)
  }

  function accept(value, restart) {
    if (!value || !value.taskId || !Object.hasOwn(statusLabels, value.status) ||
      (viewId.value && value.taskId !== viewId.value) ||
      (screen.value === 'generate' && !matchesTask(value, buildVisualization(plan.value, style.value)))) {
      problem.value = '无法核对任务和衣物信息，请从效果图历史核查。'
      return
    }
    viewId.value = value.taskId
    task.value = value
    if (screen.value === 'generate') {
      pending.value = null
      remember({ id: value.taskId })
    }
    if (value.reused) notice.value = '已复用已有任务'
    if (restart) { started = Date.now(); interval = 2000 }
    schedule()
  }

  async function readTask(restart = true) {
    const result = await run('detail', signal => fetchVisualization(viewId.value, signal))
    if (result) accept(result, restart)
  }

  function choose(next) {
    if (!creationStyles.includes(next)) return
    if (writing.value) return
    const unavailableService = !plan.value?.recommendationVersion && problem.value
    reset()
    if (unavailableService) problem.value = unavailableService
    style.value = next
    if (blocked.value) return
    const record = readRecord(key.value)?.[next]
    if (record?.id) {
      viewId.value = record.id
      readTask()
    } else if (record?.key) pending.value = record
  }

  async function generatePanel() {
    if (!props.result || writing.value) return
    reset()
    screen.value = 'generate'
    open.value = true
    plan.value = props.result
    style.value = firstStyle
    if (!plan.value.id || !plan.value.recommendationVersion || !plan.value.items?.length ||
      plan.value.items.some(i => !i.id || !i.source || i.available == null)) {
      const fresh = await run('plan', signal => fetchRecommendation(props.result.id, signal))
      if (!fresh) return
      if (fresh.id !== props.result.id) {
        problem.value = '推荐编号不匹配，请重新打开推荐。'
        return
      }
      plan.value = fresh
      if (!fresh.recommendationVersion) {
        // B5 lacks both the version and the collection. Only a collection 404 confirms absence.
        await run('history', signal => fetchVisualizationHistory(1, 1, signal))
        return
      }
    }
    choose(style.value)
  }

  async function submit() {
    if (!creationStyles.includes(style.value) || task.value?.style === 'PIXEL_AVATAR') return
    if (!open.value || screen.value !== 'generate' || busy.value || blocked.value ||
      waiting(task.value) || (viewId.value && !task.value)) return
    const old = pending.value
    const body = buildVisualization(plan.value, style.value, old?.force ?? !!task.value)
    const fingerprint = JSON.stringify(body)
    if (old && old.fingerprint !== fingerprint) {
      problem.value = '原请求与当前搭配不一致，请先查看历史。'
      return
    }
    const intent = old || { key: crypto.randomUUID(), force: body.forceRegenerate, fingerprint }
    if (!remember(intent)) return
    pending.value = intent
    notice.value = ''
    const result = await run('create', signal => createVisualization(body, intent.key, signal))
    if (result) {
      viewId.value = ''
      accept(result, true)
    }
  }

  async function history(number = 1) {
    if (writing.value) return
    reset()
    screen.value = 'history'
    open.value = true
    page.value = number
    list.value = []
    const result = await run('history', signal => fetchVisualizationHistory(number, pageSize, signal))
    if (!result) return
    if (!Array.isArray(result.list)) { problem.value = '无法读取历史记录。'; return }
    pages.value = Math.max(1, Math.ceil(result.total / pageSize))
    list.value = result.list
  }

  function showTask(id) {
    reset()
    screen.value = 'detail'
    viewId.value = id
    readTask()
  }

  async function compose() {
    if (busy.value || !canCompose(task.value) || pending.value) return
    notice.value = ''
    const result = await run('compose', signal => composeVisualization(task.value.taskId, signal))
    if (result) {
      accept(result, false)
      if (!problem.value) notice.value = '已重新排版，未生成新人物'
    }
  }

  function visibility() {
    if (document.hidden) clearTimeout(timer)
    else if (!busy.value) schedule()
  }
  watch(open, value => {
    if (value) document.addEventListener('visibilitychange', visibility)
    else {
      document.removeEventListener('visibilitychange', visibility)
      reset()
      list.value = []
      plan.value = null
    }
  }, { flush: 'sync' })
  watch([owner, () => props.result?.id, () => props.result?.recommendationVersion], () => {
    open.value = false
  }, { flush: 'sync' })
  onScopeDispose(() => {
    stop()
    document.removeEventListener('visibilitychange', visibility)
  })

  return { open, screen, style, plan, task, list, page, pages, problem, notice, busy, pending,
    viewId, blocked, writing, choose, generatePanel, submit, history, showTask, readTask, compose }
}
