import base64, hashlib, json, os, pathlib, secrets, stat, struct, subprocess, sys, time, traceback, urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Generic sealed, one-worker transport. No user inputs are stored in this repository.
ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"sealed-session"
ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQVN0TFpRRGtsdi9VMDg0R3BHMjNwV243V0tqb2NhTW9Gc1ZDRWViTkFlOHc9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUE2VlF6ZjdvNFM1ZE9sNUxYQkJmQwpYVFAzNTkzZ1N6VHZXckZqcXFqS2pHcUE2UDAzUStmSUtSRDkxa0MrdktWN3lnSTRScWx0RE1vUjJ4TzVkeDB5CjBaNmd6bUJxbTVlR0ViS01YdTRDOGpHaXlnZGNsZ2FGQjZKd3JCeXNKL2dlYlN3OEVEMHBGOUtnaFBhY1lhTUsKWkZvODBWQ2NjOEVEVURIZmh0RG5VSUJXRlFJN0g4WTlxY1ZwVEltNkJyZkNLL0RNK0FGdVA1Nkh6b0g3NTZHQwp0QTlrZFZOWkJCUG1BQnFIUWFXNkZHRDFHS0RTVlIwNCtwRUgraVlQZ3QxMkt4dmNEclIrNDBGdndtT0c3dy9FCkxLVzlsZDcyRGthNFN5TldsTi9YdVZIaDFGNXFRMzVhNSs2MGZ0S2FMRklxUSsrczJNTEZMOUxPYndZQ0pKZ1kKbXNUWmJpRkw1OVhyVll0NGdMYU96WkRoc0ZxMzJJQnNnL0ZPL1RlWFRpajBsU28wVGxkVmlxdTM3YzU0aU1FcQpCdmtVVU5LVjhJSU1PNGcyRml6VlovTEtpU0JlN1dTNEVLQ1U4UDRVdHBSd3kvY0tEbG5SVXdpUmFtUWdwY0QyCmR0djFEWEpWUzh4R0V2eVBGMXo3MHpOOUg4RDVmcTlTeHpoRkY4QTF3OUFMQWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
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
  prepare=ROOT/"prepare_batch.py";prepare.write_bytes(UN(g["prepare_script"]))
  with open(ROOT/"prepare.log","wb") as f:
   result=subprocess.run([sys.executable,str(prepare)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=780)
  if result.returncode!=0:
   raise RuntimeError("Private build failed: "+(ROOT/"prepare.log").read_text(errors="replace")[-1500:])
  files=json.loads((ROOT/"built_files.json").read_text())
  for f in files:
   assert f["size"]==(ROOT/f["name"]).stat().st_size and f["sha256"]==sha(ROOT/f["name"])
  (ROOT/"files.json").write_bytes(canon(files))
  source_digest=sha(ROOT/"files.json")
  build=json.loads((ROOT/"build_receipt.json").read_text())
  engine_h=hashlib.sha256()
  for name in ("godot_4.8.gz.part00","godot_4.8.gz.part01"):
   with open(ROOT/name,"rb") as f:
    for block in iter(lambda:f.read(1024*1024),b""):engine_h.update(block)
  assert engine_h.hexdigest()=="de5d01dc14d9216267d02ec20cd881b7f6b5f71104ad68595a54507b8f610913"
  stage="source-archive"
  assert build["source_bytes"]<=320_000_000
  chunks=[]
  with open(ROOT/"unified_source.tar.gz","rb") as source:
   for i in range(6):
    block=source.read(60_000_000)
    if not block:break
    kind=f"unified-source-{i:02d}"
    sealed_output(block,ROOT/(kind+".enc"),kind)
    chunks.append({"kind":kind,"size":len(block),"sha256":hashlib.sha256(block).hexdigest()})
  assert sum(x["size"] for x in chunks)==build["source_bytes"]
  build["source_chunks"]=chunks
  stage="durable-pck-proof"
  chunks=[]
  for i,path in enumerate(sorted(ROOT.glob("game_v35.pck.part*"))):
   n=f"native-pck-{i:02d}"; raw=path.read_bytes()
   sealed_output(raw,ROOT/(n+".enc"),n)
   chunks.append({"kind":n,"size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
  assert sum(x["size"] for x in chunks)==build["car_pck_bytes"]
  build["pck_chunks"]=chunks
  proof=(ROOT/"headless_proof.tar.gz").read_bytes()
  sealed_output(proof,ROOT/"headless-proof.enc","headless-proof")
  build["headless_proof_sha256"]=hashlib.sha256(proof).hexdigest()
  build["headless_proof_bytes"]=len(proof)
  report={"status":"READY_NO_WORKER_CREATED","run_id":RUN,"inputs_verified":len(names),"build":build,"package_sha256":source_digest,"package_bytes":sum(r["size"] for r in files),"engine_sha256":engine_h.hexdigest(),"worker_created":False}
  encrypted_report("preflight",report)
  (ROOT/"ready.json").write_bytes(canon({"package_sha256":report["package_sha256"],"engine_sha256":report["engine_sha256"]}))
  print("Exact headless source and PCK preflight passed; no worker created",flush=True)
 except Exception as e:
  encrypted_report("preflight",{"status":"PREFLIGHT_BLOCKED","stage":stage,"error_class":type(e).__name__,"run_id":RUN,"detail":str(e)[:1600] if stage!="source-download" else "Source transfer/checksum failed; no plaintext URL returned."})
  print("Preflight blocked; zero worker created",flush=True)
def preview():
 # This workflow intentionally has NO worker creation path and no Daytona secret.
 if not (ROOT/"ready.json").is_file():return
 import shutil,signal,tarfile
 from PIL import Image
 d=ROOT/"preview_frames";d.mkdir(exist_ok=True)
 log=ROOT/"preview.log";started=time.monotonic();first=None; note={}
 try:
  assert shutil.which("xvfb-run"),"Xvfb unavailable"
  env=dict(os.environ,LIBGL_ALWAYS_SOFTWARE="1",LP_NUM_THREADS="4",XDG_DATA_HOME=str(ROOT/"data"),XDG_CONFIG_HOME=str(ROOT/"config"),XDG_CACHE_HOME=str(ROOT/"cache"))
  args=["xvfb-run","-a","-s","-screen 0 1280x720x24",str(ROOT/"godot"),"--path",str(ROOT/"empty"),"--main-pack",str(ROOT/"game_v35.pck"),"--rendering-method","gl_compatibility","--resolution","1280x720","--audio-driver","Dummy","--fixed-fps","24","--disable-vsync","--","--capture-frames","--frame-dir="+str(d),"--pine-ridge","--pine-authored","--pine-native-optimized","--pine-natural-pbr","--pine-diorama-v36","--gravity","--seed=48","--camera=side","--no-intro"]
  snapshots=[]
  with log.open("wb") as f:
   p=subprocess.Popen(args,env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
   try:
    while time.monotonic()-started<165:
     frames=[]
     for q in sorted(d.glob("*.jpg")):
      try:
       with Image.open(q) as im:
        if im.size==(1280,720): im.verify();frames.append(q)
      except Exception:pass
     if frames and first is None:first=time.monotonic();note["startup_seconds_to_first_frame"]=first-started
     if frames:snapshots=[frames[0],frames[-1]] if len(frames)>1 else [frames[0]]
     if len(frames)>=12 or (first is not None and time.monotonic()-first>=25):break
     if p.poll() is not None:break
     time.sleep(1)
   finally:
    if p.poll() is None:
     os.killpg(p.pid,signal.SIGTERM)
     try:p.wait(timeout=5)
     except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
  note.update(status="ACTUAL_NATIVE_PREVIEW" if snapshots else "NO_COMPLETE_RASTER_FRAME",frame_count=len(frames),elapsed_seconds=time.monotonic()-started,source="native Godot4.8 viewport actual Compatibility/CPU software, no prerecorded motion")
  contents=log.read_text(errors="replace")
  if "SCRIPT ERROR" in contents or "Parse Error" in contents or "shader compilation failed" in contents:note["status"]="NATIVE_SHADER_OR_SCRIPT_ERROR"
  (ROOT/"preview_receipt.json").write_bytes(canon(note))
  with tarfile.open(ROOT/"preview.tar.gz","w:gz") as t:
   t.add(ROOT/"preview_receipt.json",arcname="preview_receipt.json");t.add(log,arcname="preview.log")
   for q in snapshots:t.add(q,arcname=q.name)
  sealed_output((ROOT/"preview.tar.gz").read_bytes(),ROOT/"native-preview.enc","native-preview")
 except Exception as e:
  encrypted_report("native-preview-error",{"status":"PREVIEW_BLOCKED","class":type(e).__name__,"message":str(e)[:500],"worker_created":False})
if __name__=="__main__":
 {"bootstrap":bootstrap,"preflight":preflight,"preview":preview}[sys.argv[1]]()
