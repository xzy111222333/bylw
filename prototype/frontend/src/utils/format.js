const COURSE_META_KEY = 'jiaoyantai_course_meta_v1'
const CLASS_SCHED_KEY = 'jiaoyantai_class_sched_v1'
const USER_PREF_KEY = 'jiaoyantai_user_pref_v1'

function readJsonStore(key) {
  try {
    const raw = localStorage.getItem(key)
    return raw ? JSON.parse(raw) : {}
  } catch {
    return {}
  }
}

function writeJsonStore(key, data) {
  try {
    localStorage.setItem(key, JSON.stringify(data))
  } catch {
    // Ignore storage quota errors
  }
}

export function formatDateTime(value) {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) {
    return String(value).replace('T', ' ').slice(0, 16)
  }
  const pad = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const BEHAVIOR_RULES = [
  { id: 'B01', name: '缺少或未完成', re: /缺[少失]|未[插设添填提启用给做加分生]|没有[插设添填提启用做加分生]|漏|无页码|无目录|空白/ },
  { id: 'B03', name: '内容/参数不符', re: /应为|要求为|字号|磅|厘米|颜色|双线|格式|日期|公式|函数|写反|错误|不对|不符|保留\d+位|排序|名称|文字|数值|类型|边框|线型|页边距|装订线/ },
  { id: 'B04', name: '位置/范围不符', re: /居中|对齐|位置|范围|区域|只[有用应在]|仅|未全部|顶端|底端|奇数页|偶数页|首页|分节|链接到前一节|取消链接|跨页|独立/ },
  { id: 'B05', name: '实现方法不符', re: /手[工打动]|代替|空格|回车|自定义序列|自动|样式|母版/ },
  { id: 'B02', name: '多余或重复', re: /多[余出写]|重复|保留默认/ },
  { id: 'B06', name: '整体/复合偏差', re: /整体|全部未|较多|多处/ },
]

export function classifyBehaviorLabel(rawText) {
  const text = String(rawText || '').trim()
  if (!text) return '其他偏差'
  for (const r of BEHAVIOR_RULES) {
    if (text === r.name || text.startsWith(r.id)) return r.name
  }
  const prefix = text.split(/[：:]/)[0]
  if (prefix && prefix.length <= 10) {
    const matched = BEHAVIOR_RULES.find(r => r.name.includes(prefix) || prefix.includes(r.name.slice(0, 2)))
    if (matched) return matched.name
  }
  for (const r of BEHAVIOR_RULES) {
    if (r.re.test(text)) return r.name
  }
  return '其他偏差'
}

export function aggregateNatureDonut(rawList) {
  if (!Array.isArray(rawList) || !rawList.length) return []
  const alreadyCompact = rawList.length <= 7 && rawList.every(x => String(x.name || '').length <= 12)
  if (alreadyCompact) {
    return rawList.map(x => ({ id: x.id || x.name, name: x.name, value: Number(x.value || 0) }))
  }
  const buckets = new Map()
  for (const item of rawList) {
    const label = classifyBehaviorLabel(item.name || item.id)
    buckets.set(label, (buckets.get(label) || 0) + Number(item.value || 0))
  }
  return Array.from(buckets.entries())
    .map(([name, value]) => ({ id: name, name, value }))
    .sort((a, b) => b.value - a.value)
    .slice(0, 6)
}

export function aggregateTrendSeries(rawSeries, batchCount) {
  if (!Array.isArray(rawSeries) || !rawSeries.length) return []
  const alreadyCompact = rawSeries.length <= 6 && rawSeries.every(s => String(s.name || '').length <= 12)
  if (alreadyCompact) return rawSeries
  const buckets = new Map()
  for (const s of rawSeries) {
    const label = classifyBehaviorLabel(s.name)
    const prev = buckets.get(label) || new Array(batchCount).fill(0)
    const vals = Array.isArray(s.data) ? s.data : []
    for (let i = 0; i < batchCount; i++) {
      prev[i] = (prev[i] || 0) + Number(vals[i] || 0)
    }
    buckets.set(label, prev)
  }
  return Array.from(buckets.entries())
    .map(([name, data]) => ({ name, data, total: data.reduce((a, b) => a + b, 0) }))
    .sort((a, b) => b.total - a.total)
    .slice(0, 5)
    .map(({ name, data }) => ({ name, data }))
}

export function analysisStatusMeta(status) {
  const map = {
    analyzed: { label: '已分析', cls: 'pill-green' },
    completed: { label: '已分析', cls: 'pill-green' },
    unanalyzed: { label: '待分析', cls: 'pill-slate' },
    stale: { label: '待重分析', cls: 'pill-amber' },
    failed: { label: '分析失败', cls: 'pill-red' },
    running: { label: '分析中', cls: 'pill-blue' },
    queued: { label: '排队中', cls: 'pill-slate' },
  }
  return map[status] || { label: status ? String(status) : '待分析', cls: 'pill-slate' }
}

export function formatDeductionTag(raw) {
  const s = String(raw || '').trim()
  if (!s) return ''
  if (/^-?\d+(?:\.\d+)?$/.test(s)) {
    const n = Math.abs(Number(s))
    return `扣${n}分`
  }
  return s.length > 14 ? s.slice(0, 14) + '…' : s
}

export function splitKnowledgeTags(raw) {
  const text = String(raw || '').trim()
  if (!text) return []
  return text.split(/[、,，;；]/).map(s => s.trim()).filter(Boolean)
}

export function getCourseMeta(course) {
  if (!course) {
    return { start_date: '', end_date: '', total_weeks: 16, schedule_note: '', archived: false, currentWeek: null, progressPct: 0, weekLabel: '' }
  }
  const store = readJsonStore(COURSE_META_KEY)
  const local = store[String(course.id)] || {}
  const start_date = course.start_date || local.start_date || (course.is_demo ? '2026-09-07' : '')
  const end_date = course.end_date || local.end_date || (course.is_demo ? '2026-12-27' : '')
  const total_weeks = Number(course.total_weeks || local.total_weeks || 16)
  const schedule_note = course.schedule_note || local.schedule_note || (course.is_demo ? '周四 3–4 节 · 公共机房' : '')
  const archived = Boolean(course.archived ?? local.archived ?? false)

  let currentWeek = null
  let progressPct = 0
  let weekLabel = ''
  if (start_date) {
    const startMs = new Date(`${start_date}T00:00:00`).getTime()
    const nowMs = Date.now()
    if (!Number.isNaN(startMs)) {
      const diffWeeks = Math.floor((nowMs - startMs) / (7 * 86400 * 1000)) + 1
      if (diffWeeks < 1) {
        currentWeek = 0
        weekLabel = '尚未开课'
      } else if (diffWeeks > total_weeks) {
        currentWeek = total_weeks
        progressPct = 100
        weekLabel = `已结课（共 ${total_weeks} 周）`
      } else {
        currentWeek = diffWeeks
        progressPct = Math.round((diffWeeks / Math.max(1, total_weeks)) * 100)
        weekLabel = `第 ${diffWeeks} / ${total_weeks} 周`
      }
    }
  }
  return { start_date, end_date, total_weeks, schedule_note, archived, currentWeek, progressPct, weekLabel }
}

export function saveCourseMeta(courseId, meta) {
  if (!courseId) return
  const store = readJsonStore(COURSE_META_KEY)
  store[String(courseId)] = { ...(store[String(courseId)] || {}), ...meta }
  writeJsonStore(COURSE_META_KEY, store)
}

export function getClassSchedule(classObj) {
  if (!classObj) return ''
  if (classObj.schedule_time) return classObj.schedule_time
  const store = readJsonStore(CLASS_SCHED_KEY)
  if (store[classObj.id]) return store[classObj.id]
  if (classObj.id === 'CLS-THU') return '周四 3–4 节'
  if (classObj.id === 'CLS-EXP') return '周五 5–6 节'
  return ''
}

export function saveClassSchedule(classId, scheduleTime) {
  if (!classId) return
  const store = readJsonStore(CLASS_SCHED_KEY)
  store[classId] = String(scheduleTime || '').trim()
  writeJsonStore(CLASS_SCHED_KEY, store)
}

export function getUserPrefs(username = 'default') {
  const store = readJsonStore(USER_PREF_KEY)
  return {
    department: '计算机基础教研室',
    default_caliber: 'predicted',
    ...(store[username] || {}),
  }
}

export function saveUserPrefs(username, prefs) {
  const store = readJsonStore(USER_PREF_KEY)
  store[username || 'default'] = { ...(store[username || 'default'] || {}), ...prefs }
  writeJsonStore(USER_PREF_KEY, store)
}
