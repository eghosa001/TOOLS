import base64,hashlib,json,os,pathlib,struct,subprocess,time,secrets,tarfile,zipfile,gzip,shutil,urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image,ImageDraw
ROOT=pathlib.Path(os.environ['RUNNER_TEMP'])/'sealed-session';ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode('LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQXYxMHpCK1dEZzFlUzZrV3ViQUJhREhUQWs5ZnhXNi92VHhpVkVTdlJhVkU9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo='))
RECIP=serialization.load_pem_public_key(base64.b64decode('LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUF1QVlzMGJaZkRMNldHMW04NXV5cwovK2E3ZXpJUUVJSWdNOVdGUmUvdjZFcjNhK1RudTRVN01leDZvMHJSeGVLUUFnVWhLSE5jWjd3NkR0U0NNbUltCkFYVHBIUkxJUyt4Q2MvcHJwTFEzMTg0bys2NzJZc0w5RnlVWkpGV2hPZTFybjBiU1NjcFRPUFM2OWtFL0RGQ0gKTGRleWtWcXZUSU03SE41bTcyZVJPNkVlNW0xa2pDTnJZdmJIcTA0MzVsRWpzaFJicWFlenE4U2ZPeWFSU2ZBWgptNkZ1d2ZFNHAwTFFWckFVbjI2cTk4eCtWSUZjNzE4UFVlY01DMDdHcE9jcG5oR2c1K3BsU0dueVhoT1BIUVlTCi80SlVDdGJqQ0JvaG5rRUxtZGpvZ0pqc3phanBnZE9uZlR0N0tNTHhkNG50L1UxeGtVNFBYd2VncDRYbVNQc1kKQVk2OTZwZ2RCaElUYjlBaVRKU2ppQkE0bEI0VWZ3bnc0NXhadytJVnVsUlNpNjVyUXNFOTF1dkJVdC9VZDZabQpWQ0kvNjBqK1JSQzFkRmZCNDhsZUV1MjZnSGE2b0FjZy9yRlR6VWxEdVA4VHUySkxFM1BvaFIybkhEZm9WVzFsClZ6UmlZN3RCQnppRnVKek5ocmFsTDc3WEZPOGJaSGNuOTU2cEZETHdLbnl0QWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=='))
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
def proof():
 t=time.monotonic();out=ROOT/'cedar_rasters';out.mkdir()
 receipt={'worker_created':False,'complete':False};p=ROOT/'gravity-racing';log=ROOT/'cedar_native.log'
 try:
  m=json.loads((ROOT/'manifest.json').read_bytes());join('source.tgz',['src00','src01','src02','src03','src04'],m['source_pack_sha'])
  with tarfile.open(ROOT/'source.tgz') as z:z.extractall(ROOT,members=(x for x in z.getmembers() if x.name.startswith('gravity-racing/')),filter='data')
  assert sha(p/'race.gd')==m['baseline_race_sha']
  with tarfile.open(ROOT/'v392.tgz') as z:
   for x in z.getmembers():
    if x.isfile() and x.name.startswith('source_delta/'):
     name=pathlib.Path(x.name).name
     if name=='wheel.gd':dest=p/'addons/gevp/scripts/wheel.gd'
     elif name in ['race.gd','tabletop_hill_v39.gdshader','tabletop_plastic.gdshader','tabletop_plastic_v384.gdshader']:dest=p/name
     else:continue
     dest.write_bytes(z.extractfile(x).read())
    if x.isfile() and x.name in ['matrix/seed45/state.json','matrix/seed45/runout.json']:(ROOT/('control_'+pathlib.Path(x.name).name)).write_bytes(z.extractfile(x).read())
  assert sha(p/'race.gd')=='5866036fc6ee0f70e5f66a1993dfbf354b922d0b35136b1c30bafe1ecc25d06d'
  assert sha(p/'addons/gevp/scripts/wheel.gd')=='11b9d262e73c34645c0e59f9f2daf2e1cb23bfad23d96067deb126ca0b3dd857'
  with tarfile.open(ROOT/'v393.tgz') as z:z.extractall(p,filter='data')
  assert sha(p/'race.gd')=='b9e6ab9a1eacf6ca6c30a8f316478d824c006c7f1b39580e257fd95b434b07a5'
  assert sha(p/'tabletop_hill_v393.gdshader')=='0612f99817f34c9d41a8727874b8e3fea74d0cf122e161cec9e2ea9ad9f84c6c'
  with (ROOT/'import.log').open('wb') as f:r=subprocess.run([str(ROOT/'godot'),'--headless','--path',str(p),'--editor','--import','--quit'],stdout=f,stderr=subprocess.STDOUT,timeout=210)
  assert r.returncode==0
  assert 'Parse Error:' not in (ROOT/'import.log').read_text(errors='replace')
  dst=ROOT/'seed45';dst.mkdir();(dst/'frames').mkdir();(dst/'poses').mkdir()
  args=['--tabletop-v38','--tabletop-v39','--tabletop-art-v393','--tabletop-hard-wheel-v392','--gravity','--seed=45','--camera=side','--no-intro']
  env=dict(os.environ,XDG_DATA_HOME=str(dst/'data'),XDG_CONFIG_HOME=str(dst/'config'),XDG_CACHE_HOME=str(dst/'cache'))
  with (ROOT/'physics.log').open('wb') as f:r=subprocess.run([str(ROOT/'godot'),'--headless','--path',str(p),'--fixed-fps','24','--']+args+['--capture-frames','--frame-dir='+str(dst/'frames'),'--pine-visual-qa','--pine-snapshot-dir='+str(dst/'poses')],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=180)
  assert r.returncode==0
  files=list((dst/'data').rglob('state.json'));assert len(files)==1
  for n in ['state.json','runout.json']:shutil.copy2(files[0].parent/n,ROOT/('candidate_'+n))
  control=json.loads((ROOT/'control_state.json').read_bytes());candidate=json.loads((ROOT/'candidate_state.json').read_bytes())
  checks={k:control[k]==candidate[k] for k in control if k in candidate}
  runout_control=json.loads((ROOT/'control_runout.json').read_bytes());runout_candidate=json.loads((ROOT/'candidate_runout.json').read_bytes())
  runout_checks={k:runout_control[k]==runout_candidate[k] for k in runout_control if k in runout_candidate}
  receipt.update(physical_exact=all(v for k,v in checks.items() if k!='camera_frames'),checks=checks,runout_checks=runout_checks,actual_result=candidate['result'],actual_frames=len(candidate['frames']),wheel_sha=sha(p/'addons/gevp/scripts/wheel.gd'),source_sha=sha(p/'race.gd'))
  assert receipt['physical_exact'] and all(v for k,v in runout_checks.items() if 'camera' not in k),'ART_PHYSICAL_REGRESSION'
  prefix=['xvfb-run','-a','-s','-screen 0 1280x720x24',str(ROOT/'godot'),'--path',str(p),'--rendering-method','gl_compatibility','--resolution','1280x720','--audio-driver','Dummy','--disable-vsync']
  expected=['overview','launch','merge','hairpin_one','hairpin_two','settled']
  env=dict(os.environ,LIBGL_ALWAYS_SOFTWARE='1',LP_NUM_THREADS='4')
  with log.open('wb') as f:r=subprocess.run(prefix+['--']+args+['--pine-stills='+str(out),'--pine-replay-dir='+str(dst/'poses')],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=210)
  frames={}
  for x in sorted(out.glob('*.png')):
   with Image.open(x) as im:assert im.size==(1280,720);im.verify()
   frames[x.name]={'sha256':sha(x),'bytes':x.stat().st_size}
  receipt.update(exit=r.returncode,frames=frames,complete=set(frames)=={n+'.png' for n in expected},elapsed_s=time.monotonic()-t)
  if all((out/(n+'.png')).exists() for n in expected):
   sheet=Image.new('RGB',(1280,1140),'#22282d');draw=ImageDraw.Draw(sheet)
   for i,n in enumerate(expected):
    x=i%2*640;y=i//2*380;sheet.paste(Image.open(out/(n+'.png')).resize((640,360)),(x,y+20));draw.text((x+8,y+3),n,fill='white')
   sheet.save(ROOT/'cedar_contact_sheet.jpg',quality=94)
 except Exception as ex:receipt.update(error=type(ex).__name__,detail=str(ex)[:300])
 (ROOT/'receipt.json').write_bytes(canon(receipt))
 arc=ROOT/'cedar_proof.tgz'
 with tarfile.open(arc,'w:gz') as z:
  for n in ['receipt.json','import.log','physics.log','candidate_state.json','candidate_runout.json','cedar_rasters','cedar_native.log','cedar_contact_sheet.jpg','seed45/poses']:
   if (ROOT/n).exists():z.add(ROOT/n,arcname=n)
 seal(arc.read_bytes(),ROOT/'cedar.enc','cedar')
 print('Encrypted native art-only proof ready.',flush=True)
if __name__=='__main__':
 import sys
 {'boot':boot,'prepare':prepare,'cedar':proof}[sys.argv[1]]()
