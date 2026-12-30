"""Jamais plus d'une icône près de l'horloge, que le bureau soit prêt avant, après, ou jamais."""
import os,sys; ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0,ROOT+"/src")
import passerelle as p
from gi.repository import Gio,GLib,Gtk
X='''<node><interface name="org.kde.StatusNotifierWatcher"><method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method><property name="RegisteredStatusNotifierItems" type="as" access="read"/><property name="IsStatusNotifierHostRegistered" type="b" access="read"/><property name="ProtocolVersion" type="i" access="read"/></interface></node>'''
seen=[]; made=[]
VAL={"RegisteredStatusNotifierItems":GLib.Variant("as",[]),"IsStatusNotifierHostRegistered":GLib.Variant("b",True),"ProtocolVersion":GLib.Variant("i",0)}
def call(c,s,pa,i,me,a,inv): seen.append(a.unpack()[0]); inv.return_value(None)
bus=Gio.DBusConnection.new_for_address_sync(os.environ["DBUS_SESSION_BUS_ADDRESS"],Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,None,None)
bus.register_object("/StatusNotifierWatcher",Gio.DBusNodeInfo.new_for_xml(X).interfaces[0],call,lambda c,s,pa,i,n:VAL[n],None)
own=lambda: Gio.bus_own_name_on_connection(bus,p.Tray.WATCHER,0,None,None)
real=Gtk.StatusIcon
class Spy(real):
    def __init__(self,**k): super().__init__(**k); made.append(self)
Gtk.StatusIcon=Spy
assert p.AppIndicator
class A:
    def __getattr__(self,n): return lambda *a:None
p.Tray.PATIENCE=2; loop=GLib.MainLoop()
def wait(ms): GLib.timeout_add(ms,loop.quit); loop.run()
def until(f):                    # les minuteurs de GLib sont arrondis à la seconde
    for _ in range(60):
        if f(): break
        wait(100)
    wait(500)
count=lambda t: sum(i.get_visible() for i in made)+bool(t.indicator)
new=lambda: (seen.clear(),made.clear(),p.Tray(A()))[2]
t=new(); t.show("passerelle-dropbox","x",True); wait(500); assert count(t)==0,"attendre le bureau"
until(lambda: t.classic); assert count(t)==1 and t.classic,"icône classique en relais"
name=own(); until(lambda: seen); assert count(t)==1 and t.indicator and not t.classic and len(seen)==1,(count(t),seen)
Gio.bus_unown_name(name); wait(1500); assert count(t)<=1,"barre redémarrée"
seen.clear(); name=own(); until(lambda: seen); assert count(t)==1 and len(seen)==1,(count(t),seen)
t.indicator.set_status(p.AppIndicator.IndicatorStatus.PASSIVE); t=new(); wait(4000); assert count(t)==1 and t.indicator and not made,"bureau déjà prêt"
print("ICONE OK")
