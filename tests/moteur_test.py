import os,sys; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SHOTS=os.environ.get("SHOTS","/tmp"); sys.path.insert(0,ROOT+"/src")
import sys,os,time,threading,tempfile
import moteur as m
T=tempfile.mkdtemp()
print("rclone",m.rclone(),m.rclone_version())
def login():
    ev=threading.Event();r=[]
    l=m.Login(None,lambda u:r.append(("url",u[:30])),lambda *a:(r.append(a),ev.set())); return l,ev,r
l,ev,r=login(); ev.wait(30); print(r, m.accounts()); assert m.accounts()==["Dropbox"]
l,ev,r=login(); ev.wait(30); print(r[-1], m.accounts())
os.environ["PATH"]=os.environ["NOBROWSER"]+":"+os.environ["PATH"]
l,ev,r=login(); time.sleep(3); l.cancel(); ev.wait(10); print("annulé",r,m.all_remotes())
l=m.Login("Dropbox",lambda u:print("reconnexion url ok"),lambda *a:print("reco",a),True); time.sleep(3); l.cancel(); time.sleep(2); assert "Dropbox" in m.accounts()
try: m.listing("Dropbox","")
except m.RcloneError as e: print("hors ligne ->",e)
m.REMOTE_TYPES=("dropbox","alias")
D=T+"/nuage"; os.makedirs(D+"/Photos été"); open(D+"/Photos été/a b.txt","w").write("salut")
m.call("config","create","Test","alias",f"remote={D}")
print([i["Name"] for i in m.listing("Test","")], m.listing("Test","Photos été")[0]["Name"])
P=T+"/point monté"; mt=m.Mount("Test",P,m.Settings()); mt.start(); print("monté",mt.alive(),os.listdir(P))
open(P+"/nouveau.txt","w").write("x"); time.sleep(8); assert os.path.exists(D+"/nouveau.txt")
m2=m.Mount("Test",P,m.Settings()); m2.start(); assert m2.proc is None; mt.stop(); print("encore monté ?",m.is_mounted(P))
S=T+"/src test"; os.makedirs(S+"/vide"); open(S+"/f","w").write("v1")
b=m.new_backup("Test","send",S,"Copie",0); q=[]; ev=threading.Event()
J=m.Jobs(lambda *a:None,lambda j,ok,e,s:(q.append((ok,e)),ev.set()))
def go(b): ev.clear(); J.add(m.Job("t",m.backup_args(b))); ev.wait(60); return q[-1]
print(go(b)); assert open(D+"/Copie/f").read()=="v1" and os.path.isdir(D+"/Copie/vide")
open(D+"/Copie/f","w").write("plus recent!"); os.utime(S+"/f",(1e9,1e9)); open(D+"/Copie/autre","w").write("z"); print(go(b))
assert open(D+"/Copie/f").read()=="plus recent!" and os.path.exists(D+"/Copie/autre")
b["local"]="/nexiste"; print(go(b), m.backup_problem(b,m.Settings()))
print("TOUT OK")
