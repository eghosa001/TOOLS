import base64,hashlib,json,os,pathlib,struct,subprocess,time,secrets,tarfile,zipfile,gzip,shutil,urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image,ImageDraw
ROOT=pathlib.Path(os.environ['RUNNER_TEMP'])/'sealed-session';ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode('LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQUh3OWsvclJKWUswUTJOeVZqcyt2Yy9CQlhPUkMvMEtabzBoY3hHVWNpVVE9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo='))
RECIP=serialization.load_pem_public_key(base64.b64decode('LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUF0WHBrcTZHTXk2RWtVUDI4aHJUSQpVdS95OEgrY2d5NEFIWXJveUM1cm5TbmRsU29wOEZIcVpBbzFQc0RMR0k2djJtMTFpN2wwVmFpZ3kyMERZdVk1Cm5tZkJBdXcyRldqVnN5L0s3QzFnZVVOcmx4dGlrbmhUK0EwbGpDQk01RXhlMlFxRC9RS3Fzdys4N0UzbEdGTUIKWHBjRTZpVHdxQ2hxUHpRaXlzdWluTlpqV0cxMXRyM2NqS2FNYnBhbHlyNzNOVXJFQUFNUnFvUG9wcmo2ZjFhKwp1RmQxVGpTR3laVVozQXkvYUpodFZBNmVhcnlWUWxyZzA4VVcwRkdmUUM4NHJsbG82SVNRZ0VJL0I1dTlIWkNUCmlBQmFaQ0YvSGlPK1VGbkN5dFpCWEdLczZ5WjE3eHBDZGJnemcvZTZSNWlzV1I5MkxOM2tKOG00dmQ1N3Bwd3YKdTVnU0lCaG1iZ2Qxdmd0ZXZidXptcm1XaTA2bHNZQlJVQXlRNTNGYlRXSThCK3FvTlhrZ01GYW15ZnVYeSs0ZAozTVRpeGRWRHhTOVp1OFp0WmNsK0VjeEV3KzlaRWw4QmRBbGM2T1A5SzdxWmYvend2YjlQeFZEOTErbHBrKzJhCm8xZm1VWndTQ1J3UmIvc1JiZ2JZMzYzclFVMFk0YU01Zm1XS0k4enhMK2dUQWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=='))
RUN=os.environ['GITHUB_RUN_ID']; REPO=os.environ['GITHUB_REPOSITORY']; REF=os.environ['GITHUB_REF_NAME']
OAEP=padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None)
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def seal(data,dest,kind):
 key=secrets.token_bytes(32);nonce=secrets.token_bytes(12);aad=('sealed-output:'+RUN+':'+kind).encode()
 wrapped=RECIP.encrypt(key,OAEP)
 pathlib.Path(dest).write_bytes(b'SLD1'+struct.pack('>H',len(wrapped))+wrapped+nonce+struct.pack('>H',len(aad))+aad+AESGCM(key).encrypt(nonce,data,aad))
def getgrant():
 url='https://api.github.com/repos/'+REPO+'/contents/sealed_input.json';deadline=time.monotonic()+600
 while time.monotonic()<deadline:
  r=requests.get(url,headers={'Authorization':'Bearer '+os.environ['GH_TOKEN'],'Accept':'application/vnd.github+json','Cache-Control':'no-cache'},params={'ref':REF},timeout=15)
  if r.status_code==200:
   env=json.loads(base64.b64decode(r.json()['content']));data={k:env[k] for k in ['wrapped','nonce','cipher','aad']}
   SIGN.verify(base64.b64decode(env['sig']),canon(data))
   aad=env['aad'].encode();assert aad==('sealed-grant:'+RUN+':input').encode()
   priv=serialization.load_pem_private_key((ROOT/'runner.pem').read_bytes(),None)
   g=json.loads(AESGCM(priv.decrypt(base64.b64decode(env['wrapped']),OAEP)).decrypt(base64.b64decode(env['nonce']),base64.b64decode(env['cipher']),aad))
   assert g['run_id']==RUN and g['kind']=='input' and time.time()<g['expires']
   return g
  if r.status_code!=404:raise RuntimeError('GRANT_FETCH_'+str(r.status_code))
  time.sleep(6)
 raise TimeoutError('GRANT_WAIT_EXPIRED')
def streamed(rec):
 name=rec['name'];assert pathlib.Path(name).name==name and urllib.parse.urlsplit(rec['url']).scheme=='https'
 size=int(rec['size']);assert 0<size<160*1024*1024
 p=ROOT/name;h=hashlib.sha256();n=0
 with requests.get(rec['url'],stream=True,timeout=(20,90)) as r:
  if r.status_code!=200:raise RuntimeError('SOURCE_HTTP_'+str(r.status_code))
  with p.open('wb') as f:
   for b in r.iter_content(1048576):
    if not b:continue
    n+=len(b);assert n<=size;f.write(b);h.update(b)
 assert n==size and h.hexdigest()==rec['sha256']
def join(out,names,digest):
 with (ROOT/out).open('wb') as o:
  for n in names:
   with (ROOT/n).open('rb') as f:shutil.copyfileobj(f,o)
 assert sha(ROOT/out)==digest
def boot():
 key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
 (ROOT/'runner.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()));(ROOT/'runner.pem').chmod(0o600)
 (ROOT/'runner.pub.pem').write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
def prepare():
 g=getgrant()
 for rec in g['files']:streamed(rec)
 (ROOT/'manifest.json').write_bytes(canon({'verified_files':len(g['files']),'engine_sha':g['engine_sha'],'engine_pack_sha':g['engine_pack_sha'],'source_pack_sha':g['source_pack_sha'],'baseline_race_sha':g['baseline_race_sha']}))
 join('engine.gz',['engine00','engine01'],g['engine_pack_sha'])
 with gzip.open(ROOT/'engine.gz','rb') as f,(ROOT/'godot').open('wb') as out:shutil.copyfileobj(f,out)
 assert sha(ROOT/'godot')==g['engine_sha'];(ROOT/'godot').chmod(0o700);(ROOT/'empty').mkdir()
def draw(kind):
 t=time.monotonic();out=ROOT/(kind+'_rasters');out.mkdir()
 receipt={'worker_created':False,'kind':kind,'complete':False}
 log=ROOT/(kind+'_native.log')
 env=dict(os.environ,LIBGL_ALWAYS_SOFTWARE='1',LP_NUM_THREADS='4')
 prefix=['xvfb-run','-a','-s','-screen 0 1280x720x24',str(ROOT/'godot'),'--rendering-method','gl_compatibility','--resolution','1280x720','--audio-driver','Dummy','--disable-vsync']
 try:
  if kind=='chroma':
   with zipfile.ZipFile(ROOT/'chroma_qa.zip') as z:
    files=[n for n in z.namelist() if n.startswith('actual_states_8/') and n.endswith('.json')]
    assert len(files)==8
    for n in files:z.extract(n,ROOT)
   expect=['overview','launch','twin','curve','waves','bank','sprint','catch']
   cmd=prefix+['--path',str(ROOT/'empty'),'--main-pack',str(ROOT/'chroma.pck'),'--fixed-fps','30','--','replay','8',str(ROOT/'actual_states_8'),str(out)]
  else:
   stats=json.loads((ROOT/'physics_receipt.json').read_bytes())
   if not stats.get('selected_seed'):raise RuntimeError('NO_COMPLETE_ACTUAL_POSES')
   proj=ROOT/'gravity-racing';poses=ROOT/'matrix'/('seed'+str(stats['selected_seed']))/'poses'
   expect=['overview','launch','merge','hairpin_one','hairpin_two','settled']
   cmd=prefix+['--path',str(proj),'--','--tabletop-v38','--tabletop-v39','--tabletop-art-v392','--tabletop-hard-wheel-v392','--gravity','--seed='+str(stats['selected_seed']),'--camera=side','--no-intro','--pine-stills='+str(out),'--pine-replay-dir='+str(poses)]
  with log.open('wb') as f:p=subprocess.run(cmd,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=150 if kind=='cedar' else 65)
  frames={}
  for x in sorted(out.glob('*.png')):
   with Image.open(x) as im:assert im.size==(1280,720);im.verify()
   frames[x.name]={'sha256':sha(x),'bytes':x.stat().st_size}
  receipt.update(exit=p.returncode,frames=frames,complete=set(frames)=={n+'.png' for n in expect},elapsed_s=time.monotonic()-t)
  names=expect if kind=='cedar' else ['overview','launch','curve','waves','bank','catch']
  if all((out/(n+'.png')).exists() for n in names):
   sheet=Image.new('RGB',(1280,1140),'#22282d');d=ImageDraw.Draw(sheet)
   for i,n in enumerate(names):
    x=i%2*640;y=i//2*380;sheet.paste(Image.open(out/(n+'.png')).resize((640,360)),(x,y+20));d.text((x+8,y+3),n,fill='white')
   sheet.save(ROOT/(kind+'_contact_sheet.jpg'),quality=94)
 except Exception as ex:receipt.update(error=type(ex).__name__,detail=str(ex)[:300])
 (ROOT/(kind+'_receipt.json')).write_bytes(canon(receipt))
 arc=ROOT/(kind+'_proof.tgz')
 with tarfile.open(arc,'w:gz') as z:
  for n in [kind+'_rasters',kind+'_native.log',kind+'_contact_sheet.jpg',kind+'_receipt.json']+(['import.log'] if kind=='cedar' else []):
   if (ROOT/n).exists():z.add(ROOT/n,arcname=n)
 seal(arc.read_bytes(),ROOT/(kind+'.enc'),kind)
 print('Encrypted '+kind+' native proof ready.',flush=True)
def physics():
 from concurrent.futures import ThreadPoolExecutor
 import re
 receipt={'worker_created':False,'complete':False,'selected_seed':None};p=ROOT/'gravity-racing';matrix=ROOT/'matrix';matrix.mkdir()
 evidence=ROOT/'source_delta';evidence.mkdir()
 try:
  m=json.loads((ROOT/'manifest.json').read_bytes())
  join('source.tgz',['src00','src01','src02','src03','src04'],m['source_pack_sha'])
  with tarfile.open(ROOT/'source.tgz') as z:z.extractall(ROOT,members=(x for x in z.getmembers() if x.name.startswith('gravity-racing/')),filter='data')
  assert sha(p/'race.gd')==m['baseline_race_sha']
  control=ROOT/'control';control.mkdir()
  for name in ['v383.tgz','v384.tgz','v391.tgz']:
   with tarfile.open(ROOT/name) as z:
    for x in z.getmembers():
     if x.isfile() and pathlib.Path(x.name).name in ('race.gd','tabletop_plastic.gdshader','tabletop_plastic_v384.gdshader','tabletop_hill_v39.gdshader'):(p/pathlib.Path(x.name).name).write_bytes(z.extractfile(x).read())
     if name=='v391.tgz' and x.isfile() and ('/capture/state.json' in x.name or '/capture/runout.json' in x.name or x.name.endswith('/log')):
      match=re.search(r'/seed(4[5-8])/',x.name)
      if match:
       dst=control/match.group(1);dst.mkdir(exist_ok=True);(dst/pathlib.Path(x.name).name).write_bytes(z.extractfile(x).read())
  assert sha(p/'race.gd')=='e8adff85dcb20cf14be3b78a005794240ecd715cb3d1f63bc9001e99de24bf29'
  assert sha(p/'tabletop_hill_v39.gdshader')=='b6d880f24972166b2e56dd30ebe8a1919ffe13b11009ee0de47bd0858771795e'
  wheel=p/'addons/gevp/scripts/wheel.gd';shutil.copy2(wheel,evidence/'wheel_control.gd');shutil.copy2(p/'race.gd',evidence/'race_control.gd')
  patch=ROOT/'patch';patch.mkdir()
  with tarfile.open(ROOT/'patch.tgz') as z:z.extractall(patch,filter='data')
  with (ROOT/'patch.log').open('wb') as f:proc=subprocess.run(['python',str(patch/'patch.py'),str(p)],stdout=f,stderr=subprocess.STDOUT,timeout=15)
  assert proc.returncode==0,'Conditional exact archived wheel check did not pass'
  for path in [wheel,p/'race.gd',p/'tabletop_hill_v39.gdshader',p/'tabletop_plastic.gdshader',p/'tabletop_plastic_v384.gdshader']:shutil.copy2(path,evidence/path.name)
  with (ROOT/'import.log').open('wb') as f:proc=subprocess.run([str(ROOT/'godot'),'--headless','--path',str(p),'--editor','--import','--quit'],stdout=f,stderr=subprocess.STDOUT,timeout=210)
  assert proc.returncode==0
  logs=(ROOT/'import.log').read_text(errors='replace')
  if 'Parse Error:' in logs or 'Failed to load script' in logs:raise RuntimeError('IMPORT_SCRIPT_PARSE_FAILED')
  def motion(seed):
   dst=matrix/('seed'+str(seed));dst.mkdir();(dst/'frames').mkdir();(dst/'poses').mkdir()
   env=dict(os.environ,XDG_DATA_HOME=str(dst/'data'),XDG_CONFIG_HOME=str(dst/'config'),XDG_CACHE_HOME=str(dst/'cache'))
   cmd=[str(ROOT/'godot'),'--headless','--path',str(p),'--fixed-fps','24','--','--tabletop-v38','--tabletop-v39','--tabletop-hard-wheel-v392','--gravity','--seed='+str(seed),'--camera=side','--no-intro','--capture-frames','--frame-dir='+str(dst/'frames'),'--pine-visual-qa','--pine-snapshot-dir='+str(dst/'poses')]
   start=time.monotonic()
   with (dst/'log').open('wb') as f:proc=subprocess.run(cmd,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=135)
   files=list((dst/'data').rglob('state.json'));assert len(files)==1
   for n in ['state.json','runout.json']:shutil.copy2(files[0].parent/n,dst/n)
   data=json.loads((dst/'state.json').read_bytes());base=json.loads((control/str(seed)/'state.json').read_bytes())
   def summarize(s):
    result=s['result'];frames=s['frames'];early=[e for e in s['events'] if e.get('kind')=='impact' and e.get('other','').startswith('OuterGuard') and e.get('progress',999)<92]
    return {'result':result,'finish_n':sum(t>=0 for t in result.values()),'finish_speeds':s['finish_speeds'],'early_outer_guard':len(early),'contact_events':sum(e['kind']=='impact' for e in s['events']),'frames':len(frames),'max_speed':max(x[7] for f in frames for x in f['cars'])}
   log=(dst/'log').read_text(errors='replace')
   return seed,{'exit':proc.returncode,'elapsed_s':time.monotonic()-start,'control':summarize(base),'candidate':summarize(data),'dnfs':[line for line in log.splitlines() if line.startswith('DNF ')],'runout':json.loads((dst/'runout.json').read_bytes()).get('all_contained'),'diagnostics':sum('wheel_diag' in f for f in data['frames']),'poses':len(list((dst/'poses').glob('*.json'))),'state_sha':sha(dst/'state.json')}
  with ThreadPoolExecutor(max_workers=2) as pool:results=dict(pool.map(motion,[45,46,47,48]))
  receipt['matrix']=results
  total=sum(v['candidate']['finish_n'] for v in results.values());early=sum(v['candidate']['early_outer_guard'] for v in results.values())
  selectable=[k for k,v in results.items() if v['poses']==8 and v['candidate']['finish_n']==4]
  if not selectable:selectable=[k for k,v in results.items() if v['poses']==8]
  receipt.update(complete=True,finish_count=total,early_outer_guard=early,selected_seed=selectable[0] if selectable else None,pass_gate=total>=15 and early==0 and all(v['runout'] for v in results.values()))
 except Exception as ex:receipt.update(error=type(ex).__name__,detail=str(ex)[:450])
 (ROOT/'physics_receipt.json').write_bytes(canon(receipt))
 arc=ROOT/'physics-proof.tgz'
 with tarfile.open(arc,'w:gz') as z:
  for n in ['physics_receipt.json','patch.log','import.log','source_delta']:
   if (ROOT/n).exists():z.add(ROOT/n,arcname=n)
  for d in sorted(matrix.glob('seed*')):
   for n in ['state.json','runout.json','log','poses']:
    if (d/n).exists():z.add(d/n,arcname=str(d.relative_to(ROOT)/n))
 seal(arc.read_bytes(),ROOT/'physics.enc','physics')
 print('Encrypted exact native physics diagnosis ready.',flush=True)
if __name__=='__main__':
 import sys
 {'boot':boot,'prepare':prepare,'physics':physics,'chroma':lambda:draw('chroma'),'cedar':lambda:draw('cedar')}[sys.argv[1]]()
