"""Passive, metadata-only ANCS tap. Listens to BlueZ PropertiesChanged on the
already-subscribed ANCS Notification Source / Data Source characteristics.
Does NOT call StartNotify or write anything. Prints event/flags/category/uid
for NS and only command id, uid and byte length for DS -- never text."""
import struct, time, dbus, dbus.mainloop.glib
from gi.repository import GLib
NS="9fbf120d-6301-42d9-8c58-25e699a21dbd"; DS="22eac6e9-24d6-4bb5-be44-b36ace7c7bfb"
EV={0:"Added",1:"Modified",2:"Removed"}
dbus.mainloop.glib.DBusGMainLoop(set_as_default=True); bus=dbus.SystemBus(); kind={}
def uuid_of(p):
    if p not in kind:
        try: kind[p]=str(dbus.Interface(bus.get_object("org.bluez",p),"org.freedesktop.DBus.Properties").Get("org.bluez.GattCharacteristic1","UUID")).lower()
        except Exception: kind[p]=""
    return kind[p]
def h(iface, ch, inv, path=None):
    if iface!="org.bluez.GattCharacteristic1" or "Value" not in ch: return
    u=uuid_of(path); b=bytes(ch["Value"]); t=time.strftime("%H:%M:%S")
    if u==NS and len(b)>=8:
        e,f,c,n=b[0],b[1],b[2],b[3]; uid=struct.unpack("<I",b[4:8])[0]
        print("%s RAW-NS %s flags=0x%02x%s cat=%d uid=%d"%(t,EV.get(e,e),f," PreExisting" if f&4 else " FRESH",c,uid),flush=True)
    elif u==DS:
        print("%s RAW-DS len=%d first_byte=%d%s"%(t,len(b),b[0] if b else -1,(" uid=%d"%struct.unpack("<I",b[1:5])[0]) if len(b)>=5 and b[0]==0 else ""),flush=True)
bus.add_signal_receiver(h,signal_name="PropertiesChanged",dbus_interface="org.freedesktop.DBus.Properties",bus_name="org.bluez",path_keyword="path")
print(time.strftime("%H:%M:%S"),"TAP READY",flush=True); GLib.MainLoop().run()
