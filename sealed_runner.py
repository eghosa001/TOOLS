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
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQVZSOHd3S1l6eCt4eU5NRUVqTVdLQ1lHdGtML3QwSkc2TldKNnl2NFJkdjQ9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUFzR0lRRVRIYWZUWlZUWG9lcUJsZwpaRmFUZW0zTjk1a292eU1qeGtNNVVaWTJtN2RVNldja2VjNzRnR09CZnpJbjYwTTJVbnRPWWhEY1NaMHJHZ2NUClhTRFFZMkhROGhrOHZPTmZkSUducTZHYUNxM28yb1dCNzN3Z3BzMm5sZC9BT2hrZy83ZENZN2xvNVB3NEljZmkKMHo2eUtOMkc5V2V2eTVPQndHS2NseU9uejk3eDhUSWlUVWhBR1B4WFUrS3ExSFlTUWVoSFNyYUczS3MzYnRjdwpXdVdOWHVqOUlMR3M5ekRpclp3OXhsa1l0dFM4R1BaSEk5eCtBT1E3YkhCV0lMWkM3NmErUFJ1NDIxSmREeitjCjFOaHY4ZHFJS3J1THlnWlA1cWZsQ25semtZS3VJNVA4Qmt4eVYya2V1TU1sTEFHbVJXcE1mZS9UT0kvdGs3QTkKbkkrUXM2MEpOUHdJZUZlTkdNZ3d0VlJqcTA4V1I1RE0yMHo4Skx1eVdWTWVoS0RvS09ZSGsrNHFLY3h6R1NkRwp6MW9HcHEzd3pGM1kyMEt2aHl4Mkp3dzg3L1dXYXFTK0MvNThiWFF6UVZMYlBIYmdpdzBpam1wdnBVWUV1ZjVmCkNsTUErNWMyOU90MEttYzV0VlQ4MnhrQ1F4MlE5dHpWTzhmaGJMbDBYN1kzQWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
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
  assert {"engine00","engine01","pck00","pck01","pck02","pck03","pck04","qa.tgz","capture.sh"} == names
  files=[{"name":r["name"],"size":r["size"],"sha256":r["sha256"]} for r in g["files"]]
  (ROOT/"files.json").write_bytes(canon(files))
  source_digest=sha(ROOT/"files.json")
  engine_h=hashlib.sha256()
  for name in ("engine00","engine01"):
   with open(ROOT/name,"rb") as f:
    for block in iter(lambda:f.read(1024*1024),b""):engine_h.update(block)
  assert engine_h.hexdigest()=="de5d01dc14d9216267d02ec20cd881b7f6b5f71104ad68595a54507b8f610913"
  pck_h=hashlib.sha256()
  for name in ("pck00","pck01","pck02","pck03","pck04"):
   with open(ROOT/name,"rb") as f:
    for block in iter(lambda:f.read(1024*1024),b""):pck_h.update(block)
  assert pck_h.hexdigest()=="b595b462258ce40b189ff68146daa499fd2fc9487b7ecdb3875680ae7130383c"
  assert sha(ROOT/"qa.tgz")=="8796ee5242d5ebbf206eebdc0ff22c5ae0d82e1d6309c2b3f5f9085ebf194187"
  stage="SDK-signature"
  import inspect
  from daytona.v0._sync.filesystem import FileSystem
  inspect.signature(FileSystem.download_file).bind(None,"/tmp/probe","local-copy",30)
  inspect.signature(FileSystem.upload_file).bind(None,"local-copy","/tmp/probe",30)
  stage="SDK-list"
  c=Daytona().v0; a=active(c)
  assert len(a)==0
  report={"status":"READY_NO_WORKER_CREATED","run_id":RUN,"inputs_verified":len(files),"package_sha256":source_digest,"package_bytes":sum(r["size"] for r in files),"engine_sha256":engine_h.hexdigest(),"active_workers":len(a)}
  encrypted_report("preflight",report)
  (ROOT/"ready.json").write_bytes(canon({"package_sha256":report["package_sha256"],"engine_sha256":report["engine_sha256"]}))
  print("Preflight passed; zero worker created",flush=True)
 except Exception as e:
  encrypted_report("preflight",{"status":"PREFLIGHT_BLOCKED","stage":stage,"error_class":type(e).__name__,"run_id":RUN,"detail":str(e)[:500] if stage!="source-download" else "Source transfer/checksum failed; no plaintext URL returned."})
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
  s=c.create(CreateSandboxFromImageParams(name=name,image="python:3.12-trixie",resources=Resources(cpu=4,memory=8,disk=10),public=False,ephemeral=True,auto_stop_interval=5,auto_delete_interval=0,ttl_minutes=15),timeout=100)
  report["worker_created"]=True;report["worker_id"]=s.id
  print("One private worker started",flush=True)
  stage="direct-SDK-roundtrip"
  execute(s,"umask 077; mkdir -p /tmp/daytona-task; printf 'native-recording-marker' >/tmp/daytona-task/probe",20)
  s.fs.upload_file(str(ROOT/"capture.sh"),"/tmp/daytona-task/test-upload",30)
  s.fs.download_file("/tmp/daytona-task/test-upload",str(ROOT/"test-upload"),30)
  assert (ROOT/"test-upload").read_bytes()==(ROOT/"capture.sh").read_bytes()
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
  remaining=int(11.5*60-(time.monotonic()-created_at));assert remaining>240
  try:
   report["capture_resolution"]="1280x720"
   execute(s,"timeout "+str(remaining)+" bash /tmp/daytona-task/capture.sh",remaining+10)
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



