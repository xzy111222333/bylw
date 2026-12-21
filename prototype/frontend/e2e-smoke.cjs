const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const outputDir = path.resolve(process.cwd(), '..', '..', '研究过程记录', '07_研究系统原型规划', 'assets')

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
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })

    const testApiPort = process.env.TEST_API_PORT
    const apiBase = process.env.VITE_API_BASE || 'http://127.0.0.1:5000/api'
    if (testApiPort) {
      await page.route(`${apiBase}/**`, route => {
        const url = new URL(route.request().url())
        url.port = testApiPort
        return route.continue({ url: url.toString() })
      })
    }

    await page.goto(process.env.TEST_WEB_URL || 'http://127.0.0.1:5173/', { waitUntil: 'networkidle' })

    // Page 1: 教学工作台 (Home)
    await page.getByText('作业评语智能诊断与讲评备课工作台').waitFor()
    await page.locator('.echart-box canvas').first().waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-home.png'), fullPage: true })

    // Page 2: 教学诊断看板 (BI Dashboard + Drilldown + Lesson Prep)
    await page.locator('.sidebar-nav').getByRole('button', { name: '教学诊断看板' }).click()
    await page.getByText('高频薄弱知识点排行').waitFor()
    await page.locator('.cov-row').nth(1).click()
    await page.waitForTimeout(600)
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-diagnostics.png'), fullPage: true })

    // Open Student Drawer from repeated-error alert
    await page.locator('.alert-row').first().click()
    await page.getByText(/历次错误轨迹/).waitFor()
    await page.locator('.drawer-head .btn-icon').click()

    // Open Lesson Prep Drawer
    await page.getByRole('button', { name: '生成下节课讲评单' }).click()
    await page.getByText('生成下节课讲评备课单').waitFor()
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
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-classes.png'), fullPage: true })

    // Page 4: 抽取核验台
    await page.locator('.sidebar-nav').getByRole('button', { name: '抽取核验台' }).click()
    await page.getByText('智能待审队列').waitFor()
    await page.locator('.issue-card').first().waitFor()
    await page.locator('.issue-card .ic-actions button', { hasText: '确认' }).first().click()
    await page.getByText(/已保存 GPT/).waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-review.png'), fullPage: true })

    // Page 5: 课程知识点库
    await page.locator('.sidebar-nav').getByRole('button', { name: '课程知识点库' }).click()
    await page.getByText('当前分类标准版本').waitFor()
    await page.locator('.b-include').waitFor()
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-taxonomy.png'), fullPage: true })

    // Page 6: 多方法实验台 (Free-text Compare + Eval Board)
    await page.locator('.sidebar-nav').getByRole('button', { name: '多方法实验台' }).click()
    await page.locator('#lab-run').click()
    await page.locator('#lab-results [data-method]').first().waitFor()
    assert.ok(await page.locator('#lab-results [data-method]').count() >= 2)
    const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#lab-export').click()])
    const run = JSON.parse(fs.readFileSync(await download.path(), 'utf8'))
    assert.ok(run.results.every(r => r.status === 'ok'))
    await page.getByRole('button', { name: '方法评测对比看板' }).click()
    await page.getByText('各方法实测耗时与弃权率明细表').waitFor()
    await page.waitForTimeout(500)
    await page.screenshot({ path: path.join(outputDir, 'ui-v2-lab.png'), fullPage: true })

    // Responsive Overflow Verification across 1440 / 1024 / 390
    await page.locator('.sidebar-nav').getByRole('button', { name: '教学工作台' }).click()
    await page.waitForTimeout(250)
    for (const width of [1440, 1024, 390]) {
      await page.setViewportSize({ width, height: 900 })
      await page.waitForTimeout(200)
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
      assert.equal(overflow, false, `视口 ${width}px 出现横向溢出`)
    }

    assert.deepEqual(errors, [], `存在前端错误: ${errors.join(' | ')}`)
    console.log('全链路 6 页面 E2E 验收通过：工作台、诊断看板、Excel/CSV脱敏导入、三栏核验、知识点库、自由输入多方法实验台及 1440/1024/390 响应式零溢出，JS 错误 0 条。')
  } finally {
    await browser.close()
  }
}

main().catch(e => { console.error(e); process.exitCode = 1 })
