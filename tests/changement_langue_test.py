"""Choisir une langue l'enregistre, relance l'application, et elle s'affiche traduite."""
import os,sys,subprocess; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0,ROOT+"/src")
os.environ.pop("PASSERELLE_LANG",None)
import langue, passerelle as p
from gi.repository import GLib
assert langue.CODE=="en", langue.CODE        # LANG=C.UTF-8 : anglais par défaut
app=[]; original=p.App
class App(original):
    def __init__(self): super().__init__(); app.append(self)
p.App=App; relaunch=[]
os.execv=lambda exe,args: relaunch.append(args)
GLib.timeout_add(2000,lambda: app[0].set_language("fr"))
p.main()
def code(**env): return subprocess.run([sys.executable,"-c","import langue;print(langue.CODE,langue.T('Annuler'))"],cwd=ROOT+"/src",env={**os.environ,**env},capture_output=True,text=True).stdout.strip()
assert relaunch and relaunch[0][1].endswith("/src/passerelle.py"), relaunch
assert code()=="fr Annuler", code()
new=os.path.join(os.environ["HOME"],"vide"); os.mkdir(new)
E=dict(XDG_CONFIG_HOME=new)
for lang,want in (("fr_CH.UTF-8","fr"),("en_US.UTF-8","en"),("de_DE.UTF-8","en"),("C.UTF-8","en")): assert code(LANG=lang,**E).startswith(want),lang
assert code(LANG="de_CH.UTF-8",LANGUAGE="de:fr",**E).startswith("fr")
print("LANGUE OK")
