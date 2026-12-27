import base64, hashlib, json, os, pathlib, secrets, stat, struct, subprocess, sys, time, traceback, urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Generic sealed, one-worker transport. No user inputs are stored in this repository.
ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"sealed-session"
ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQVdicWdJdmRuZnJScytWRUwxbXN3TUFRdVg1VEFjNW1GTXl1YXlabkNoZTA9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUF1SjB4eDZZbm9NTzFOZ0xRc1FYZAoweThYQUYwamlib2IxMnR2TlluWEJGaTRHWXF4dldDVXdSeDBWNm9HRDM0TURBdWphWTE5cXpPL1V1NS8xUWE4Cnc3dnVXUHpsT0E3aGRIcWhpYi80NkFJZ0NyM1RhT0ZtVVpxT2gxdlNUVWRqWW1uTkxmWkF4S0FaUEwxUkFsNE0KZ3lRZWVwdEw0a3FmYzhDWVg0Uy9PTlQ1bmtSdVhMSVd6ak43WUNLVExvUU1KaGF0ZVlzTkpZZzF5eVlaSmZ6VwpCc0hKRWtYZjJLeGF5bmsrY3gwTGZOa0lZdFFVNndsVjBHNXJaNy9JV2pQWmlmNXRBUzBRYXl6SWZPNG9veERGCkR1b1ArWGlRMnhtMUh3QXV0SUZuRFJPWnBmbzc1dWwyWTZvakF1aU4xcXIrM1RCeEt1dUZSRCtqUFF3c2dBWEoKU2xvSDBnSWVnMnFBMUpoa2hkU3NIbUlOaG5zVXNYZmVZMWhLZjV4RkltQmhMWUVJb0hwZ0JsekV0SHF4TDRLMwpYeVd2Sms0bncyaVRhTkhlL3l2MlBaN0tNd2NwYnZoZHp3VExMZXcrQ0JHM21GK2VENlZ6aUhCSXdzWm55bXVICklVMWNvQWZIMC85NlpMYU1GSkFicWFGVDNkOUlSQk1CelBBbVdoK2c1b3lsQWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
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
 stage="grant"
 try:
  g=wait_grant("input",600)
  stage="source-download"
  names=set()
  for i,rec in enumerate(g["files"]):
   name=rec["name"]
   assert name==pathlib.Path(name).name and name not in names
   names.add(name)
   streamed(rec["url"],ROOT/name,rec["size"],rec["sha256"])
  stage="source-prepare"
  script=ROOT/"prepare_v37_cascade.py";script.write_bytes(UN(g["prepare_script"]))
  with open(ROOT/"prepare.log","wb") as log:
   p=subprocess.run([sys.executable,str(script)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,timeout=1100)
  if p.returncode!=0:raise RuntimeError("Private build blocked: "+(ROOT/"prepare.log").read_text(errors="replace")[-1800:])
  build=json.loads((ROOT/"build_receipt.json").read_text())
  stage="durable-archive"
  def archive_chunks(path,kind):
   rows=[]
   with open(path,"rb") as f:
    for i in range(8):
     b=f.read(55_000_000)
     if not b:break
     n=f"{kind}-{i:02d}"
     sealed_output(b,ROOT/(n+".enc"),n)
     rows.append({"kind":n,"size":len(b),"sha256":hashlib.sha256(b).hexdigest()})
   assert sum(x["size"] for x in rows)==path.stat().st_size
   return rows
  build["source_chunks"]=archive_chunks(ROOT/"unified_v37_cascade.tar.gz","unified-source")
  if build["car_pass"]:build["car_pck_chunks"]=archive_chunks(ROOT/"car_v37.pck","car-pck")
  if build["cascade_pass"]:build["cascade_pck_chunks"]=archive_chunks(ROOT/"cascade.pck","cascade-pck")
  proof=(ROOT/"headless_proof.tar.gz").read_bytes()
  sealed_output(proof,ROOT/"headless-proof.enc","headless-proof")
  build["headless_proof_sha256"]=hashlib.sha256(proof).hexdigest()
  build["headless_proof_bytes"]=len(proof)
  report={"status":"SOURCE_AND_QA_ARCHIVED","run_id":RUN,"inputs_verified":len(names),"build":build,"worker_created":False}
  encrypted_report("preflight",report)
  (ROOT/"ready.json").write_bytes(canon({"car_pass":build["car_pass"],"cascade_pass":build["cascade_pass"]}))
  print("Source/PCK and headless QA encrypted; no worker",flush=True)
 except Exception as e:
  encrypted_report("preflight",{"status":"PREFLIGHT_BLOCKED","stage":stage,"error_class":type(e).__name__,"run_id":RUN,"detail":str(e)[:1600] if stage!="source-download" else "Source transfer/checksum failed; no plaintext URL returned."})
  print("Preflight blocked; zero worker created",flush=True)
def preview():
 if not (ROOT/"ready.json").is_file():return
 import shutil,tarfile
 from PIL import Image
 ready=json.loads((ROOT/"ready.json").read_text())
 status={"worker_created":False}
 env=dict(os.environ,LIBGL_ALWAYS_SOFTWARE="1",LP_NUM_THREADS="4",XDG_DATA_HOME=str(ROOT/"data"),XDG_CONFIG_HOME=str(ROOT/"config"),XDG_CACHE_HOME=str(ROOT/"cache"))
 prefix=["xvfb-run","-a","-s","-screen 0 1280x720x24",str(ROOT/"godot"),"--path",str(ROOT/"empty"),"--rendering-method","gl_compatibility","--resolution","1280x720","--audio-driver","Dummy","--disable-vsync"]
 for name in ("car","cascade"):
  if not ready.get(name+"_pass"):
   status[name]="not attempted: headless gate failed";continue
  out=ROOT/(name+"_rasters");out.mkdir(exist_ok=True)
  if name=="car":
   argv=prefix+["--main-pack",str(ROOT/"car_v37.pck"),"--","--pine-ridge","--pine-authored","--pine-native-optimized","--pine-natural-pbr","--pine-diorama-v36","--pine-finish-runoff-v37","--gravity","--seed=48","--camera=side","--no-intro","--pine-stills="+str(out),"--pine-replay-dir="+str(ROOT/"car_poses")]
   expected={"first_crossing.png","catch_bay.png","settled.png"}
  else:
   argv=prefix+["--main-pack",str(ROOT/"cascade.pck"),"--","replay","4",str(ROOT/"cascade_poses"),str(out)]
   expected={"launch.png","peg.png","switchback.png","spiral.png","catch.png"}
  log=ROOT/(name+"_native_raster.log")
  try:
   began=time.monotonic()
   with log.open("wb") as f:
    result=subprocess.run(["timeout","180"]+argv,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=195)
   frames=[]
   for p in sorted(out.glob("*.png")):
    with Image.open(p) as im:assert im.size==(1280,720);im.verify()
    frames.append(p.name)
   status[name]={"exit":result.returncode,"elapsed":time.monotonic()-began,"frames":frames,"all_expected":set(frames)==expected,"source":"real native raster of exact saved headless physics poses; still only"}
  except Exception as e:status[name]={"error":type(e).__name__,"detail":str(e)[:500]}
 (ROOT/"raster_receipt.json").write_bytes(canon(status))
 with tarfile.open(ROOT/"native_rasters.tar.gz","w:gz") as t:
  t.add(ROOT/"raster_receipt.json",arcname="raster_receipt.json")
  for name in ("car","cascade"):
   if (ROOT/(name+"_rasters")).exists():t.add(ROOT/(name+"_rasters"),arcname=name+"_rasters")
   if (ROOT/(name+"_native_raster.log")).exists():t.add(ROOT/(name+"_native_raster.log"),arcname=name+"_native_raster.log")
 sealed_output((ROOT/"native_rasters.tar.gz").read_bytes(),ROOT/"native-rasters.enc","native-rasters")
if __name__=="__main__":
 {"bootstrap":bootstrap,"preflight":preflight,"preview":preview}[sys.argv[1]]()
