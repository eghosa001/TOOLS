/* Provider-neutral Flow session vault. Never logs or exports plaintext state. */
const fs = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');
const {promisify} = require('node:util');
const scrypt = promisify(crypto.scrypt);
const id = x => { if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(String(x))) throw Error('Invalid account ID'); return String(x); };
const file = (root, account) => path.join(root, 'account-'+id(account)+'.json');
async function key(passphrase,salt) {
  if(typeof passphrase!=='string'||passphrase.length<16) throw Error('Vault key must have at least 16 characters');
  return scrypt(passphrase,salt,32,{N:32768,r:8,p:1,maxmem:64*1024*1024});
}
async function save(root,account,state,passphrase,{replace=false}={}) {
  account=id(account);
  if(!state||!Array.isArray(state.cookies)||!Array.isArray(state.origins)) throw Error('Invalid browser state');
  await fs.mkdir(root,{recursive:true,mode:0o700});
  const salt=crypto.randomBytes(16), nonce=crypto.randomBytes(12);
  const cipher=crypto.createCipheriv('aes-256-gcm',await key(passphrase,salt),nonce);
  cipher.setAAD(Buffer.from('flow-account-'+account));
  const ciphertext=Buffer.concat([cipher.update(JSON.stringify(state),'utf8'),cipher.final(),cipher.getAuthTag()]);
  const record={format:'flow-state-v1',account,salt:salt.toString('base64'),nonce:nonce.toString('base64'),ciphertext:ciphertext.toString('base64')};
  const target=file(root,account);
  const tmp=target+'.'+crypto.randomUUID()+'.tmp';
  try {
    await fs.writeFile(tmp,JSON.stringify(record),{mode:0o600,flag:'wx'});
    if(replace) await fs.rename(tmp,target);
    else {await fs.link(tmp,target);await fs.unlink(tmp);}
  } finally {await fs.rm(tmp,{force:true});}
  return target;
}
async function load(root,account,passphrase) {
  account=id(account);
  const r=JSON.parse(await fs.readFile(file(root,account),'utf8'));
  if(r.format!=='flow-state-v1'||String(r.account)!==account) throw Error('Account backup mismatch');
  const data=Buffer.from(r.ciphertext,'base64');
  const decipher=crypto.createDecipheriv('aes-256-gcm',await key(passphrase,Buffer.from(r.salt,'base64')),Buffer.from(r.nonce,'base64'));
  decipher.setAAD(Buffer.from('flow-account-'+account));
  decipher.setAuthTag(data.subarray(-16));
  const state=JSON.parse(Buffer.concat([decipher.update(data.subarray(0,-16)),decipher.final()]).toString('utf8'));
  if(!Array.isArray(state.cookies)||!Array.isArray(state.origins)) throw Error('Invalid restored state');
  return state;
}
async function list(root) {
  try {return (await fs.readdir(root)).filter(x=>/^account-[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.json$/.test(x)).map(x=>x.slice(8,-5)).sort();}
  catch(e){if(e.code==='ENOENT')return [];throw e;}
}
async function openAccount(browser,root,account,passphrase) {
  return browser.newContext({storageState:await load(root,account,passphrase),acceptDownloads:true});
}
module.exports={save,load,list,openAccount};
