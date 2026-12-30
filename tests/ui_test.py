import os,sys; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SHOTS=os.environ.get("SHOTS","/tmp"); sys.path.insert(0,ROOT+"/src")
import sys,os,time,subprocess,traceback
import moteur as m
m.REMOTE_TYPES=("alias",)
import passerelle as p
from gi.repository import GLib,Gtk
H=os.path.expanduser("~"); D=H+"/nuage"; OUT=SHOTS+"/"
for d in ("Photos été 2026","Factures","Travail"): os.makedirs(f"{D}/{d}")
for n,s in (("CV Marie.pdf",240000),("Budget.ods",18000),("Recette tarte.txt",900),("Vacances.jpg",3400000)): open(f"{D}/{n}","wb").write(os.urandom(s))
os.makedirs(H+"/Documents"); open(H+"/Documents/gros.bin","wb").write(os.urandom(60_000_000)); open(H+"/lettre.odt","w").write("bonjour")
app=p.App()
def shot(n): subprocess.run(["import","-window","root",OUT+n+".png"])
def snap(n):
    def f(): shot(n)
    return f
W=lambda: app.win
def connect():
    assert W().root.get_visible_child_name()=="welcome"
    m.call("config","create","Dropbox","alias",f"remote={D}"); app.reload()
def check_list():
    assert W().root.get_visible_child_name()=="main"; print("liste",W().files.names()); assert len(W().files.names())==7
def sel(): W().files.tree.get_selection().select_path(3)
def upload(): W().files.upload([H+"/lettre.odt"])
def uploaded(): assert "lettre.odt" in W().files.names(), W().files.names()
def fetch(): W().files.fetch([("Budget.ods",False),("Photos été 2026",True)],H)
def fetched():
    print("en attente",[j.title for j in app.jobs.pending]); print(os.listdir(H)); [print("DIALOGUE",t.props.text,t.props.secondary_text) for t in Gtk.Window.list_toplevels() if isinstance(t,Gtk.MessageDialog)]
    assert os.path.exists(H+"/Budget.ods") and os.path.isdir(H+"/Photos été 2026")
def ops():
    f=W().files; os.makedirs(H+"/VideLocal"); f.upload([H+"/VideLocal"]); f.simple("r",("moveto","Dropbox:lettre.odt","Dropbox:lettre 2.odt")); f.simple("d",("purge","Dropbox:Travail"),("deletefile","Dropbox:Vacances.jpg"))
def opsok(): n=W().files.names(); print(n); assert "VideLocal" in n and "lettre 2.odt" in n and "lettre.odt" not in n and "Travail" not in n and "Vacances.jpg" not in n
def enter(): W().files.load("Factures")
def empty(): assert W().files.names()==[]
def folder(): W().stack.set_visible_child_name("folder")
def on(): W().folder.switch.set_active(True)
def mounted():
    assert m.is_mounted(H+"/"+m.T("Dropbox en ligne")); assert os.path.exists(m.AUTOSTART); assert "CV Marie.pdf" in os.listdir(H+"/"+m.T("Dropbox en ligne"))
def backups():
    W().stack.set_visible_child_name("backups")
    os.environ["RCLONE_BWLIMIT"]="12M"
    b=m.new_backup("Dropbox","send",H+"/Documents","Sauvegarde PC",60); c=m.new_backup("Dropbox","send",H,"Tout",0)
    app.settings.backups.extend([b,c]); app.settings.save(); app.run_backup(b); app.run_backup(c,quiet=True)
def backed():
    b,c=app.settings.backups; print(b["error"],c["error"]); assert b["last_ok"] and ("contient" in c["error"] or "contains" in c["error"]); assert not W().revealer.get_reveal_child()
def dlg(): GLib.idle_add(lambda: p.BackupDialog(W(),"Dropbox",app.settings,app.settings.backups[0]).get() and False)
def closedlg(): [t.response(Gtk.ResponseType.CANCEL) for t in Gtk.Window.list_toplevels() if isinstance(t,Gtk.Dialog) and t.get_visible()]
def pick(): GLib.idle_add(lambda: print("choisi",repr(p.FolderPicker(W(),"Dropbox").pick())) and False)
def okdlg(): [t.response(Gtk.ResponseType.OK) for t in Gtk.Window.list_toplevels() if isinstance(t,Gtk.Dialog) and t.get_visible()]
def close(): W().closing(); assert not W().get_visible()
def reopen(): W().present()
def off(): app.set_mount("Dropbox",False)
def unmounted(): assert not m.is_mounted(H+"/"+m.T("Dropbox en ligne"))
def on2(): app.set_mount("Dropbox",True)
def disc(): app.disconnect_account()
def disced(): assert W().root.get_visible_child_name()=="welcome"; assert not app.settings.backups; assert not os.path.exists(m.AUTOSTART); assert not m.is_mounted(H+"/"+m.T("Dropbox en ligne")); print("UI OK")
def end(): app.leave()
steps=[(1500,snap("1-bienvenue")),(1,connect),(2000,check_list),(1,sel),(400,snap("2-fichiers")),(1,upload),(2500,uploaded),(1,fetch),(2500,fetched),(1,ops),(3500,opsok),(1,enter),(1200,empty),(1,snap("3-vide")),(1,folder),(500,on),(4000,mounted),(1,snap("4-dossier")),(1,backups),(2500,snap("5-copies")),(7000,backed),(1,dlg),(900,snap("6-dialogue")),(1,closedlg),(400,pick),(1200,snap("7-choix")),(1,okdlg),(500,close),(500,reopen),(1,off),(3000,unmounted),(1,on2),(3000,mounted),(1,disc),(4000,disced),(1,end)]
def nxt():
    if not steps: return False
    d,f=steps.pop(0)
    def r():
        try: f()
        except Exception: traceback.print_exc(); print("ECHEC",f.__name__); shot("echec-"+f.__name__)
        nxt(); return False
    GLib.timeout_add(d,r); return False
GLib.timeout_add(1500,nxt)
app.run(["x"])
print("terminé")
