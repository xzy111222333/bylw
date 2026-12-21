import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import path from 'node:path'
const outputDir=path.resolve(process.cwd(),'..','..','研究过程记录','07_研究系统原型规划','assets')
const browser=await chromium.launch({headless:true,executablePath:'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',args:['--no-sandbox']})
const page=await browser.newPage({viewport:{width:1600,height:1000}}),errors=[]
page.on('pageerror',e=>errors.push(e.message))
await page.route('http://127.0.0.1:5000/**',r=>r.continue({url:r.request().url().replace(':5000/',':5001/')}))
await page.goto('http://127.0.0.1:5173/',{waitUntil:'networkidle'});await page.screenshot({path:path.join(outputDir,'prototype-overview.png'),fullPage:true})
await page.getByRole('button',{name:/分类标准/}).click();await page.screenshot({path:path.join(outputDir,'prototype-method-registry.png'),fullPage:true})
await page.getByRole('button',{name:/方法比较/}).click();await page.screenshot({path:path.join(outputDir,'prototype-method-comparison.png'),fullPage:true})
assert.equal(errors.length,0,errors.join('\n'));console.log('已生成三张本地页面截图，浏览器异常0条');await browser.close()
