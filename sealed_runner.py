import base64, hashlib, json, os, pathlib, secrets, stat, struct, subprocess, sys, time, traceback, urllib.parse
import requests
from cryptography.hazmat.primitives.asymmetric import rsa,padding
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# Generic sealed visual proof only. No worker capability. No user inputs are stored in this repository.
ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"sealed-session"
ROOT.mkdir(mode=0o700,exist_ok=True)
SIGN=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUNvd0JRWURLMlZ3QXlFQVJGRkhPWm8zelk1YWI0SHc2TDQ0My9aQnUvM0xqcjVpc2pLa2h3VFpoNEU9Ci0tLS0tRU5EIFBVQkxJQyBLRVktLS0tLQo="))
RECIP=serialization.load_pem_public_key(base64.b64decode("LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQm9qQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FZOEFNSUlCaWdLQ0FZRUFydDluRGJ4bTN2WFdsb1pGSWdTTAp2ZFJlQm9vUW1aVzRGRUUyREJBbXZtQ2xnN3ZpZ1hqYjZjQTRZaHV5WFM1M0s1eVlXc3JUOUs2UU8vdmV3WkJ1Ck01dFVRakt0QWxVSFdHcmowVzBJSGpKbDN4MW5nY21Vd2JTbjFYdjErQzVPUGVQT29DbE13Ym9USGhDbjM3L3UKaVlvZElGdFlCN1IvMWRia1FlNXUyQW9iK1VLWE1TQVhJcTErM2RienV2SUVSRFg4QWNiVTBPMElJMzk1WXZaOApmbEJIVGZoam5jT1N2OUxBb1ZreUFFWDJRUkt0NmtpcFBPYnk0Zm4waUlXaU5rRGJSaHpRRmFYc09Tb0FlL1djCjJqT0Y2SkI3UnNmT2RCdnBBaUh3ZG5uYTd3WDZxeTdoTVp3VUxONC9ZUTgwY204R0dRd1FzaGV5dGdzWDhFbWcKZGg4ay9Cb0xZZlRSdUUvemtDc3lqb2dsM2pMOGZHZGFCcWtMbk0yUWRTZmNMZzNEOTNlVU5LMDRhM3IrUHpZOAp1U1NNSG5HWXFIUWNncTJuZTRBaFFHY1pha0VwZUtwY3VxTnZjbTdFUXF5M3ZHMzIwbUpITlhqaVQ1a0JFUjNWClpmOWVGVU40YTdvU0l3YURuV3kxcVhuZjdTb2UxRzdrb3dobVBIdFBybWlIQWdNQkFBRT0KLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCg=="))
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
 import gzip,shutil,tarfile,zipfile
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
  stage="exact-pack-reconstruction"
  def join(output,names,digest):
   with (ROOT/output).open("wb") as out:
    for name in names:
     with (ROOT/name).open("rb") as f:shutil.copyfileobj(f,out)
   assert sha(ROOT/output)==digest
  join("godot.gz",["engine00","engine01"],"de5d01dc14d9216267d02ec20cd881b7f6b5f71104ad68595a54507b8f610913")
  join("cedar.pck",["cedar00","cedar01","cedar02"],"47975eaf097e5ae3b87fc8cd7cce0239d0f0346f6c55faff37d434291d261b55")
  with gzip.open(ROOT/"godot.gz","rb") as f,(ROOT/"godot").open("wb") as out:shutil.copyfileobj(f,out)
  assert sha(ROOT/"godot")=="282e94c68452b889e85f8ce42bc08ddc3bab8fce0633c567ddd4856c02e1942a"
  (ROOT/"godot").chmod(0o700)
  assert sha(ROOT/"chroma.pck")=="76ebb9beec90273123738690756c495a99e5e4ff2a379b20ca7c14445f1097fd"
  with tarfile.open(ROOT/"cedar_qa.tgz") as t:
   members=[x for x in t.getmembers() if "seed45_poses/" in x.name]
   t.extractall(ROOT,members=members,filter="data")
  with zipfile.ZipFile(ROOT/"chroma_qa.zip") as z:
   for name in z.namelist():
    if name.startswith("actual_states_4/") and name.endswith(".json"):
     z.extract(name,ROOT)
  stage="native-stills"
  (ROOT/"empty").mkdir()
  env=dict(os.environ,LIBGL_ALWAYS_SOFTWARE="1",LP_NUM_THREADS="4")
  prefix=["xvfb-run","-a","-s","-screen 0 1280x720x24",str(ROOT/"godot"),"--path",str(ROOT/"empty"),"--rendering-method","gl_compatibility","--resolution","1280x720","--audio-driver","Dummy","--disable-vsync"]
  spec=[
   ("cedar","cedar.pck",["--tabletop-v38","--tabletop-art-v384","--gravity","--seed=45","--camera=side","--no-intro","--pine-stills="+str(ROOT/"cedar_rasters"),"--pine-replay-dir="+str(ROOT/"seed45_poses")],["overview","launch","merge","hairpin_one","hairpin_two","settled"]),
   ("chroma","chroma.pck",["replay","4",str(ROOT/"actual_states_4"),str(ROOT/"chroma_rasters")],["overview","launch","twin","curve","waves","bank","sprint","catch"])
  ]
  receipt={"worker_created":False,"inputs_verified":len(names),"source":"actual native raster from exact real capture-mode and source-verified game physics poses","renders":{}}
  from PIL import Image,ImageDraw
  for k,pack,args,expected in spec:
   out=ROOT/(k+"_rasters");out.mkdir()
   ts=time.monotonic()
   log=ROOT/(k+"_native.log")
   cmds=prefix+["--main-pack",str(ROOT/pack)]
   if k=="chroma":cmds+=["--fixed-fps","30"]
   cmds+=["--"]+args
   try:
    with log.open("wb") as f:proc=subprocess.run(cmds,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=165 if k=="cedar" else 65)
    frames={}
    for p in sorted(out.glob("*.png")):
     with Image.open(p) as im:assert im.size==(1280,720);im.verify()
     frames[p.name]={"sha256":sha(p),"bytes":p.stat().st_size}
    receipt["renders"][k]={"exit":proc.returncode,"elapsed_s":time.monotonic()-ts,"frames":frames,"complete":set(frames)=={n+".png" for n in expected}}
    sheetnames=expected if k=="cedar" else ["overview","launch","curve","waves","bank","catch"]
    if all((out/(n+".png")).exists() for n in sheetnames):
     sheet=Image.new("RGB",(1280,1140),"#22282d");draw=ImageDraw.Draw(sheet)
     for i,n in enumerate(sheetnames):
      x=i%2*640;y=i//2*380;sheet.paste(Image.open(out/(n+".png")).resize((640,360)),(x,y+20));draw.text((x+8,y+3),n,fill="white")
     sheet.save(ROOT/(k+"_contact_sheet.jpg"),quality=94)
   except Exception as e:receipt["renders"][k]={"error":type(e).__name__,"detail":str(e)[:350]}
  (ROOT/"raster_receipt.json").write_bytes(canon(receipt))
  with tarfile.open(ROOT/"native-raster-proof.tar.gz","w:gz") as t:
   for name in ("cedar_rasters","chroma_rasters","cedar_native.log","chroma_native.log","cedar_contact_sheet.jpg","chroma_contact_sheet.jpg","raster_receipt.json"):
    if (ROOT/name).exists():t.add(ROOT/name,arcname=name)
  sealed_output((ROOT/"native-raster-proof.tar.gz").read_bytes(),ROOT/"native-rasters.enc","native-rasters")
  encrypted_report("preflight",receipt)
  print("Combined exact native still proof encrypted. No cloud worker.",flush=True)
 except Exception as e:
  encrypted_report("preflight",{"status":"BLOCKED","stage":stage,"error_class":type(e).__name__,"detail":str(e)[:500] if stage!="source-download" else "checksum/transfer blocked"})
if __name__=="__main__":{"bootstrap":bootstrap,"preflight":preflight}[sys.argv[1]]()
