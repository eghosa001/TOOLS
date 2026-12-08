const assert=require('node:assert/strict');
const fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const v=require('./vault.cjs');
(async()=>{
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'flow-vault-test-')), backup=await fs.mkdtemp(path.join(os.tmpdir(),'flow-vault-backup-'));
 try{
 const k='synthetic-test-key-not-real';
 const a={cookies:[{name:'test',value:'synthetic-a',domain:'example.invalid',path:'/'}],origins:[]};
 const b={cookies:[{name:'test',value:'synthetic-b',domain:'example.invalid',path:'/'}],origins:[]};
 await v.save(root,'0',a,k);await v.save(root,'1',b,k);await v.save(root,'future-20',a,k);
 assert.deepEqual(await v.list(root),['0','1','future-20']);
 await assert.rejects(v.save(root,'0',b,k));await assert.rejects(v.load(root,'0','wrong-key-long-enough'));
 await assert.rejects(v.save(root,'../escape',a,k));
 const raw=await fs.readFile(path.join(root,'account-0.json'),'utf8');assert(!raw.includes('synthetic-a'));
 await fs.cp(root,backup,{recursive:true});await fs.rm(root,{recursive:true,force:true});
 assert.deepEqual(await v.load(backup,'0',k),a);assert.deepEqual(await v.load(backup,'1',k),b);
 await fs.copyFile(path.join(backup,'account-0.json'),path.join(backup,'account-2.json'));
 await assert.rejects(v.load(backup,'2',k));
 console.log('PASS: encrypted vault, 3 accounts, isolated restoration after original workspace removal, wrong-key rejection, path validation, overwrite protection, account binding.');
 }finally{await fs.rm(root,{recursive:true,force:true});await fs.rm(backup,{recursive:true,force:true});}
})().catch(e=>{console.error(e.message);process.exitCode=1});
