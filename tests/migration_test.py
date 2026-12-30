"""Passage des deux dossiers de la version 1.3 au dossier unique ; attente des envois avant de changer de cache."""
import os,sys,json,time; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0,ROOT+"/src")
import moteur as m
H=os.path.expanduser("~"); old=H+"/Dropbox hors ligne"; D=H+"/nuage"
def w(p,t="x"): os.makedirs(os.path.dirname(p),exist_ok=True); open(p,"w").write(t)
w(old+"/A/B/f"); os.mkdir(H+"/Dropbox en ligne"); w(D+"/A/B/f"); w(D+"/x/y")
pin={"id":"1","remote":"Dropbox","folder":"A/B","local":old+"/A/B","ready":True,"paused":False,"last_try":0,"last_ok":1,"error":None,"blocked":None}
os.makedirs(m.CONFIG_DIR); json.dump({"mounts":{"Dropbox":{"on":True,"path":H+"/Dropbox en ligne"}},"pins":[pin],"prefs":{"base":old}},open(m.SETTINGS,"w"))
s=m.Settings(); p=s.pins[0]
assert s.prefs["base"]==m.PREFS["base"] and p["local"]==m.PREFS["base"]+"/A/B" and os.path.exists(p["local"]+"/f") and not os.path.exists(old), s.data
assert p["linked"] and not p["ready"] and s.mount("Dropbox")["path"]==H+"/Dropbox" and not os.path.exists(H+"/Dropbox en ligne")
s.save(); assert m.Settings().data==s.data
os.makedirs(H+"/Dropbox"); w(H+"/Dropbox/officiel"); assert m.default_mount("Dropbox")!=H+"/Dropbox"     # application officielle
os.remove(H+"/Dropbox/officiel")
# un envoi en attente retarde le changement de cache
import tempfile; vide=tempfile.mkdtemp(dir="/var/tmp"); m.call("config","create","Dropbox","union",f"upstreams={D} {vide}:ro","create_policy=ff","search_policy=ff")
p["linked"]=False; mt=m.Mount("Dropbox",H+"/Dropbox",s); mt.start(); assert mt.shown==(False,{})
open(H+"/Dropbox/x/envoi","w").write("précieux"); time.sleep(.5); p["linked"]=True
assert mt._wanted()==(False,{}) and not mt.outdated(), "doit attendre l'envoi"
time.sleep(8); assert open(D+"/x/envoi").read()=="précieux" and mt.outdated()
assert mt.update_links() and os.path.islink(H+"/Dropbox/A/B") and os.path.exists(H+"/Dropbox/A/B/f") and os.path.exists(H+"/Dropbox/x/envoi")
mt.stop(); mt.show_links(); assert os.path.exists(H+"/Dropbox/A/B/f") and not os.path.exists(H+"/Dropbox/x")
s.data["pins"]=[]; mt.show_links(); assert os.listdir(H+"/Dropbox")==[] and os.stat(H+"/Dropbox").st_mode&0o777==0o755
w(H+"/Dropbox/perso/mien"); s.data["pins"]=[p]; mt.show_links(); assert os.listdir(H+"/Dropbox")==["perso"] and os.path.exists(H+"/Dropbox/perso/mien")
print("MIGRATION OK")
