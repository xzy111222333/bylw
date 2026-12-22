// Pure frontend helpers for multi-method taxonomy induction workspace.
// Keeps all comment content in memory only; never writes raw comments to localStorage.

function family(key, name, short, definitions) {
  return {
    key, label: `${key} ${name}`, short,
    routes: definitions.map(([id, title, params]) => ({
      id, name: title, fullName: `${id} ${title}`, family: name,
      localDiscovery: key === 'A' || key === 'B', params,
    })),
  }
}

export const INDUCTION_FAMILIES = [
  family('A', '词汇统计与主题发现', '词汇统计', [
    ['A1', 'TF-IDF + K-means', ['lexical_features', 'k', 'seed']],
    ['A2', 'NMF 主题分解', ['lexical_features', 'k', 'seed']],
  ]),
  family('B', '语义表示与聚类发现', '语义发现', [
    ['B1', 'BGE 向量 + K-means', ['k', 'seed']],
    ['B2', 'BGE + BERTopic', ['seed']],
  ]),
  family('C', '大语言模型驱动建类', 'LLM 建类', [
    ['C1', '直接归纳', ['prompt', 'window']],
    ['C2', 'TnT-LLM 迭代建类', ['window', 'batch', 'seed']],
    ['C3', 'TopicGPT 适配', ['window', 'batch']],
    ['C4', '工具辅助建类智能体', ['window', 'batch', 'steps']],
  ]),
  family('D', '跨机制融合建类', '融合建类', [
    ['D1', '语义增强与证据修订', ['window', 'batch', 'k', 'seed', 'ablation']],
  ]),
]

export const ALL_INDUCTION_ROUTES = INDUCTION_FAMILIES.flatMap(f => f.routes)
export const ROUTE_ORDER = ALL_INDUCTION_ROUTES.map(r => r.id)
export const ROUTE_MAP = Object.fromEntries(ALL_INDUCTION_ROUTES.map(r => [r.id, r]))

export function routeMeta(routeId) {
  return ROUTE_MAP[routeId] || {
    id: routeId,
    name: routeId,
    fullName: routeId,
    family: '建类路线',
    localDiscovery: false,
    needsLlmForNaming: true,
    defaultParams: {},
    paramFields: [],
  }
}

export function axisLabel(axis) {
  if (axis === 'knowledge') return '课程知识点'
  if (axis === 'behavior') return '错误表现'
  if (axis === 'both') return '双轴'
  return axis || '未指定'
}

export function moduleScopeLabel(mod) {
  if (!mod || mod === 'all' || mod === 'ALL') return '跨模块'
  return mod
}

export function runStateMeta(state) {
  const map = {
    succeeded: { label: '已完成', cls: 'pill-green' },
    completed: { label: '已完成', cls: 'pill-green' },
    partial: { label: '部分产物', cls: 'pill-amber' },
    running: { label: '执行中', cls: 'pill-blue' },
    queued: { label: '排队中', cls: 'pill-slate' },
    planned: { label: '待后端执行', cls: 'pill-slate' },
    failed: { label: '失败', cls: 'pill-red' },
    cancelled: { label: '已取消', cls: 'pill-slate' },
    reconciling: { label: '待核账', cls: 'pill-amber' },
  }
  return map[state] || { label: state || '未知', cls: 'pill-slate' }
}

export function isMixedCategory(cat) {
  const text = `${cat?.name || ''} ${cat?.definition || ''}`
  return /混杂|混合了|包含.{0,4}类操作|多类操作/.test(text)
}

function charBigrams(text) {
  const clean = String(text || '').replace(/[\s\p{P}\p{S}]/gu, '')
  const set = new Set()
  const chars = Array.from(clean)
  for (let i = 0; i < chars.length - 1; i++) {
    set.add(chars[i] + chars[i + 1])
  }
  if (!set.size && chars.length) set.add(chars[0])
  return set
}

function diceSimilarity(a, b) {
  if (!a.size || !b.size) return 0
  let inter = 0
  for (const x of a) if (b.has(x)) inter += 1
  return (2 * inter) / (a.size + b.size)
}

export function computeRunStats(run) {
  const categories = Array.isArray(run?.categories) ? run.categories : []
  const memberships = Array.isArray(run?.memberships) ? run.memberships : []
  const totalUnits = memberships.length
  const assignedUnits = memberships.filter(m => m.status === 'assigned' && m.category_id).length
  const noiseUnits = memberships.filter(m => m.status === 'noise').length
  const uncoveredUnits = Math.max(0, totalUnits - assignedUnits)
  const singletonCount = categories.filter(c => (c.members?.length || 0) === 1).length
  const mixed = run?.quality?.items?.filter(it => it.type === 'mixed')
  const mixedCount = mixed ? mixed.length : categories.filter(isMixedCategory).length
  const maxMembers = categories.reduce((acc, c) => Math.max(acc, c.members?.length || 0), 0)
  const maxShare = assignedUnits > 0 ? maxMembers / assignedUnits : null
  const coverage = totalUnits > 0 ? assignedUnits / totalUnits : null

  return {
    categoryCount: categories.length,
    totalUnits,
    assignedUnits,
    uncoveredUnits,
    noiseUnits,
    singletonCount,
    mixedCount,
    maxShare,
    coverage,
  }
}

export function computeDiagnostics(run, snapshot) {
  if (run?.quality?.items) return run.quality.items.map(it => ({
    ...it, cls: { high:'pill-red', medium:'pill-amber', low:'pill-slate' }[it.priority],
  }))
  const categories = Array.isArray(run?.categories) ? run.categories : []
  const memberships = Array.isArray(run?.memberships) ? run.memberships : []
  const records = snapshot?.records || {}
  const unitById = new Map((snapshot?.units || []).map(u => [u.id, u]))
  const items = []

  const cats = new Map(categories.map(c => [c.id, c]))
  const byUnit = new Map()
  const members = new Map(categories.map(c => [c.id, new Set(c.members || [])]))
  const parents = new Set(categories.map(c => c.parent_id))
  const add = (c, type, label, cls, detail, extra = {}) => items.push({
    id: `${type}-${items.length}`, type, label, cls, detail,
    categoryId: c?.id, categoryName: c?.name, ...extra,
  })
  const gap = (c, unitId, detail) => add(c, 'evidence_gap', '证据异常', 'pill-red', detail, { unitId })
  const assigned = new Set()
  for (const m of memberships) {
    const c = cats.get(m.category_id)
    if (byUnit.has(m.unit_id)) gap(c, m.unit_id, '同一单元存在多条归属记录')
    byUnit.set(m.unit_id, m)
    if (m.status === 'assigned' && c) {
      assigned.add(m.unit_id)
      if (!members.get(c.id).has(m.unit_id)) gap(c, m.unit_id, '归属表指向此类，但成员表未收录')
    }
  }

  for (const c of categories) {
    const ids = members.get(c.id)
    const count = ids.size
    if (!count && !parents.has(c.id)) gap(c, null, '没有关联原文问题')
    if (count !== c.members?.length) gap(c, null, '成员清单不完整或有重复')
    const first = ids.values().next().value
    if (count === 1) add(c, 'singleton', '单例', 'pill-blue', '仅有 1 条问题支持', { unitId: first })
    if (count && count <= 2) {
      const record = unitById.get(first)?.record_id
      const oneRecord = record && [...ids].every(id => unitById.get(id)?.record_id === record)
      if (count === 1 || oneRecord) add(c, 'fine', '疑似过细', 'pill-blue',
        count === 1 ? '仅 1 条问题，核对是否为独立的低频类别' : '仅 2 条问题且来自同一评语，核对是否过度细分', { unitId: first })
    }
    if (count >= 4 && assigned.size && count >= assigned.size / 2 && count <= assigned.size) {
      add(c, 'broad', '疑似过宽', 'pill-amber', `${count} / ${assigned.size} 条已归类问题集中于此，核对是否需细分`)
    }

    // A lexical outlier shares no two-character phrase with any other member.
    const terms = new Map()
    const freq = new Map()
    for (const uid of ids) {
      const m = byUnit.get(uid)
      if (m?.category_id !== c.id || m?.status !== 'assigned') gap(c, uid, '成员与归属表不一致')
      const text = unitById.get(uid)?.text
      if (count < 3 || !text) continue
      const grams = charBigrams(text)
      if (grams.size < 2) continue
      terms.set(uid, grams)
      for (const g of grams) freq.set(g, (freq.get(g) || 0) + 1)
    }
    let isolated = 0
    let example
    for (const [uid, grams] of terms) {
      let shared = false
      for (const g of grams) if (freq.get(g) > 1) { shared = true; break }
      if (!shared) { isolated++; example = uid }
    }
    if (isMixedCategory(c) || (terms.size >= 3 && isolated >= terms.size / 2)) {
      add(c, 'mixed', '疑似混杂', 'pill-amber', isMixedCategory(c)
        ? '名称或定义提示多类操作，核对成员是否同类'
        : `${terms.size} 条可比原文中，${isolated} 条与其余成员无共同连续双字`, { unitId: example })
    }
  }

  const names = categories.map(c => c.name?.trim().toLowerCase())
  const grams = categories.map(c => charBigrams(`${c.definition || ''} ${c.include || ''}`))
  const nameGrams = names.map(charBigrams)
  const frequency = new Map()
  for (const set of grams) for (const g of set) frequency.set(g, (frequency.get(g) || 0) + 1)
  // Common handbook boilerplate is not evidence of overlapping boundaries.
  for (const set of grams) {
    for (const g of set) if (frequency.get(g) > Math.max(2, categories.length / 2)) set.delete(g)
  }
  for (let i = 0; i < categories.length; i++) {
    for (let j = i + 1; j < categories.length; j++) {
      if (!categories[i].members?.length || !categories[j].members?.length) continue
      const same = names[i] && names[i] === names[j]
      const nameSim = diceSimilarity(nameGrams[i], nameGrams[j])
      const ruleSim = diceSimilarity(grams[i], grams[j])
      if (!same && nameSim < 0.65 && ruleSim < 0.55) continue
      const peer = categories[j]
      const similarity = Math.round(Math.max(nameSim, ruleSim) * 100)
      add(categories[i], 'overlap', '疑似重复', 'pill-violet',
        `与「${peer.name}」${same ? '同名' : `${nameSim >= ruleSim ? '名称' : '定义和纳入条件'}双字重合度为 ${similarity}%`}`,
        { peerCategoryId: peer.id, peerCategoryName: peer.name, similarity })
    }
  }

  const check = new Set(byUnit.keys())
  for (const ids of members.values()) for (const uid of ids) check.add(uid)
  if (!run?.state || ['succeeded', 'completed', 'partial'].includes(run.state)) {
    for (const u of unitById.values()) {
      if (['candidate', 'confirmed'].includes(u.status) && inModule(run, u)) check.add(u.id)
    }
  }
  for (const uid of check) {
    const u = unitById.get(uid)
    const m = byUnit.get(uid)
    const c = cats.get(m?.category_id)
    if (!assigned.has(uid)) {
      const noise = m?.status === 'noise'
      add(null, 'uncovered', noise ? '离群' : '遗漏', 'pill-slate',
        !m ? '未返回归属记录' : noise ? '聚类标记为噪声' : '未分配到有效类别',
        { unitId: uid, categoryName: u?.text || m?.evidence || uid, status: noise ? 'noise' : 'uncovered' })
    }
    if (!u?.text) { gap(c, uid, '快照缺少问题原文'); continue }
    const full = records[u.record_id]
    if (typeof full !== 'string' || !full) gap(c, uid, '缺少完整评语')
    else {
      const chars = Array.from(full)
      if (!Number.isInteger(u.start) || !Number.isInteger(u.end) || u.start < 0 || u.end <= u.start || u.end > chars.length || chars.slice(u.start, u.end).join('') !== u.text) {
        gap(c, uid, '码点区间缺失或与原文不符')
      }
    }
    if (assigned.has(uid) && m.evidence !== u.text) gap(c, uid, '归属证据缺失或与快照不符')
  }
  return items
}

// Only original evidence is distributed for independent coding, never predicted labels.
export function referenceTemplate(units, axis, module) {
  return {
    axis, module, independent_human: false,
    assignments: units.map(({ id, record_id, start, end, text }) => ({ unit_id:id, record_id, start, end, text, category_id:'' })),
  }
}

export function parseReference(data, units, axis, module) {
  if (data?.independent_human !== true) throw new Error('仅接受独立人工标注，请核实 independent_human')
  const source = new Map(units.map(u => [u.id, u]))
  if (data.axis !== axis || data.module !== module || !Array.isArray(data.assignments) ||
      data.assignments.length !== source.size || source.size < 2) throw new Error('参考维度、模块或样本数不匹配')
  const labels = new Map()
  for (const row of data.assignments) {
    const unit = source.get(row?.unit_id)
    if (!unit || labels.has(unit.id) || ['record_id','start','end','text'].some(k => unit[k] !== row[k])) {
      throw new Error('样本重复、来源或证据不匹配')
    }
    if (typeof row.category_id !== 'string' || !row.category_id.trim()) throw new Error('每个样本须有一个人工类别编号')
    labels.set(unit.id, row.category_id.trim())
  }
  return labels
}

export function structureAgreement(run, labels) {
  if (!labels || labels.size < 2 || labels.size !== run.memberships.length) return null
  const remaining = new Set(labels.keys())
  const counts = new Map(), reference = new Map(), cells = new Map()
  const categories = new Set(run.categories.map(c => c.id))
  const bump = (map, key) => map.set(key, (map.get(key) || 0) + 1)
  for (const { unit_id:id, category_id:pred, status } of run.memberships) {
    if (status !== 'assigned' || !categories.has(pred) || !remaining.delete(id)) return null
    const expected = labels.get(id)
    bump(counts, pred)
    bump(reference, expected)
    if (!cells.has(pred)) cells.set(pred, new Map())
    bump(cells.get(pred), expected)
  }
  const n = labels.size
  const pairs = count => count * (count - 1) / 2
  const sumPairs = map => Array.from(map.values()).reduce((s, v) => s + pairs(v), 0)
  const a = sumPairs(counts), b = sumPairs(reference)
  const chance = a * b / pairs(n)
  let common = 0, p = 0, r = 0
  for (const [pred, row] of cells) {
    for (const [expected, size] of row) {
      common += pairs(size)
      p += size * size / counts.get(pred)
      r += size * size / reference.get(expected)
    }
  }
  const ari = common === a && common === b ? 1 : (common - chance) / ((a + b) / 2 - chance)
  return { ari, precision:p/n, recall:r/n, f1:2*p*r/((p+r)*n) }
}

// Accurate Unicode code-point highlighter supporting overlapping spans.
export function sliceUnicodeSpans(fullText, ranges) {
  const chars = Array.from(String(fullText || ''))
  if (!chars.length) return []
  const valid = (ranges || [])
    .map(r => ({ start: Math.max(0, Number(r.start) || 0), end: Math.min(chars.length, Number(r.end) || 0), primary: Boolean(r.primary) }))
    .filter(r => r.end > r.start)
  if (!valid.length) return [{ text: fullText, marked: false, primary: false }]

  const cuts = new Set([0, chars.length])
  for (const r of valid) {
    cuts.add(r.start)
    cuts.add(r.end)
  }
  const sortedCuts = Array.from(cuts).sort((a, b) => a - b)
  const out = []
  for (let i = 0; i < sortedCuts.length - 1; i++) {
    const s = sortedCuts[i]
    const e = sortedCuts[i + 1]
    if (e <= s) continue
    const covering = valid.filter(r => r.start <= s && r.end >= e)
    out.push({
      text: chars.slice(s, e).join(''),
      marked: covering.length > 0,
      primary: covering.some(r => r.primary),
    })
  }
  return out
}

export function normalizeHandbookPayload(raw, sourceLabel = '本地导入手册') {
  if (!raw || typeof raw !== 'object') {
    throw new Error('无效的 JSON 文件结构')
  }
  const snapshot = raw.snapshot
  const rawRuns = Array.isArray(raw.runs) ? raw.runs : []
  if (!snapshot || typeof snapshot !== 'object' || !Array.isArray(snapshot.units)) {
    throw new Error('缺少 snapshot.units 字段，请导入由建类引擎导出的候选分类手册 JSON')
  }

  const groupId = raw.group_id || raw.id || `GRP-${Date.now().toString(36).toUpperCase()}`
  const runs = rawRuns.map((r, idx) => {
    const route = r.route || `R${idx + 1}`
    const axis = r.axis || 'knowledge'
    const module = r.module || (axis === 'behavior' ? 'all' : 'Word')
    const runId = r.run_id || `${groupId}__${axis}__${module}__${route}__${idx}`
    const categories = Array.isArray(r.categories) ? r.categories.map((c, ci) => ({
      ...c,
      id: c.id || `${route}-${ci + 1}`,
      members: Array.isArray(c.members) ? [...c.members] : [],
      review_status: c.review_status || '待审核',
    })) : []
    const memberships = Array.isArray(r.memberships) ? r.memberships.map(m => ({ ...m })) : []
    const baseRun = {
      ...r,
      run_id: runId,
      route,
      axis,
      module,
      method: r.method || routeMeta(route).name,
      state: r.state || 'succeeded',
      error: r.error || '',
      calls: Number(r.calls || 0),
      seconds: Number(r.seconds || 0),
      categories,
      memberships,
      stats: null,
      versions: [
        {
          id: 'v1',
          label: 'V1 自动手册',
          quality: r.quality,
          created_at: raw.created_at || new Date().toISOString(),
          categories: categories.map(c => ({ ...c, members: [...c.members] })),
          memberships: memberships.map(m => ({ ...m })),
          note: '算法自动生成原始版本',
        },
        ...(r.revisions?.length ? r.revisions : r.versions?.slice(1) || []),
      ],
    }
    baseRun.stats = computeRunStats(baseRun)
    return baseRun
  })

  runs.sort((a, b) => {
    const ai = ROUTE_ORDER.indexOf(a.route)
    const bi = ROUTE_ORDER.indexOf(b.route)
    if (a.axis !== b.axis) return a.axis === 'knowledge' ? -1 : 1
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi)
  })

  return {
    id: groupId,
    config: raw.config,
    name: raw.name || sourceLabel.replace(/\.json$/i, ''),
    source: raw.source || 'local-import',
    status: raw.status || 'candidate',
    created_at: raw.created_at || new Date().toISOString(),
    snapshot,
    runs,
    isLocalImport: true,
  }
}

function inModule(run, unit) {
  return !unit?.module || !run?.module || run.module === 'all' || run.module === 'ALL' || run.module === unit.module
}

export function alignUnitAcrossRuns(group, unitId, axis, currentRunId, currentVersionId) {
  if (!group || !unitId) return []
  const unit = group.snapshot?.units?.find(u => u.id === unitId)
  const runs = (group.runs || []).filter(r => r.axis === axis && inModule(r, unit))
  return runs.map(run => {
    const version = (run.run_id === currentRunId && run.versions?.find(v => v.id === currentVersionId)) || run.versions?.at(-1)
    const view = version || run
    const mem = view.memberships?.find(m => m.unit_id === unitId)
    const cat = mem?.status === 'assigned' ? view.categories?.find(c => c.id === mem.category_id) : null
    const finished = !run.state || ['succeeded', 'completed', 'partial'].includes(run.state)
    return {
      run_id: run.run_id,
      versionId: version?.id,
      route: run.route,
      method: run.method,
      module: run.module,
      runState: run.state,
      status: cat ? 'assigned' : mem?.status === 'noise' ? 'noise' : finished ? 'uncovered' : run.state,
      category: cat,
      categoryId: mem?.category_id || '',
      categoryName: cat?.name || '',
      evidence: mem?.evidence || '',
    }
  })
}

export function detectCategoryTree(categories, original = categories) {
  const list = Array.isArray(categories) ? categories : []
  const hasParent = list.some(c => c.parent_id)
  const hasGroup = list.some(c => c.group)
  if (!hasParent && !hasGroup) return { hasTree: false, source: 'flat', anomalies: [], groups: [] }
  if (hasParent) {
    const parents = new Map(original.map(c => [c.id, c.parent_id || '']))
    const source = list.some(c => (c.parent_id || '') !== (parents.get(c.id) || '')) ? 'manual' : 'native'
    const children = new Map(list.map(c => [c.id, []]))
    const anomalies = []
    for (const c of list) {
      if (!c.parent_id) continue
      if (!children.has(c.parent_id)) anomalies.push(`${c.id} 缺少上级 ${c.parent_id}`)
      else children.get(c.parent_id).push(c)
    }
    const groups = []
    const visited = new Set()
    for (const root of list) {
      if (root.parent_id) continue
      const items = []
      const stack = [{ node: root, depth: 0 }]
      while (stack.length) {
        const { node, depth } = stack.pop()
        if (visited.has(node.id)) continue
        visited.add(node.id)
        items.push({ ...node, depth })
        const nested = children.get(node.id)
        for (let i = nested.length - 1; i >= 0; i--) stack.push({ node: nested[i], depth: depth + 1 })
      }
      groups.push({ key: root.id, label: root.name, items })
    }
    if (!anomalies.length && visited.size !== list.length) anomalies.push('类别编号重复或父子层级存在循环')
    if (anomalies.length) return { hasTree: false, source: 'invalid', anomalies, groups: [] }
    return { hasTree: true, source, anomalies: [], groups }
  }
  const map = new Map()
  for (const c of list) {
    const g = c.group || '未分组'
    if (!map.has(g)) map.set(g, { key: g, label: g, items: [] })
    map.get(g).items.push(c)
  }
  return { hasTree: true, source: 'grouped', anomalies: [], groups: Array.from(map.values()) }
}

export function downloadJson(data, filename) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
