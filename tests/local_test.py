import os,sys; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SHOTS=os.environ.get("SHOTS","/tmp"); sys.path.insert(0,ROOT+"/src")
import sys,os,time,subprocess,traceback,json
import moteur as m
m.REMOTE_TYPES=("union",); D=os.environ["NUAGE"]; H=os.path.expanduser("~")
import passerelle as p
from gi.repository import GLib,Gtk
p.message=lambda w,t,x="",k=None:(print("   [message]",t,"|",x),msgs.append(t))[0]
p.confirm=lambda *a,**k:(print("   [confirm]",a[1],"|",a[2].replace("\n"," ")),True)[1]
msgs=[]
MB=1_000_000
def w(path,n=10,c=None): os.makedirs(os.path.dirname(path),exist_ok=True); open(path,"wb").write(c or os.urandom(n))
for i in range(6): w(f"{D}/Photos/2026/p{i}.jpg",5*MB)
w(f"{D}/Factures/f.pdf"); os.makedirs(D+"/Vide"); w(f"{D}/Films/a.mkv",90*MB); w(f"{D}/Films/b.mkv",90*MB); w(f"{D}/Gros/g1",150*MB); w(f"{D}/Gros/g2",150*MB); w(f"{D}/Moyen/m1",90*MB)
import tempfile; vide=tempfile.mkdtemp(dir="/var/tmp"); m.call("config","create","Dropbox","union",f"upstreams={D} {vide}:ro","create_policy=ff","search_policy=ff")
os.makedirs(m.CONFIG_DIR); json.dump({"prefs":{"min_free":0.05,"cache_max":1}},open(m.SETTINGS,"w"))
app=p.App(); shot=lambda n:subprocess.run(["import","-window","root",f"{SHOTS}/{n}.png"])
L=m.PREFS["base"]; S=lambda:app.settings; F=lambda:app.win.folder
def pin(f): return next(x for x in S().pins if x["folder"]==f)
idle=lambda:not app.busy() and not app.mounting
def ck(c,t): print(("ok   " if c else "ECHEC ")+t)
def scenario():
    yield lambda:app.names
    app.win.stack.set_visible_child_name("folder"); F().add_pin("Photos/2026"); F().add_pin("Factures"); F().add_pin("Vide")
    yield idle
    ck(len(os.listdir(L+"/Photos/2026"))==6 and os.path.exists(L+"/Factures/f.pdf") and pin("Vide")["ready"],"dossiers copiés en local")
    ck(m.pin_problem("Dropbox","Photos",S()) and not m.pin_problem("Dropbox","Photos/2025",S()),"chevauchement refusé, voisin accepté")
    w(L+"/Factures/nouv.txt"); w(D+"/Factures/distant.txt"); w(L+"/Vide/x.txt"); os.remove(L+"/Photos/2026/p0.jpg")
    for x in S().pins: app.sync_pin(x)
    yield idle; time.sleep(.2); yield idle
    ck(os.path.exists(D+"/Factures/nouv.txt") and os.path.exists(L+"/Factures/distant.txt"),"échange dans les deux sens")
    ck(not os.path.exists(D+"/Photos/2026/p0.jpg"),"suppression transmise"); ck(os.path.exists(D+"/Vide/x.txt"),"dossier d'abord vide, puis rempli")
    w(L+"/Factures/f.pdf",20); time.sleep(1.1); w(D+"/Factures/f.pdf",30); app.sync_pin(pin("Factures")); yield idle
    ck(len([x for x in os.listdir(D+"/Factures") if x.startswith("f")])==2,"conflit : deux versions "+str(sorted(os.listdir(D+"/Factures"))))
    for i in range(1,6): os.remove(f"{L}/Photos/2026/p{i}.jpg")
    w(L+"/Photos/2026/reste.txt"); app.sync_pin(pin("Photos/2026")); yield idle
    ck(pin("Photos/2026")["blocked"]=="deletes" and len(os.listdir(D+"/Photos/2026"))==5,"suppression massive bloquée"); F().refresh(); yield 600; shot("l1-bloque")
    F().force(pin("Photos/2026")); yield idle; ck(os.listdir(D+"/Photos/2026")==["reste.txt"],"suppression confirmée")
    os.remove(L+"/Photos/2026/reste.txt"); app.sync_pin(pin("Photos/2026")); yield idle; ck(pin("Photos/2026")["blocked"]=="empty","dossier vidé : bloqué")
    app.sync_pin(pin("Photos/2026"),resync=True); yield idle; ck(os.path.exists(L+"/Photos/2026/reste.txt") and not pin("Photos/2026")["blocked"],"récupération")
    # un seul dossier : streaming arrêté, puis actif
    M=H+"/Dropbox"; app.update_links(); yield lambda:not app.linking
    ck(os.path.islink(M+"/Factures") and os.path.exists(M+"/Photos/2026/reste.txt") and sorted(os.listdir(M))==["Factures","Photos","Vide"] and os.stat(M).st_mode&0o777==0o555,"streaming arrêté : dossiers locaux visibles, lecture seule")
    # streaming + cache
    app.set_mount("Dropbox",True); yield idle
    ck(sorted(os.listdir(M))==sorted(os.listdir(D)) and os.path.islink(M+"/Factures") and not os.path.islink(M+"/Films") and os.path.islink(M+"/Photos/2026"),"un seul dossier : local et en ligne ensemble")
    w(M+"/Factures/par_lien.txt"); ck(os.path.exists(L+"/Factures/par_lien.txt"),"écriture dans un dossier local"); w(M+"/racine.txt"); os.mkdir(M+"/Neuf"); yield 7000; ck(os.path.exists(D+"/racine.txt") and os.path.isdir(D+"/Neuf"),"écriture en ligne"); os.remove(M+"/racine.txt"); os.rmdir(M+"/Neuf")
    try: os.remove(M+"/Factures"); ck(False,"raccourci protégé")
    except OSError: ck(True,"raccourci protégé")
    for f in "ab": open(f"{M}/Films/{f}.mkv","rb").read()
    u,_=m.cache_usage("Dropbox"); ck(u>170*MB,f"cache rempli {u//MB} Mo, libre {m.free_space(H)//MB}"); F().refresh(); yield 800; shot("l2-cache")
    w(H+"/rempli",120*MB); F().add_pin("Moyen"); yield idle; os.remove(H+"/rempli")   # 90 Mo à caser en vidant le cache
    ck(os.path.exists(L+"/Moyen/m1") and not pin("Moyen")["error"],f"cache vidé pour faire la place, reste {m.cache_usage('Dropbox')[0]//MB} Mo"); ck(m.cache_usage("Dropbox")[0]<100*MB,"seule une partie du cache est vidée"); app.update_links(); yield lambda:not app.linking; ck(m.is_mounted(M) and os.path.islink(M+"/Moyen") and not os.path.exists(M+"/Moyen/.rclonelink"),"nouveau dossier local réuni")
    F().add_pin("Gros"); yield idle
    ck(pin("Gros")["error"] and not os.path.exists(L+"/Gros/g1") and m.free_space(H)>=50*MB,"trop gros : pause -> "+str(pin("Gros")["error"])); F().refresh(); yield 600; F().get_vadjustment().set_value(430); yield 400; shot("l3-place")
    # garde en cours de transfert
    w(D+"/Moyen/enorme",330*MB); os.environ["RCLONE_BWLIMIT"]="150M"; ck(pin("Moyen")["ready"],"prêt"); app.sync_pin(pin("Moyen")); yield idle; ck(pin("Moyen")["error"] and m.free_space(H)>20*MB,f"arrêt en cours de copie, libre {m.free_space(H)//MB} Mo : "+str(pin("Moyen")["error"]))
    print("   brut:",open(m.LOG).read()[-900:]); ck(pin("Moyen")["error"]==m.SPACE_MESSAGE,"message clair"); ck(pin("Moyen")["ready"],"état conservé"); os.environ.pop("RCLONE_BWLIMIT"); os.remove(D+"/Moyen/enorme"); time.sleep(1); app.sync_pin(pin("Moyen")); yield idle; ck(not pin("Moyen")["error"] and not [x for x in os.listdir(L+"/Moyen") if "partial" in x],"reprise après arrêt "+str(pin("Moyen")["error"])+str(os.listdir(L+"/Moyen")))
    w(D+"/Moyen/moins",300*MB); os.environ["RCLONE_BWLIMIT"]="60M"; app.sync_pin(pin("Moyen")); yield idle; os.environ.pop("RCLONE_BWLIMIT")
    ck(pin("Moyen")["error"]==m.SPACE_MESSAGE and not os.path.exists(L+"/Moyen/moins"),"réserve protégée : "+str(pin("Moyen")["error"])); os.remove(D+"/Moyen/moins"); app.sync_pin(pin("Moyen")); yield idle; ck(not pin("Moyen")["error"] and pin("Moyen")["ready"] and os.listdir(L+"/Moyen")==["m1"],"reprise 2 "+str(pin("Moyen")["error"]))
    # modification non envoyée conservée en vidant ; fichier ouvert
    f=open(M+"/Films/a.mkv","rb"); f.read(1); app.clear_cache("Dropbox"); yield idle; ck(msgs[-1:]==[m.T("Le cache n'a pas pu être vidé")] and m.is_mounted(M),"fichier ouvert : cache non vidé"); f.close()
    w(M+"/Films/vite.txt",c=b"important"); app.clear_cache("Dropbox"); yield idle; yield 8000
    ck(os.path.exists(D+"/Films/vite.txt") and open(D+"/Films/vite.txt").read()=="important","modification en attente préservée"); ck(m.cache_usage("Dropbox")[0]<MB,"cache vidé")
    # réglages
    F().cache_max.set_value(25); F().keep.set_active_id("24"); ck(F().apply_b.get_sensitive(),"Appliquer actif"); F().get_vadjustment().set_value(9999); yield 500; shot("l4-reglages"); mp=S().prefs["min_free"]
    app.apply_prefs({**F().chosen(),"min_free":mp}); yield idle
    a=subprocess.run("ps axww | grep '[r]clone.*mount'",shell=True,capture_output=True,text=True).stdout; ck("25000000000B" in a and "24h" in a,"réglages transmis à rclone")
    # retour en streaming
    app.unpin(pin("Moyen"),True); yield idle; yield lambda:not app.linking; ck(not os.path.islink(M+"/Moyen") and os.path.exists(M+"/Moyen/m1"),"repassé en streaming au même endroit"); ck(not os.path.exists(L+"/Moyen") and os.path.exists(D+"/Moyen/m1") and len(S().pins)==4,"place libérée après vérification")
    F().refresh(); yield 500; F().get_vadjustment().set_value(0); shot("l6-unique"); os.symlink("/etc/hosts",L+"/Factures/lien"); app.unpin(pin("Factures"),True); yield idle; ck(os.path.exists(L+"/Factures/lien") and any(x["folder"]=="Factures" for x in S().pins),"raccourci : copie conservée")
    app.unpin(pin("Vide"),False); ck(os.path.exists(L+"/Vide/x.txt"),"garder les fichiers")
    app.win.stack.set_visible_child_name("files"); app.win.files.load(""); yield 1500; app.win.files.tree.get_selection().select_path(1); yield 300; shot("l5-fichiers")
    ck([r[5] for r in app.win.files.store if r[1] in("Factures","Films")]==[m.T("✓ Local"),m.T("En ligne")] and [r[5] for r in app.win.files.store if r[1]=="Gros"]==[m.T("Local, en cours")],"colonne emplacement"); ck(app.win.files.covers_pin(["Photos"]),"suppression d'un dossier local protégée")
    app.pause_pin(pin("Factures"),True); ck(pin("Factures")["paused"],"pause"); app.leave()
g=scenario(); t0=[0]
def step(cond=None,start=None):
    try:
        if callable(cond) and not cond():
            if time.time()-start>60: print("ECHEC délai dépassé",[j.title for j in app.sync_jobs.pending],app.mounting); app.leave(); return False
            GLib.timeout_add(150,step,cond,start); return False
        c=next(g); GLib.timeout_add(c if isinstance(c,int) else 250,step,c if callable(c) else None,time.time())
    except StopIteration: print("FIN")
    except Exception: traceback.print_exc(); app.leave()
    return False
GLib.timeout_add(1500,step); app.run(["x"]); print("encore monté:",m.is_mounted(H+"/Dropbox"))
