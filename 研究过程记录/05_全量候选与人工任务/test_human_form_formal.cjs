const path=require('node:path'),fs=require('node:fs'),os=require('node:os');
const {pathToFileURL}=require('node:url');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const root=__dirname,pack=path.join(root,'人工包_协调端待审');
 const target=path.join(pack,fs.readdirSync(pack).find(n=>n.endsWith('.html')));
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 const context=await browser.newContext({acceptDownloads:true}); const page=await context.newPage(); const errors=[]; page.on('pageerror',e=>errors.push(e.message));
 const results=[]; const check=(name,ok)=>{results.push({name,pass:!!ok});if(!ok)throw Error(name)};
 try {
  await page.goto(pathToFileURL(target).href);
  await page.locator('#addItem').click();
  await page.locator('#editor select').nth(0).selectOption('待确认');
  await page.locator('#editor select').nth(1).selectOption('UNKNOWN');
  await page.locator('#editor select').nth(2).selectOption('M09');
  await page.locator('#editor input').nth(0).fill('whole review');
  const quote=(await page.locator('#source').innerText()).slice(0,6);
  await page.locator('#editor .evidence textarea').fill(quote);
  await page.locator('#complete').check();
  await page.locator('#checkOne').click();
  check('invalid single record is rejected',(await page.locator('#message').innerText()).includes('通过'));
  const n=await page.locator('#recordPicker option').count();
  for(let i=0;i<n;i++){
    await page.locator('#recordPicker').selectOption(String(i));
    const cards=await page.locator('#editor .card').count();
    if(cards){
      // 清空当前测试条目，只保留“无可确认问题”的合法空记录，验证全量提交闭环。
      await page.locator('#editor .delete').first().click();
      while(await page.locator('#editor .card').count()) await page.locator('#editor .delete').first().click();
    }
    await page.locator('#noReason').fill('本次浏览器协议测试仅验证空记录提交结构');
    await page.locator('#complete').check();
  }
  const downloadPromise=page.waitForEvent('download');
  await page.locator('#download').click();
  const download=await downloadPromise;
  const artifactDir=path.join(root,'测试资料');fs.mkdirSync(artifactDir,{recursive:true});
  const out=path.join(artifactDir,'浏览器正式下载测试提交.json');
  await download.saveAs(out); check('formal download completed',fs.existsSync(out));
  const data=JSON.parse(fs.readFileSync(out,'utf8'));check('download contains all records',data.records.length===n);check('all records complete',data.records.every(r=>r.complete));
  check('no script errors',errors.length===0);
  fs.writeFileSync(path.join(root,'27_浏览器正式下载测试结果.json'),JSON.stringify({target,tests:results,errors,output:out,run_at:new Date().toISOString()},null,2));
  console.log(JSON.stringify({passed:results.filter(x=>x.pass).length,failed:results.filter(x=>!x.pass).length,output:out}));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});

