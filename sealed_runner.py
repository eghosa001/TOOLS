import base64, hashlib, json, os, pathlib, secrets, stat, struct, subprocess, sys, time, traceback, urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Generic sealed native raster-only transport; no worker capability. No user inputs are stored in this repository.
ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"sealed-session"
ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQVlvdEpHencvb25GREFtcFpydUlvZ3lsMGNoOFRPempLNEUzdm1oS042cnc9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUE2dWp4NmQxYzYyT1hHazZEUExDTQoydnIwVEQwUjFOUWJIcmdSNm1Ra3ZiYnFHL1RUN21kUkZxUmNkL1RhejdaQU1kaVhJOXRnVzBBMjRkSVNGVCs5Ci9XcHFWVUpJREZYU1dCREEyRGhDVTY2bFdjcEZ6TWNyRUc1RFF4R3BBcVRJUkpnMTlRZlppSWwrcG56RHdKU3IKMEFhang5bCtya0JBdjhBNXhPUHFrNWpPVHJ1TjN4Z21uQXVOUzNxRTcxNXJUeFB4TDh4cHRmbnQ0U1VtdERUSgpoNmJGTVVyYmh4cTZhaEpsREhjbGlLMXVLRW90d3MzL1lGekp5ZVZyUHF2aFEyR0VobS91VTI1Q2tBQVF3QlE0ClphRnQwWitUK1liYjA0Q0QzbzFmZVdSYThlZlpYdFJUVUhIZXowMzZ0Z3owOG50cnY1OEZBRWYvcWVyNUo4TnMKS3g1OGx1ekhKL1g2dFkvS09JRHBRazh5K0VYaytCeHd0RFBRNWVpS2pLWDJWQWpuTFJ1QWd4Z0RNZVo2S2FiNgpaVWM3eGkxTGppeWxHN2JBSnkvU2REQnhxaUlYWmVwUUhCR0t2ZFJiSHA5dUZkNWo5OENsM0wxc2xOTFpEeHJhCk93WVpnZ3lQOUk2OVhGUmw2dXlvOTVKMXVFSVE5TDl1MW9WTzVDMGU1d2I3QWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
RUN=os.environ["GITHUB_RUN_ID"]; REPO=os.environ["GITHUB_REPOSITORY"]; REF=os.environ["GITHUB_REF_NAME"]
B64=lambda x:base64.b64encode(x).decode()
UN=lambda x:base64.b64decode(x,validate=True)
OAEP=padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None)
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def sha(path):
 h=hashlib.sha256()
 with open(path,"rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def sealed_output(data,dest,kind):
 key=secrets.token_bytes(32);nonce=secrets.token_bytes(12);aad=("sealed-output:"+RUN+":"+kind).encode()
 wrapped=RECIP.encrypt(key,OAEP);cipher=AESGCM(key).encrypt(nonce,data,aad)
 # Binary: magic, length of wrapped key, key, nonce, 2-byte AAD length, AAD, ciphertext+tag
 pathlib.Path(dest).write_bytes(b"SLD1"+struct.pack(">H",len(wrapped))+wrapped+nonce+struct.pack(">H",len(aad))+aad+cipher)
def encrypted_report(name,obj):
 sealed_output(canon(obj),ROOT/(name+".enc"),name)
def decrypt_grant(env,kind):
 data={k:env[k] for k in ("wrapped","nonce","cipher","aad")}
 SIGN.verify(UN(env["sig"]),canon(data))
 aad=data["aad"].encode()
 assert aad==("sealed-grant:"+RUN+":"+kind).encode()
 priv=serialization.load_pem_private_key((ROOT/"runner.pem").read_bytes(),password=None)
 grant=json.loads(AESGCM(priv.decrypt(UN(data["wrapped"]),OAEP)).decrypt(UN(data["nonce"]),UN(data["cipher"]),aad))
 assert grant["run_id"]==RUN and grant["kind"]==kind and time.time()<grant["expires"]
 return grant
def wait_grant(kind,seconds):
 path="sealed_"+kind+".json"
 url="https://api.github.com/repos/"+REPO+"/contents/"+path
 deadline=time.monotonic()+seconds
 headers={"Authorization":"Bearer "+os.environ["GH_TOKEN"],"Accept":"application/vnd.github+json","Cache-Control":"no-cache"}
 while time.monotonic()<deadline:
  r=requests.get(url,headers=headers,params={"ref":REF},timeout=15)
  if r.status_code==200:
   env=json.loads(base64.b64decode(r.json()["content"]))
   return decrypt_grant(env,kind)
  if r.status_code==403 or r.status_code==429:
   raise RuntimeError("GITHUB_RATE_OR_ACCESS_LIMIT")
  if r.status_code!=404:raise RuntimeError("GRANT_FETCH_UNEXPECTED_HTTP")
  time.sleep(6)
 raise TimeoutError("GRANT_WAIT_EXPIRED")
def streamed(url,path,size,digest):
 assert urllib.parse.urlsplit(url).scheme=="https"
 size=int(size);assert 0<size<=160*1024*1024
 h=hashlib.sha256(); n=0
 with requests.get(url,stream=True,timeout=(20,90)) as r:
  if r.status_code!=200:raise RuntimeError("SOURCE_HTTP_"+str(r.status_code))
  with open(path,"wb") as f:
   for x in r.iter_content(1024*1024):
    if not x:continue
    n+=len(x)
    if n>size:raise RuntimeError("SOURCE_SIZE_EXCEEDED")
    f.write(x);h.update(x)
 assert n==size and h.hexdigest()==digest
def bootstrap():
 key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
 (ROOT/"runner.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
 (ROOT/"runner.pem").chmod(0o600)
 (ROOT/"runner.pub.pem").write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
 print("Handshake ready",flush=True)

def preflight():
 import gzip,shutil,tarfile
 stage="grant"
 try:
  g=wait_grant("input",600)
  stage="source-download"
  names=set()
  for rec in g["files"]:
   name=rec["name"]
   assert name==pathlib.Path(name).name and name not in names
   names.add(name)
   streamed(rec["url"],ROOT/name,rec["size"],rec["sha256"])
  stage="native-replay"
  with (ROOT/"godot.gz").open("wb") as out:
   for name in ("engine00","engine01"):
    with (ROOT/name).open("rb") as src:shutil.copyfileobj(src,out)
  assert sha(ROOT/"godot.gz")=="de5d01dc14d9216267d02ec20cd881b7f6b5f71104ad68595a54507b8f610913"
  with gzip.open(ROOT/"godot.gz","rb") as f,(ROOT/"godot").open("wb") as out:shutil.copyfileobj(f,out)
  assert sha(ROOT/"godot")=="282e94c68452b889e85f8ce42bc08ddc3bab8fce0633c567ddd4856c02e1942a"
  (ROOT/"godot").chmod(0o700)
  with tarfile.open(ROOT/"proof.tgz") as t:t.extractall(ROOT,filter="data")
  (ROOT/"empty").mkdir();(ROOT/"rasters").mkdir()
  env=dict(os.environ,LIBGL_ALWAYS_SOFTWARE="1",LP_NUM_THREADS="4")
  args=["xvfb-run","-a","-s","-screen 0 1280x720x24",str(ROOT/"godot"),"--path",str(ROOT/"empty"),"--rendering-method","gl_compatibility","--resolution","1280x720","--audio-driver","Dummy","--disable-vsync","--main-pack",str(ROOT/"cascade.pck"),"--","replay","4",str(ROOT/"poses"),str(ROOT/"rasters")]
  ts=time.monotonic()
  with (ROOT/"native.log").open("wb") as log:
   proc=subprocess.run(args,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=120)
  from PIL import Image
  frames={}
  for f in sorted((ROOT/"rasters").glob("*.png")):
   with Image.open(f) as im:assert im.size==(1280,720);im.verify()
   frames[f.name]={"sha256":sha(f),"bytes":f.stat().st_size}
  expected={n+".png" for n in ["overview","launch","peg","switchback","spiral","catch"]}
  report={"worker_created":False,"exit":proc.returncode,"elapsed_s":time.monotonic()-ts,"expected_complete":set(frames)==expected,"frames":frames,"source":"native raster of exact saved physics transforms"}
  (ROOT/"raster_receipt.json").write_bytes(canon(report))
  with tarfile.open(ROOT/"native_rasters.tar.gz","w:gz") as t:
   for name in ("rasters","native.log","raster_receipt.json"):t.add(ROOT/name,arcname=name)
  sealed_output((ROOT/"native_rasters.tar.gz").read_bytes(),ROOT/"native-rasters.enc","native-rasters")
  encrypted_report("preflight",report)
  print("Native raster proof encrypted. No cloud worker.",flush=True)
 except Exception as e:
  encrypted_report("preflight",{"status":"BLOCKED","stage":stage,"error_class":type(e).__name__,"detail":str(e)[:500] if stage!="source-download" else "checksum/transfer blocked"})
if __name__=="__main__":{"bootstrap":bootstrap,"preflight":preflight}[sys.argv[1]]()
