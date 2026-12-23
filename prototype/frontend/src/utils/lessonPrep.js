import { formatDateTime } from './format'

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char])

export function buildLessonPrepMarkdown(data = {}) {
  const lines = [`# ${data.title || '课堂讲评备课单'}`, '', `课程：${data.course_name || '未指定'}`, `范围：${data.scope_label || '当前筛选范围'}`, `生成时间：${formatDateTime(new Date().toISOString())}`, '']
  const items = Array.isArray(data.items) ? data.items : []
  lines.push('## 重点问题', '')
  if (!items.length) lines.push('当前范围暂无已选问题。')
  for (const [index, item] of items.entries()) {
    lines.push(`### ${index + 1}. ${item.name || item.knowledge || item.label || '未命名问题'}`, '')
    if (item.module) lines.push(`- 模块：${item.module}`)
    if (item.student_count != null) lines.push(`- 涉及学生：${item.student_count}`)
    if (item.issue_count != null) lines.push(`- 问题数量：${item.issue_count}`)
    if (item.description) lines.push(`- 讲评要点：${item.description}`)
    if (item.evidence) lines.push(`- 原文示例：${item.evidence}`)
    lines.push('')
  }
  if (data.notes) lines.push('## 备课备注', '', String(data.notes), '')
  return lines.join('\n')
}

export function printLessonPrep(data = {}) {
  const win = window.open('', '_blank', 'noopener,noreferrer')
  if (!win) throw new Error('浏览器阻止了打印窗口，请允许此站点打开窗口后重试。')
  const content = (Array.isArray(data.items) ? data.items : []).map((item, index) => `<section><h2>${index + 1}. ${escapeHtml(item.name || item.knowledge || item.label || '未命名问题')}</h2><p>${escapeHtml(item.module || '')}${item.student_count == null ? '' : ` · 涉及${escapeHtml(item.student_count)}人`}</p>${item.description ? `<p>${escapeHtml(item.description)}</p>` : ''}${item.evidence ? `<blockquote>${escapeHtml(item.evidence)}</blockquote>` : ''}</section>`).join('')
  win.document.write(`<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>${escapeHtml(data.title || '课堂讲评备课单')}</title><style>body{font:16px/1.7 system-ui,"Microsoft YaHei",sans-serif;max-width:820px;margin:48px auto;padding:0 28px;color:#172033}h1{font-size:26px}h2{font-size:19px;margin-bottom:4px}section{break-inside:avoid;border-bottom:1px solid #dde3ed;padding:14px 0}blockquote{margin:12px 0;padding:8px 14px;background:#f2f5fa;border-left:3px solid #5288ea} @media print{body{margin:0 auto}}</style><h1>${escapeHtml(data.title || '课堂讲评备课单')}</h1><p>${escapeHtml(data.course_name || '')} · ${escapeHtml(data.scope_label || '')}</p>${content}`)
  win.document.close()
  win.focus()
  win.print()
}
