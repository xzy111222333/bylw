const path=require('node:path'),fs=require('node:fs'),os=require('node:os');
const {pathToFileURL}=require('node:url');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const root=__dirname,pack=path.join(root,'人工包_协调端待审');
 const target=path.join(pack,fs.readdirSync(pack).find(n=>n.endsWith('.html')));
 const browser=await chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const tests=[];const check=(name,ok)=>{tests.push({name,pass:!!ok});if(!ok)throw Error(name)};
 try{
  await page.goto(pathToFileURL(target).href);
  check('source loaded',!!(await page.locator('#source').innerText()));
  check('full catalog rendered',await page.locator('#catalog p').count()===104);
  await page.locator('summary').click();await page.locator('#catalogSearch').fill('脚注');
  check('category search',await page.locator('#catalog p').count()>0&&await page.locator('#catalog p').count()<104);
  await page.locator('#addItem').click();
  check('issue form created',await page.locator('#editor .card').count()===1);
  await page.locator('#editor select').nth(0).selectOption('待确认');
  await page.locator('#editor select').nth(1).selectOption('UNKNOWN');
  await page.locator('#editor select').nth(2).selectOption('M09');
  await page.locator('#editor input').nth(0).fill('whole review');
  const quote=(await page.locator('#source').innerText()).slice(0,6);
  await page.locator('#editor .evidence textarea').fill(quote);await page.locator('#complete').check();
  await page.locator('#checkOne').click();check('evidence accepted',(await page.locator('#message').innerText()).includes('\u901a\u8fc7'));
  await page.reload();check('draft autosaved',await page.locator('#editor .card').count()===1);
  await page.locator('#editor .evidence textarea').fill('not in source');await page.locator('#checkOne').click();
  check('false evidence rejected',(await page.locator('#message').innerText()).includes('\u4e0d\u5339\u914d'));
  await page.locator('#addState').click();await page.locator('#addDeduction').click();
  check('state and deduction forms',await page.locator('#editor .card').count()===3);
  await page.locator('#next').click();check('record switch',await page.locator('#editor .card').count()===0);
  await page.locator('#previous').click();check('record progress retained',await page.locator('#editor .card').count()===3);
  check('no script errors',errors.length===0);
  fs.writeFileSync(path.join(os.tmpdir(),'human-form-test.json'),JSON.stringify({tests,errors},null,2));
  console.log(JSON.stringify({passed:tests.filter(x=>x.pass).length,failed:tests.filter(x=>!x.pass).length}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

