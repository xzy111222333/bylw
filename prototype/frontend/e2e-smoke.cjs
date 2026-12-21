const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')
const outputDir = path.resolve(process.cwd(), '..', '..', '研究过程记录', '07_研究系统原型规划', 'assets')

async function main() {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.EDGE_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', args: ['--no-sandbox'] })
  try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  const testApiPort = process.env.TEST_API_PORT || '5001'
  const apiBase = process.env.VITE_API_BASE || 'http://127.0.0.1:5000/api'
  await page.route(`${apiBase}/**`, route => { const url = new URL(route.request().url()); url.port = testApiPort; return route.continue({ url: url.toString() }) })
  await page.goto(process.env.TEST_WEB_URL || 'http://127.0.0.1:5173/', { waitUntil: 'networkidle' })
  await page.locator('#lab-run').click()
  await page.locator('#lab-results [data-method]').first().waitFor()
  assert.ok(await page.locator('#lab-results [data-method]').count() >= 2)
  const [download] = await Promise.all([page.waitForEvent('download'),page.locator('#lab-export').click()])
  const run = JSON.parse(require('node:fs').readFileSync(await download.path(),'utf8'))
  assert.ok(run.results.every(result=>result.status==='ok' && result.outputs[0].items.length>0))
  await page.getByRole('button',{name:'教学分析'}).click()
  await page.locator('.finding').first().waitFor()
  assert.match(await page.locator('.totals').innerText(), /650/)
  await page.locator('.finding').first().click()
  await page.locator('.desk-source mark').waitFor()
  await page.locator('.desk-editor [name=reason]').fill('隔离数据库核验测试')
  await page.locator('.desk-confirm').click()
  await page.getByText(/已保存：GPT/).waitFor()
  await page.locator('.desk-close').click()
  await page.getByLabel('核验筛选').selectOption('confirmed')
  await page.locator('.finding .confirmed').first().waitFor()
  await page.getByRole('button',{name:'三模型对照'}).click()
  await page.locator('.cross button').first().waitFor()
  await page.getByRole('button',{name:'研究总览'}).click()
  assert.equal(await page.locator('h1').innerText(), '研究总览')
  await page.screenshot({ path: path.join(outputDir, 'prototype-overview.png'), fullPage: true })

  await page.getByRole('button', { name: /评语数据/ }).click()
  await page.getByPlaceholder('搜索编号或评语内容').fill('R0001')
  await page.getByText('R0001', { exact: true }).first().waitFor()
  assert.match(await page.locator('.data-row').first().innerText(), /R0001/)

  await page.getByRole('button', { name: /实验配置/ }).click()
  await page.getByPlaceholder('例如：规则与分类器对照 v1').fill('浏览器预检流程检查')
  await page.getByRole('button', { name: '保存并检查条件' }).click()
  await page.locator('.preflight').waitFor()
  assert.match(await page.locator('.preflight').innerText(), /没有选择已批准的分类标准版本/)

  const taxonomyForm = new FormData()
  taxonomyForm.append('file', new Blob([JSON.stringify({ version: 'e2e-taxonomy-v1', approved: true, categories: [{ id: 'K_PAGE' }, { id: 'K_ALIGN' }] })], { type: 'application/json' }), 'e2e-taxonomy.json')
  const imported = await fetch(`http://127.0.0.1:${testApiPort}/api/taxonomies`, { method: 'POST', body: taxonomyForm })
  assert.equal(imported.status, 201)
  await page.getByRole('button', { name: /实验配置/ }).click()
  await page.getByPlaceholder('例如：规则与分类器对照 v1').fill('浏览器本地方法执行')
  await page.getByLabel(/已批准分类标准/).selectOption('e2e-taxonomy-v1')
  await page.getByRole('button', { name: '保存并检查条件' }).click()
  await page.locator('.method-run-input').waitFor()
  const trainJsonl = [
    { id: 'T1', text: '页码没有设置', label: 'K_PAGE' },
    { id: 'T2', text: '文档缺少页码', label: 'K_PAGE' },
    { id: 'T3', text: '标题没有居中', label: 'K_ALIGN' },
    { id: 'T4', text: '标题位置偏左', label: 'K_ALIGN' },
  ].map(row => JSON.stringify(row)).join('\n')
  const predictJsonl = [{ id: 'P1', text: '未插入页码' }, { id: 'P2', text: '标题没有居中' }].map(row => JSON.stringify(row)).join('\n')
  const fileInputs = page.locator('.method-run-input input[type="file"]')
  await fileInputs.nth(0).setInputFiles({ name: 'train.jsonl', mimeType: 'text/plain', buffer: Buffer.from(trainJsonl) })
  await fileInputs.nth(1).setInputFiles({ name: 'predict.jsonl', mimeType: 'text/plain', buffer: Buffer.from(predictJsonl) })
  await fileInputs.nth(2).setInputFiles({ name: 'rules.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify({ K_PAGE: ['页码'], K_ALIGN: ['标题'] })) })
  await page.getByRole('button', { name: '运行所选本地方法' }).click()
  await page.getByText(/本地运行已完成/).waitFor()
  assert.match(await page.locator('.preflight').last().innerText(), /未计算准确率\/F1/)
  await page.screenshot({ path: path.join(outputDir, 'prototype-method-run.png'), fullPage: true })

  await page.getByRole('button', { name: /结果核验/ }).click()
  const original = await page.locator('blockquote').innerText()
  await page.getByPlaceholder('粘贴连续原文').fill(original.slice(0, 5))
  await page.getByPlaceholder('解释判断依据').fill('浏览器自动核验流程测试，依据逐字来自当前脱敏评语。')
  await page.getByRole('button', { name: '保存人工判断' }).click()
  await page.getByText('人工核验记录已保存。').waitFor()
  await page.screenshot({ path: path.join(outputDir, 'prototype-review-workbench.png'), fullPage: true })
  const desktopOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  assert.equal(desktopOverflow, false, '桌面端出现横向溢出')
  await page.setViewportSize({ width: 390, height: 844 })
  const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  assert.equal(mobileOverflow, false, '手机视口出现横向溢出')
  assert.deepEqual(errors, [])
  console.log('浏览器检查通过：总览、评语搜索、实验预检、本地方法执行与核验留痕；桌面和手机视口无横向溢出，JavaScript错误0条。')
  } finally {
    await browser.close()
  }
}
main().catch(e => { console.error(e); process.exitCode = 1 })






