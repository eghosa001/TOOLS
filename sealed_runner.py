import base64, hashlib, json, os, pathlib, secrets, stat, struct, subprocess, sys, time, traceback, urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from daytona import Daytona
from daytona.v0 import CreateSandboxFromImageParams, Resources

# Generic sealed, one-worker transport. No user inputs are stored in this repository.
ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"sealed-session"
ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQVNCaUpuRXdQN1FoUm5ub3lMcTcyMVdZVWgzY0dIbHgwNFpSOG5aWmY3ZFk9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUF3VVdqMDRGeWdMTmgveWIvUTBIZwpVeXpHVE5RdDFPbFl0QTJIUWVQa09BUEpjcE4vVko1WGI2ZUtKUk1scm5QRU1zTmRoOWp3ZFM3REhwS0NxaFYwCks2YW1vQXk3b1NmWFlFZG1BVFNBaUUzdVBDbDRrbVBIUDBrTWFvNVNLVkxoNHBCS00wYndhWVQzSFpXQmJzMnUKY1dFUXNGaUtuWWd4aVZIem1PcmxKVnRCanRNZUlaNk9YNTJqS2tYOUNmWWV0eEp4dFYwMEZaSVUwSjliUDdreQpRaGduRWlKVDhLMXVPbHhueUJ1TVFJOVlmbXpMUnFFUHNQVGpiY3dmVS9rL200clozdDR1Sm9MMCtQbDliMlliCnVuUFhMNjRCRG1tdUxGcEJoOUR4YTZtbTZXcFl2WHJ4dFJPRjFxME0vTXNwVGY5aVRlS3lJczZjNDllckJVUmMKREdzTjRGOVB1bnpVOHNZU0FqMTNzbjl2NnYyeHF3TExnL01VQnhSaEFLSnpsM2VLZkpRTDl4SFFXOGhZVkZTRwo4Q3J0VjFaV2xyZGN2REFFc0Y4cWRoUFlWWmVGUGViaUNuLzJaTGhtYUFJRDBlSVRUbXZJcEpHQUVnME42U1BaCjEwY0w4RTl1c2xNZWRwVW9RREdrMGhKUUh4eHNGN3dRZEE2S2dPK0ZaeUo1QWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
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
def sandbox_list(c):
 return list(c.list())
def active(c):
 rows=sandbox_list(c)
 return [s for s in rows if not any(k in str(s.state).lower().split(".")[-1] for k in ("destroyed","stopped","archived"))]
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
  if (ROOT/"native_preview.tar.gz").is_file():
   sealed_output((ROOT/"native_preview.tar.gz").read_bytes(),ROOT/"native-preview.enc","native-preview") 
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
  stage="SDK-signature"
  import inspect
  from daytona.v0._sync.filesystem import FileSystem
  inspect.signature(FileSystem.download_file).bind(None,"/tmp/probe","local-copy",30)
  inspect.signature(FileSystem.upload_file).bind(None,"local-copy","/tmp/probe",30)
  stage="SDK-list"
  c=Daytona().v0; a=active(c)
  assert len(a)==0
  report={"status":"READY_NO_WORKER_CREATED","run_id":RUN,"inputs_verified":len(names),"build":build,"package_sha256":source_digest,"package_bytes":sum(r["size"] for r in files),"engine_sha256":engine_h.hexdigest(),"active_workers":len(a)}
  encrypted_report("preflight",report)
  (ROOT/"ready.json").write_bytes(canon({"package_sha256":report["package_sha256"],"engine_sha256":report["engine_sha256"]}))
  print("Preflight passed; zero worker created",flush=True)
 except Exception as e:
  encrypted_report("preflight",{"status":"PREFLIGHT_BLOCKED","stage":stage,"error_class":type(e).__name__,"run_id":RUN,"detail":str(e)[:1600] if stage!="source-download" else "Source transfer/checksum failed; no plaintext URL returned."})
  print("Preflight blocked; zero worker created",flush=True)
def execute(s,cmd,timeout=30):
 r=s.process.exec(cmd,timeout=timeout)
 if r.exit_code!=0:raise RuntimeError("REMOTE_COMMAND_FAILED")
 return r.result
def render():
 report={"run_id":RUN,"status":"NOT_STARTED","worker_created":False,"cleanup_verified":False}; stage="gate"; s=None; c=None; name="sealed-render-"+RUN; created_at=None
 if not (ROOT/"ready.json").is_file():
  encrypted_report("status",report);return
 try:
  stage="authorization"
  g=wait_grant("start",600)
  ready=json.loads((ROOT/"ready.json").read_text())
  assert g["approved"] is True and g["wallet_free_confirmed"] is True and float(g["wallet_balance"])>65 and g["allow_one_worker"] is True
  assert g["package_sha256"]==ready["package_sha256"]==sha(ROOT/"files.json")
  assert g["engine_sha256"]==ready["engine_sha256"]
  c=Daytona().v0
  assert not active(c)
  stage="create-one";created_at=time.monotonic()
  s=c.create(CreateSandboxFromImageParams(name=name,image="python:3.12-trixie",resources=Resources(cpu=4,memory=8,disk=10),public=False,ephemeral=True,auto_stop_interval=5,auto_delete_interval=0,ttl_minutes=22),timeout=100)
  report["worker_created"]=True;report["worker_id"]=s.id
  print("One private worker started",flush=True)
  stage="direct-SDK-roundtrip"
  execute(s,"umask 077; mkdir -p /tmp/daytona-task; printf 'native-recording-marker' >/tmp/daytona-task/probe",20)
  s.fs.upload_file(str(ROOT/"SHA256SUMS"),"/tmp/daytona-task/test-upload",30)
  s.fs.download_file("/tmp/daytona-task/test-upload",str(ROOT/"test-upload"),30)
  assert (ROOT/"test-upload").read_bytes()==(ROOT/"SHA256SUMS").read_bytes()
  s.fs.download_file("/tmp/daytona-task/probe",str(ROOT/"probe"),30)
  assert (ROOT/"probe").read_bytes()==b"native-recording-marker"
  print("Tiny SDK roundtrip verified",flush=True)
  stage="direct-SDK-upload"
  # Only preflight-verified files. Upload bounded chunks separately.
  for f in json.loads((ROOT/"files.json").read_text()):
   n=f["name"]; assert sha(ROOT/n)==f["sha256"]
   s.fs.upload_file(str(ROOT/n),"/tmp/daytona-task/"+n,100)
   assert execute(s,"sha256sum /tmp/daytona-task/"+n,30).split()[0]==f["sha256"]
  print("All private inputs uploaded and verified",flush=True)
  stage="native-task"
  remaining=int(18.5*60-(time.monotonic()-created_at));assert remaining>300
  try:
   resolution="1280x720"
   report["capture_resolution"]=resolution
   execute(s,"timeout "+str(remaining)+" bash /tmp/daytona-task/run_native_v35.sh "+resolution,remaining+10)
   report["native_success"]=True
  except Exception:
   report["native_success"]=False
  print("Native task finished; securing exact result",flush=True)
  stage="direct-SDK-download"
  # Return only actual capture and small evidence, never raw frames.
  execute(s,"cd /tmp/daytona-task/results && tar -czf /tmp/daytona-task/result.tar.gz --ignore-failed-read --exclude=foley.wav --exclude=race_silent.mp4 . && split -b 8M /tmp/daytona-task/result.tar.gz /tmp/daytona-task/outpart-",60)
  remote_result=execute(s,"sha256sum /tmp/daytona-task/result.tar.gz",30).split()[0]
  parts=execute(s,"ls -1 /tmp/daytona-task/outpart-*",30).split()
  with open(ROOT/"result.tar.gz","wb") as f:
   for name in parts:
    assert name.startswith("/tmp/daytona-task/outpart-")
    dest=ROOT/pathlib.Path(name).name
    s.fs.download_file(name,str(dest),45)
    f.write(dest.read_bytes())
  assert sha(ROOT/"result.tar.gz")==remote_result
  report["result_sha256"]=remote_result
  report["result_bytes"]=(ROOT/"result.tar.gz").stat().st_size
  sealed_output((ROOT/"result.tar.gz").read_bytes(),ROOT/"result.enc","result")
  report["status"]="RESULT_CAPTURED" if report["native_success"] else "FAILED_NATIVE_QA_ARCHIVED"
  # Marble only if car is secured and enough time remains.
  if report["native_success"] and (ROOT/"marble.zip").is_file() and (time.monotonic()-created_at)<15*60:
   stage="marble"
   try:
    execute(s,"cd /tmp/daytona-task && unzip -q marble.zip && chmod +x marble_long/capture_native.sh && timeout 430 xvfb-run -a -s '-screen 0 1280x720x24' env GODOT=/tmp/daytona-task/godot ./marble_long/capture_native.sh /tmp/grand_sweep_capture 4",455)
    execute(s,"tar -czf /tmp/daytona-task/marble-result.tar.gz --exclude='*.avi' --exclude='*.wav' -C /tmp/grand_sweep_capture .",60)
    m=ROOT/"marble-result.tar.gz"
    s.fs.download_file("/tmp/daytona-task/marble-result.tar.gz",str(m),60)
    assert sha(m)==execute(s,"sha256sum /tmp/daytona-task/marble-result.tar.gz",30).split()[0]
    sealed_output(m.read_bytes(),ROOT/"marble-result.enc","marble-result")
    report["marble_sha256"]=sha(m)
   except Exception as e:
    report["marble_blocked"]=type(e).__name__
 except Exception as e:
  report.update(status="BLOCKED",stage=stage,error_class=type(e).__name__,detail=str(e)[:800] if stage not in ("direct-SDK-upload","direct-SDK-download") else "SDK transfer failed.")
 finally:
  if c is not None and created_at is not None:
   try:
    # Get exact unique worker by name even if create timed out; never touch another worker.
    exact=s if s is not None else next((x for x in sandbox_list(c) if x.name==name),None)
    if exact is not None:c.delete(exact,timeout=75,wait=True)
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
     if not any(x.name==name for x in sandbox_list(c)):break
     time.sleep(5)
    report["cleanup_verified"]=not any(x.name==name for x in sandbox_list(c))
    report["remaining_active_workers"]=len(active(c))
   except Exception as e:report["cleanup_error_class"]=type(e).__name__
  encrypted_report("status",report)
  print("Bounded worker ended; cleanup "+("verified" if report["cleanup_verified"] else "pending/none"),flush=True)
if __name__=="__main__":
 {"bootstrap":bootstrap,"preflight":preflight,"render":render}[sys.argv[1]]()

