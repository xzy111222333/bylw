const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const outputDir = path.resolve(process.cwd(), '..', '..', '研究过程记录', '07_研究系统原型规划', 'assets', `verification-${Date.now()}`)
fs.mkdirSync(outputDir, { recursive: true })

async function main() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.EDGE_PATH || 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    args: ['--no-sandbox'],
  })
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.on('console', m => {
      if (m.type() === 'error' && !m.text().includes('401 (UNAUTHORIZED)')) errors.push(m.text())
    })
    page.on('response', response => {
      if (response.status() >= 400 && !(response.status() === 401 && new URL(response.url()).pathname === '/api/auth/me')) {
        errors.push(`HTTP ${response.status()} ${new URL(response.url()).pathname}`)
      }
    })

    const testApiPort = process.env.TEST_API_PORT
    const apiBase = process.env.VITE_API_BASE || 'http://127.0.0.1:5000/api'
    const testDb = process.env.PROTOTYPE_DB_FILE || ''
    const localDb = path.resolve(process.cwd(), '..', 'data', 'research.db')
    if (!testApiPort || !testDb || !path.isAbsolute(testDb) || path.resolve(testDb) === localDb) {
      throw new Error('E2E 测试必须通过 TEST_API_PORT 和绝对路径 PROTOTYPE_DB_FILE 指定隔离环境。')
    }
    if (testApiPort) {
      await page.route(`${apiBase}/**`, route => {
        const url = new URL(route.request().url())
        url.port = testApiPort
        return route.continue({ url: url.toString() })
      })
    }

    await page.goto(process.env.TEST_WEB_URL || 'http://127.0.0.1:5173/', { waitUntil: 'networkidle' })

    // New browser contexts start unauthenticated. Use the isolated demo account.
    if (await page.getByText('教师登录').count()) {
      await page.locator('input[autocomplete="username"]').fill('teacher')
      await page.locator('input[autocomplete="current-password"]').fill('teacher123')
      await page.locator('button.auth-submit').click()
    }

    // Page 1: 教学工作台 (Home)
    await page.getByText('作业评语智能诊断与讲评备课工作台').waitFor()
    await page.locator('.echart-box canvas').first().waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-home.png'), fullPage: true })

    // Page 2: 教学诊断看板 (BI Dashboard + Drilldown + Lesson Prep)
    await page.locator('.sidebar-nav').getByRole('button', { name: '教学诊断看板' }).click()
    await page.getByText('高频薄弱知识点排行').waitFor()
    await page.locator('.cov-row').nth(1).click()
    await page.locator('.drill-meta').waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-diagnostics.png'), fullPage: true })

    // Open Student Drawer from repeated-error alert
    await page.locator('.alert-row').first().click()
    await page.getByText(/历次错误轨迹/).waitFor()
    await page.locator('.drawer-head .btn-icon').click()

    // Open Lesson Prep Drawer and persist an immutable snapshot.
    await page.getByRole('button', { name: '生成下节课讲评单' }).click()
    await page.getByText('生成下节课讲评备课单').waitFor()
    await page.getByRole('button', { name: '保存快照' }).click()
    await page.getByText(/已保存快照 PREP-/).waitFor()
    await page.locator('.drawer-head .btn-icon').click()
    await page.locator('.filter-controls select').nth(3).selectOption('verified_only')
    await page.getByText('当前筛选条件下暂无问题数据').waitFor()
    await page.getByRole('button', { name: '生成下节课讲评单' }).click()
    await page.locator('.md-preview').first().filter({ hasText: '仅已核验' }).waitFor()
    assert.equal(await page.locator('.check-item').count(), 0)
    await page.locator('.drawer-head .btn-icon').click()

    // Page 3: 班级与评语管理 + CSV Import Anonymization Wizard
    await page.locator('.sidebar-nav').getByRole('button', { name: '班级与评语管理' }).click()
    await page.getByText('班级与作业目录').waitFor()
    await page.getByRole('button', { name: /导入 Excel/ }).click()
    const sampleCsv = '学号,姓名,评语,分数\n20269901,王测试,王测试未插入自动目录，扣1分。,95\n'
    await page.locator('input[type="file"][accept=".xlsx,.xls,.csv"]').setInputFiles({
      name: 'demo_import.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(sampleCsv, 'utf8'),
    })
    await page.getByRole('button', { name: /下一步：映射与脱敏预览/ }).click()
    await page.locator('.drawer-panel .pv-safe', { hasText: '[姓名已脱敏]' }).first().waitFor()
    await page.getByRole('button', { name: '确认脱敏并入库' }).click()
    await page.getByText('评语表格导入完成').waitFor()
    await page.getByRole('button', { name: '完成关闭' }).click()
    await page.locator('.tree-cls').first().click()
    await page.getByRole('button', { name: '学生', exact: true }).click()
    await page.getByRole('heading', { name: '学生名单', exact: true }).waitFor()
    await page.getByRole('button', { name: '设置', exact: true }).click()
    await page.getByRole('heading', { name: '班级设置', exact: true }).waitFor()
    await page.locator('.tree-asg').first().click()
    await page.getByRole('button', { name: '分析任务', exact: true }).click()
    await page.getByText(/暂无分析任务/).waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-classes.png'), fullPage: true })

    // Page 4: 抽取核验台
    await page.locator('.sidebar-nav').getByRole('button', { name: '抽取核验台' }).click()
    await page.getByText(/需关注 \d+ 条/).waitFor()
    await page.locator('.issue-card').first().waitFor()
    await page.locator('.issue-card .ic-actions button', { hasText: '确认' }).first().click()
    const editor = page.locator('.ic-editor')
    if (await editor.isVisible()) {
      const precision = editor.locator('select').nth(5)
      if (await precision.isEnabled()) await precision.selectOption('EP03')
      await editor.getByRole('textbox', { name: '判断依据' }).fill('原文未细分具体表现')
      await editor.getByText('确认并保存修正').click()
    }
    await page.getByText('已确认事项。').waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-review.png'), fullPage: true })

    // Page 5: 课程知识点库
    await page.locator('.sidebar-nav').getByRole('button', { name: '课程知识点库' }).click()
    await page.getByText('当前分类标准版本').waitFor()
    await page.locator('.b-include').waitFor()
    await page.getByText('正式冻结稿', { exact: true }).waitFor()
    await page.getByText('18 个领域 · 79 项知识点').waitFor()
    for (const [module, count] of [['Word',40],['Excel',22],['PPT',17]]) {
      await page.locator('.tt-tabs').getByText(module, {exact:true}).click()
      assert.equal(await page.locator('.tt-item').count(),count)
    }
    await page.locator('.tt-tabs').getByText('全部').click()
    await page.locator('.search-input').fill('KW020')
    await page.getByRole('heading',{name:'页码设置'}).waitFor()
    await page.getByText('起算或连续性',{exact:true}).waitFor()
    await page.locator('.dimension-tabs').getByText(/证据明确度/).click()
    assert.equal(await page.locator('.beh-card').count(),3)
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-taxonomy.png'), fullPage: true })

    // Page 6A: 多方法实验台 - 构建分类体系 (9-Route Build Mode)
    await page.locator('.sidebar-nav').getByRole('button', { name: '多方法实验台' }).click()
    await page.locator('#lab-mode-trigger').waitFor()
    await page.getByText('选择构建方法').waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-build-create.png'), fullPage: true })

    const realHandbook = path.resolve(process.cwd(), '..', 'data', 'induction', 'files', 'real-reviewed', '候选分类手册.json')
    if (fs.existsSync(realHandbook)) {
      await page.getByRole('button', { name: '导入手册', exact: true }).click()
      await page.locator('input[type="file"][accept=".json"]').first().setInputFiles(realHandbook)
      await page.getByText('筛选收件人').first().waitFor()
      await page.screenshot({ path: path.join(outputDir, 'ui-v2-build-taxonomy.png'), fullPage: true })

      await page.getByRole('button', { name: /看其他路线/ }).first().click()
      await page.getByText('同题跨路线对齐').waitFor()
      await page.screenshot({ path: path.join(outputDir, 'ui-v2-build-align.png'), fullPage: true })
      await page.locator('.drawer-head .btn-icon').click()

      await page.getByRole('button', { name: '运行记录', exact: true }).click()
      await page.getByText('18 / 18 完成').waitFor()
      await page.screenshot({ path: path.join(outputDir, 'ui-v2-build-runs.png'), fullPage: true })

      await page.getByRole('button', { name: '评价与对比', exact: true }).click()
      await page.getByText('v1.0 参考对齐评分').waitFor()
      await page.waitForTimeout(400)
      await page.screenshot({ path: path.join(outputDir, 'ui-v2-build-compare.png'), fullPage: true })
      await page.getByRole('button', { name: '成本与结构', exact: true }).click()
      await page.getByText('多路线结构与成本对照表').waitFor()
    }

    // Page 6B: 多方法实验台 - 应用已有体系 (Free-text Compare + Eval Board)
    await page.locator('#lab-mode-trigger').click()
    await page.getByRole('menuitem', { name: /应用已有体系/ }).click()
    await page.locator('#lab-run').click()
    await page.locator('#lab-results [data-method="keyword-rules"]').waitFor()
    await page.getByRole('button',{name:'合成样例',exact:true}).click()
    await page.getByRole('button',{name:'单事项',exact:true}).click()
    await page.getByRole('button',{name:/线性 SVM/}).click()
    await page.locator('#lab-run').click()
    await page.locator('#lab-results [data-method="tfidf-linear-svc"]').waitFor()
    assert.ok(await page.locator('#lab-results [data-method]').count() >= 2)
    const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#lab-export').click()])
    const run = JSON.parse(fs.readFileSync(await download.path(), 'utf8'))
    assert.ok(run.results.every(r => r.status === 'ok'))
    await page.getByRole('button', { name: '批量实验配置与运行' }).click()
    await page.getByPlaceholder('例如：Word 作业分类对比').fill('本地评语对照')
    await page.getByRole('button', {name:'运行完整评语对照'}).click()
    await page.getByRole('heading', {name:/完整评语 · 1.0/}).waitFor()
    await page.waitForTimeout(500)
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-lab.png'), fullPage: true })

    // Responsive Overflow Verification across 1440 / 1024 / 390
    await page.locator('.sidebar-nav').getByRole('button', { name: '教学工作台' }).click()
    await page.getByText('作业评语智能诊断与讲评备课工作台').waitFor()
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({ width, height: 900 })
      await page.waitForFunction(() => document.documentElement.scrollWidth <= window.innerWidth, { timeout: 3000 })
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
      if (overflow) console.error(await page.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth, elements: [...document.querySelectorAll('body *')].filter(element => element.getBoundingClientRect().right > innerWidth + 1 && getComputedStyle(element).position !== 'fixed').slice(0, 12).map(element => ({ className: element.className, right: element.getBoundingClientRect().right })) })))
      assert.equal(overflow, false, `视口 ${width}px 出现横向溢出`)
    }

    assert.deepEqual(errors, [], `存在前端错误: ${errors.join(' | ')}`)
    console.log('全链路 6 页面 E2E 验收通过：工作台、诊断看板、Excel/CSV脱敏导入、三栏核验、知识点库、自由输入多方法实验台及 1440/1024/390 响应式零溢出，JS 错误 0 条。')
  } finally {
    await browser.close()
  }
}

main().catch(e => { console.error(e); process.exitCode = 1 })
