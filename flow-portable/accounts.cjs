/* Provider-neutral account selection and owner-approved registration.
 * Run on a trusted interactive browser host for enrollment; no credential fields.
 */

const vault=require('./vault.cjs');
const readline=require('node:readline/promises');
const path=require('node:path');
const os=require('node:os');
const url='https://flow.google.com/';
async function main(){
 const [mode,account]=process.argv.slice(2);
 const root=process.env.FLOW_VAULT_DIR||path.join(os.homedir(),'flow-auth-vault');
 if(mode==='list'){console.log((await vault.list(root)).join('\n'));return;}
 if(!['register','open'].includes(mode)||!account)throw Error('Usage: accounts.cjs list | register ACCOUNT | open ACCOUNT');
 const key=process.env.FLOW_VAULT_KEY;
 if(!key)throw Error('Supply FLOW_VAULT_KEY through private secret injection, never a command argument.');
 if(mode==='register'&&(await vault.list(root)).includes(account))throw Error('Account already registered; use a distinct ID or deliberately replace the old backup.');
 const {chromium}=require('playwright');
 const browser=await chromium.launch({headless:mode==='open'&&process.env.FLOW_HEADLESS==='1'});
 try{
 const ctx=mode==='register'?await browser.newContext({acceptDownloads:true}):await vault.openAccount(browser,root,account,key);
 const page=await ctx.newPage();
 try { await page.goto(url,{waitUntil:'commit',timeout:8000}); }
 catch(e) { if(e.name!=='TimeoutError') throw e; console.error('Flow navigation pending; browser remains available for interactive login.'); if(mode==='open'&&process.env.FLOW_HEADLESS==='1') throw e; }
 if(mode==='register'){
 const rl=readline.createInterface({input:process.stdin,output:process.stdout});
 try{
  const response=await rl.question('Sign in on Google itself. When the actual signed-in Flow workspace is visible, type SAVE: ');
  if(response.trim()!=='SAVE')return;
  const current=new URL(page.url());
  const onFlow=current.protocol==='https:'&&(current.hostname==='flow.google.com'||(current.hostname==='labs.google'&&/\/flow(?:\/|$)/.test(current.pathname)));
  if(!onFlow)throw Error('Flow workspace is not loaded; no account state was saved.');
  if(await page.getByRole('button',{name:/^(sign in|log in)$/i}).first().isVisible().catch(()=>false))throw Error('Google sign-in is not complete; no account state was saved.');
  await vault.save(root,account,await ctx.storageState({indexedDB:true}),key);
  console.log('Encrypted backup registered for account '+account+'; real cross-provider sign-in still requires verification.');
 }finally{rl.close();}
 } else {
 console.log('Restored browser context for '+account+'. Flow origin: '+new URL(page.url()).origin);
 console.log('Google authenticated status must be verified before submitting a generation.');
 if(process.env.FLOW_HEADLESS!=='1'){
 const rl=readline.createInterface({input:process.stdin,output:process.stdout});
 try{await rl.question('Press Enter to close. ');}finally{rl.close();}
 }
 }
 }finally{await browser.close();}
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
