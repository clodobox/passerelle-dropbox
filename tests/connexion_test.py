import os,sys; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); SHOTS=os.environ.get("SHOTS","/tmp"); sys.path.insert(0,ROOT+"/src")
import sys,subprocess
import moteur as m, passerelle as p
from gi.repository import GLib
app=p.App(); shot=lambda n:subprocess.run(["import","-window","root",f"{SHOTS}/{n}.png"])
def a(): app.login(); GLib.timeout_add(300,lambda: shot("8-attente") and False)
def b():
    print("comptes",app.names,"vue",app.win.root.get_visible_child_name(),"message:",app.win.files.empty.get_text()[:60]); assert app.names==["Dropbox"]; app.leave()
GLib.timeout_add(2000,lambda:a() and False); GLib.timeout_add(9000,lambda:b() and False)
app.run(["x"]); print("CONNEXION OK")
