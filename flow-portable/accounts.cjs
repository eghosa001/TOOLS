/* Provider-neutral account selection and owner-approved registration.
 * Run on a trusted interactive browser host for enrollment; no credential fields.
 */
const {chromium}=require('playwright');
const vault=require('./vault.cjs');
const readline=require('node:readline/promises');
const path=require('node:path');
const os=require('node:os');
const url='https://labs.google/fx/tools/flow';
async function main(){
 const [mode,account]=process.argv.slice(2);
 const root=process.env.FLOW_VAULT_DIR||path.join(os.homedir(),'flow-auth-vault');
 if(mode==='list'){console.log((await vault.list(root)).join('\n'));return;}
 if(!['register','open'].includes(mode)||!account)throw Error('Usage: accounts.cjs list | register ACCOUNT | open ACCOUNT');
 const key=process.env.FLOW_VAULT_KEY;
 if(!key)throw Error('Supply FLOW_VAULT_KEY through private secret injection, never a command argument.');
 if(mode==='register'&&(await vault.list(root)).includes(account))throw Error('Account already registered; use a distinct ID or deliberately replace the old backup.');
 const profileRoot=process.env.FLOW_PROFILE_ROOT||path.join(os.homedir(),'flow-portable-profiles');
 const profileDir=path.join(profileRoot,'account-'+account);
 await require('node:fs/promises').mkdir(profileDir,{recursive:true,mode:0o700});
 const launchOptions={headless:mode==='open'&&process.env.FLOW_HEADLESS==='1'};
 try{
 const ctx=mode==='register'
   ?await chromium.launchPersistentContext(profileDir,{...launchOptions,acceptDownloads:true})
   :await chromium.launchPersistentContext(profileDir,{...launchOptions,acceptDownloads:true,storageState:await vault.load(root,account,key)});
 const page=await ctx.newPage();
 await page.goto(url,{waitUntil:'domcontentloaded',timeout:45000});
 if(mode==='register'){
 const rl=readline.createInterface({input:process.stdin,output:process.stdout});
 try{
  const response=await rl.question('Sign in on Google itself. When the actual signed-in Flow workspace is visible, type SAVE: ');
  if(response.trim()!=='SAVE')return;
  if(new URL(page.url()).hostname==='accounts.google.com')throw Error('Google sign-in is not complete.');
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
 }finally{await ctx?.close();}
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
