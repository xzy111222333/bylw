const path=require('node:path'),fs=require('node:fs'),os=require('node:os'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 const page=await browser.newPage({acceptDownloads:true}),errors=[];page.on('pageerror',e=>errors.push(e.message));let passed=0;
 const check=(ok)=>{assert.ok(ok);passed++};
 try{
  await page.goto(pathToFileURL(path.join(__dirname,'03_统一分类中文查阅与核验.html')).href);
  check(await page.locator('article').count()===20);
  await page.locator('#scope').selectOption('all');check(await page.locator('article').count()===117);
  await page.locator('#scope').selectOption('active');check(await page.locator('article').count()===111);
  await page.locator('#scope').selectOption('deferred');check(await page.locator('article').count()===6);
  await page.locator('#scope').selectOption('all');await page.locator('#module').selectOption('Excel');check(await page.locator('article').count()===30);
  await page.locator('#search').fill('单元格引用');check(await page.locator('article').count()>0);
  await page.locator('#search').fill('');await page.locator('#module').selectOption('');await page.locator('#scope').selectOption('first');
  await page.locator('[data-id="W003"] .choice').first().click();check((await page.locator('#error').innerText()).includes('代号'));
  await page.locator('#reviewer').fill('核验测试甲');await page.locator('#setReviewer').click();
  await page.locator('[data-id="W003"] .choice').first().click();check((await page.locator('#saved').innerText()).includes('1 项'));
  await page.reload();await page.locator('#reviewer').fill('核验测试甲');await page.locator('#setReviewer').click();check(await page.locator('[data-id="W003"] .choice').first().getAttribute('aria-pressed')==='true');
  await page.locator('#pending').check();check(await page.locator('article').count()===19);await page.locator('#pending').uncheck();
  await page.locator('[data-id="W013"] .choice').nth(1).click();await page.locator('#export').click();check((await page.locator('#error').innerText()).includes('W013'));
  await page.locator('[data-id="W013"] textarea').fill('定义需要解释分节符与分页符的区别');
  const wait=page.waitForEvent('download');await page.locator('#export').click();const download=await wait;
  const dest=path.join(os.tmpdir(),'taxonomy-review-test-'+Date.now()+'.json');await download.saveAs(dest);
  const exported=JSON.parse(fs.readFileSync(dest,'utf8'));check(exported.answers.W003.result==='合适'&&exported.answers.W013.note.length>0);
  await page.locator('#reviewer').fill('核验测试乙');await page.locator('#setReviewer').click();check((await page.locator('#saved').innerText()).includes('0 项'));
  await page.locator('#import').setInputFiles(dest);await page.waitForFunction(()=>document.querySelector('#error').textContent.includes('代号不同'));check(true);
  await page.locator('#reviewer').fill('核验测试甲');await page.locator('#setReviewer').click();
  page.once('dialog',d=>d.accept());await page.locator('#import').setInputFiles(dest);await page.waitForFunction(()=>document.querySelector('#saved').textContent.includes('2 项'));check(true);
  const bad={...exported,fingerprint:'wrong'};await page.locator('#import').setInputFiles({name:'invalid.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(bad))});await page.waitForFunction(()=>document.querySelector('#error').textContent.includes('版本不一致'));check(true);
  check(errors.length===0);console.log(JSON.stringify({passed,failed:0}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
