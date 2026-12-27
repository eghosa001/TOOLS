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
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQXBmRE5HMXpML24wR0Zhc1ZHeGVGZktkUzN6dVlHVU52K05xWnlTODJHN1E9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUE0WXI2TzNlRFNYdUloU1Y5dmpYawpGQUxpTHhPakNJU3p4MTBxMmVxZ2tsNHA1S0pZTFU2cmJuRlhxdVFSM2c2cFFJMFRnTWl0WW5tTGp1UjNUK3l4CmtxUk1DTU5YU1FxbTZKbGJSOWc0R3JUSmxmTHFmcFR1T2hJcHhYK2dLcENSbEROWkJoeHlMK2trNEVrZWw2a20KU0ZYbDNva3RicUF2cnRBclRnM2VKVFJYTnVMbUpyY0dob0dZalBtcTRzUXpLK3kvNncvN1hVY0dYblYyV2lqYQphZDR2K0d3cFNMb2VHdURlUk0vT3lxTnc4Vzl4bk54STJxWGc1N1ZTOXZSeE94NDZXQmdmNVdTaU1SZzZKUHlFCmkwbng4aE5HUFVvc1UyeFpWMWtTcHRwZUNROTNuUHQyVjJNWE1MWEpKZkZYNzY2dkdPSm01bDZzemxuNHAzVnEKYUQ3VVhGa0RtM1BtZnBZbXJqRkgzaWF6dUFXeWkxKzcybDk2M09QdnEzY3d6dEtnRWQ4cFp0MlZpWEhJbGJueAprM29YQWFnV1pBSUl0aFpCMTRIcU1KUmRMZGxsalBGK0ovd2lqeGJFTXhDQjA4cGxDclI4V3lHanFCMFJBWHJECnBteTdmQjM2d01XMFM4NGt2bUNPZFdoL2lwQjRLSTJ1Vkw0RDcvZ2N3QTJUQWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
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
  # Read the exact already verified V36 PCK; do not rebuild any native project.
  assert {"capture_tools.tgz","run_native_v35.sh","game_v35.pck.part00","game_v35.pck.part01","game_v35.pck.part02","godot_4.8.gz.part00","godot_4.8.gz.part01","marble.zip","marble_delta.zip"} <= names
  engine_h=hashlib.sha256()
  for name in ("godot_4.8.gz.part00","godot_4.8.gz.part01"):
   with open(ROOT/name,"rb") as f:
    for block in iter(lambda:f.read(1024*1024),b""):engine_h.update(block)
  assert engine_h.hexdigest()=="de5d01dc14d9216267d02ec20cd881b7f6b5f71104ad68595a54507b8f610913"
  pack_h=hashlib.sha256()
  for name in ("game_v35.pck.part00","game_v35.pck.part01","game_v35.pck.part02"):
   with open(ROOT/name,"rb") as f:
    for block in iter(lambda:f.read(1024*1024),b""):pack_h.update(block)
  assert pack_h.hexdigest()=="9a6db1d6bb37ddf68a10133a5a641c4f05f238cc053c080bc29fa978f6af4130"
  import zipfile
  m=ROOT/"marble_staging";m.mkdir()
  for n in ("marble.zip","marble_delta.zip"):
   with zipfile.ZipFile(ROOT/n) as z:
    assert all(not pathlib.PurePosixPath(name).is_absolute() and ".." not in pathlib.PurePosixPath(name).parts for name in z.namelist())
    z.extractall(m)
  for n,h in json.loads((m/"SHA256_MANIFEST.json").read_text()).items():assert sha(m/n)==h
  with zipfile.ZipFile(ROOT/"marble_patched.zip","w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
   for p in sorted((m/"marble_long").rglob("*")):
    if p.is_file() and ".godot" not in p.parts and "qa" not in p.relative_to(m/"marble_long").parts:z.write(p,p.relative_to(m))
  (ROOT/"marble_patched.zip").replace(ROOT/"marble.zip")
  p=ROOT/"run_native_v35.sh";txt=p.read_text()
  assert "--pine-natural-pbr --gravity" in txt
  p.write_text(txt.replace("--pine-natural-pbr --gravity","--pine-natural-pbr --pine-diorama-v36 --gravity").replace("timeout 1040 xvfb-run","timeout 650 xvfb-run"))
  # Exact inputs plus prepared native capture harness and source bundle.
  keep=["run_native_v35.sh","capture_tools.tgz","game_v35.pck.part00","game_v35.pck.part01","game_v35.pck.part02","godot_4.8.gz.part00","godot_4.8.gz.part01"]
  (ROOT/"SHA256SUMS").write_text("".join(f"{sha(ROOT/n)}  {n}\n" for n in keep))
  files=[{"name":n,"size":(ROOT/n).stat().st_size,"sha256":sha(ROOT/n)} for n in ["SHA256SUMS",*keep,"marble.zip"]]
  (ROOT/"files.json").write_bytes(canon(files));source_digest=sha(ROOT/"files.json")
  stage="SDK-signature"
  import inspect
  from daytona.v0._sync.filesystem import FileSystem
  inspect.signature(FileSystem.download_file).bind(None,"/tmp/probe","local-copy",30)
  inspect.signature(FileSystem.upload_file).bind(None,"local-copy","/tmp/probe",30)
  stage="SDK-list"
  c=Daytona().v0; a=active(c)
  assert len(a)==0
  report={"status":"READY_NO_WORKER_CREATED","run_id":RUN,"inputs_verified":len(names),"car_pck_sha256":pack_h.hexdigest(),"marble_source_sha256":sha(ROOT/"marble.zip"),"package_sha256":source_digest,"package_bytes":sum(r["size"] for r in files),"engine_sha256":engine_h.hexdigest(),"active_workers":len(a)}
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
  # Prioritize the requested closer four-marble view first; prepare the same
  # official native engine and standard free software rendering dependencies.
  stage="prepare-native"
  execute(s,"cd /tmp/daytona-task && cat godot_4.8.gz.part* | gzip -dc >godot && chmod +x godot && python -m zipfile -e marble.zip .",60)
  execute(s,"if ! command -v xvfb-run >/dev/null || ! command -v ffmpeg >/dev/null; then APT=apt-get; if [ $(id -u) != 0 ]; then APT='sudo -n apt-get'; fi; timeout 100 $APT update -qq && DEBIAN_FRONTEND=noninteractive timeout 160 $APT install -y -qq xvfb xauth ffmpeg libgl1-mesa-dri libglx-mesa0 libgl1 python3-numpy libxrender1 libxrandr2 libxi6 libxcursor1 libxinerama1 libxkbcommon0 libfontconfig1 libdbus-1-3 unzip; fi",260)
  execute(s,"/tmp/daytona-task/godot --version",20)
  stage="marble"
  try:
   execute(s,"cd /tmp/daytona-task && chmod +x marble_long/capture_native.sh && timeout 180 xvfb-run -a -s '-screen 0 1280x720x24' env LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=4 GODOT=/tmp/daytona-task/godot ./marble_long/capture_native.sh /tmp/grand_sweep_capture 4",195)
   execute(s,"tar -czf /tmp/daytona-task/marble-result.tar.gz --exclude='*.avi' --exclude='*.wav' -C /tmp/grand_sweep_capture .",40)
   m=ROOT/"marble-result.tar.gz";s.fs.download_file("/tmp/daytona-task/marble-result.tar.gz",str(m),60)
   assert sha(m)==execute(s,"sha256sum /tmp/daytona-task/marble-result.tar.gz",30).split()[0]
   sealed_output(m.read_bytes(),ROOT/"marble-result.enc","marble-result")
   report["marble_success"]=True;report["marble_sha256"]=sha(m)
   print("Native marble result secured",flush=True)
  except Exception as e:
   report["marble_success"]=False;report["marble_blocked"]=type(e).__name__
   try:
    execute(s,"test -d /tmp/grand_sweep_capture && tar -czf /tmp/daytona-task/marble-failure.tar.gz --exclude='*.avi' --exclude='*.wav' -C /tmp/grand_sweep_capture .",40)
    m=ROOT/"marble-failure.tar.gz";s.fs.download_file("/tmp/daytona-task/marble-failure.tar.gz",str(m),30)
    sealed_output(m.read_bytes(),ROOT/"marble-result.enc","marble-result")
   except Exception:pass
  stage="native-car"
  remaining=int(18.8*60-(time.monotonic()-created_at))
  assert remaining>120
  budget=min(remaining,720)
  report["capture_resolution"]="1280x720";report["car_budget_seconds"]=budget
  try:
   execute(s,"timeout "+str(budget)+" bash /tmp/daytona-task/run_native_v35.sh 1280x720",budget+10)
   report["native_success"]=True
  except Exception:
   report["native_success"]=False
   # Preserve real captured frames as a silent labelled partial only if actual
   # motion has commenced (countdown is 54 frames at 24fps). No fake results.
   try:
    execute(s,"cd /tmp/daytona-task && n=$(find frames -maxdepth 1 -name '*.jpg' | wc -l); if [ $n -ge 80 ]; then timeout 55 ffmpeg -hide_banner -loglevel error -threads 3 -framerate 24 -i frames/%06d.jpg -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p results/Gravity_V36_Actual_Partial_Silent.mp4; fi",65)
   except Exception:pass
  stage="direct-SDK-download"
  execute(s,"cd /tmp/daytona-task/results && tar -czf /tmp/daytona-task/result.tar.gz --ignore-failed-read --exclude=foley.wav --exclude=race_silent.mp4 . && split -b 8M /tmp/daytona-task/result.tar.gz /tmp/daytona-task/outpart-",60)
  remote_result=execute(s,"sha256sum /tmp/daytona-task/result.tar.gz",30).split()[0]
  parts=execute(s,"ls -1 /tmp/daytona-task/outpart-*",30).split()
  with open(ROOT/"result.tar.gz","wb") as f:
   for name in parts:
    assert name.startswith("/tmp/daytona-task/outpart-")
    dest=ROOT/pathlib.Path(name).name;s.fs.download_file(name,str(dest),45);f.write(dest.read_bytes())
  assert sha(ROOT/"result.tar.gz")==remote_result
  report["result_sha256"]=remote_result;report["result_bytes"]=(ROOT/"result.tar.gz").stat().st_size
  sealed_output((ROOT/"result.tar.gz").read_bytes(),ROOT/"result.enc","result")
  report["status"]="RESULT_CAPTURED" if report["native_success"] and report["marble_success"] else "PARTIAL_NATIVE_QA_ARCHIVED"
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

