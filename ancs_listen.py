import dbus, dbus.service, dbus.mainloop.glib, struct, collections, hashlib
import json, os, re, time, tempfile
from datetime import datetime
from gi.repository import GLib
BUS='org.bluez'; ADAPTER='/org/bluez/hci0'
ADAPTER_IFACE='org.bluez.Adapter1'
ADV_MGR_IFACE='org.bluez.LEAdvertisingManager1'; ADV_IFACE='org.bluez.LEAdvertisement1'
AGT_MGR_IFACE='org.bluez.AgentManager1'; AGT_IFACE='org.bluez.Agent1'
DEV_IFACE='org.bluez.Device1'; CHR_IFACE='org.bluez.GattCharacteristic1'
OM_IFACE='org.freedesktop.DBus.ObjectManager'; PROP_IFACE='org.freedesktop.DBus.Properties'
ANCS='7905f431-b5ce-4e99-a40f-4b1e122d00d0'
NS='9fbf120d-6301-42d9-8c58-25e699a21dbd'; CP='69d1d8f3-45e1-49a8-9821-9bbdfdaad9d9'; DS='22eac6e9-24d6-4bb5-be44-b36ace7c7bfb'
ADV_PATH='/motibeam/adv0'; AGENT_PATH='/motibeam/agent'
CATS={0:'Other',1:'IncomingCall',2:'MissedCall',3:'Voicemail',4:'Social/Message',5:'Schedule',6:'Email',7:'News',8:'Health',9:'Finance',10:'Location',11:'Entertainment'}
EVTS={0:'Added',1:'Modified',2:'Removed'}
def log(*a): print('[ancs]', *a, flush=True)
st={'cp':None,'ns_path':None,'ds_path':None,'ready':False,'dev':None}
dsbuf=bytearray()
pending={}
req_q=collections.deque()
busy={'v':False,'uid':None,'timer':None}
armed={'v':False,'timer':None}
seen=set(); seen_order=[]

SPOOL_DIR="/tmp/motibeam_notifications"; SPOOL_FILE=os.path.join(SPOOL_DIR,"queue.json"); SPOOL_MAX=20
SEEN_FILE=os.path.join(SPOOL_DIR,"seen.json"); SEEN_MAX=400
CONFIG_PATH=os.path.expanduser("~/.config/motibeam/notification_beam.json")
DEFAULT_CONFIG={"enabled":True,"quiet_hours":{"start":"22:00","end":"07:00"},
    "app_allowlist":[],"app_blocklist":["software update","system"],
    "privacy_mode":"full","max_preview_chars":120,"card_seconds":12}
APP_NAMES={"com.apple.mobilesms":"Messages","com.apple.mobilephone":"Phone",
    "com.apple.facetime":"FaceTime","com.apple.mobilecal":"Calendar",
    "com.apple.mobilemail":"Mail","com.apple.mobilemessenger":"Messages",
    "net.whatsapp.whatsapp":"WhatsApp","com.apple.mobileslideshow":"Photos"}

def friendly_app(appid):
    a=(appid or "").lower()
    if a in APP_NAMES: return APP_NAMES[a]
    return (appid.split(".")[-1].title() if appid else "Phone")

# --------------------------------------------------------------------- dedupe memory
def load_seen():
    try:
        with open(SEEN_FILE) as f: data=json.load(f)
        if isinstance(data,list):
            for h in data:
                if h not in seen: seen.add(h); seen_order.append(h)
    except Exception: pass

def save_seen():
    try:
        os.makedirs(SPOOL_DIR, exist_ok=True)
        fd,tmp=tempfile.mkstemp(dir=SPOOL_DIR, suffix=".tmp")
        with os.fdopen(fd,"w") as f: json.dump(seen_order[-SEEN_MAX:], f)
        os.replace(tmp, SEEN_FILE)
    except Exception: pass

def mark_seen(h):
    if h not in seen:
        seen.add(h); seen_order.append(h)
        if len(seen_order)>SEEN_MAX:
            for d in seen_order[:-SEEN_MAX]: seen.discard(d)
            del seen_order[:-SEEN_MAX]
        save_seen()

def notif_key(app,title,msg,date):
    return hashlib.sha1(("%s|%s|%s|%s"%(app,title,msg,date)).encode("utf-8","replace")).hexdigest()

def disarm_timer():
    if armed['timer'] is not None:
        try: GLib.source_remove(armed['timer'])
        except Exception: pass
        armed['timer']=None

def arm_check():
    if armed['v'] or armed['timer'] is not None: return
    def fire():
        armed['timer']=None
        if not req_q and not armed['v']:
            armed['v']=True
            log('armed: initial catch-up done ->', len(seen), 'known; NEW notifications now beam to the wall')
        return False
    armed['timer']=GLib.timeout_add(3000, fire)

# --------------------------------------------------------------------- config
def load_config():
    try:
        with open(CONFIG_PATH) as f: cfg=json.load(f)
        m=dict(DEFAULT_CONFIG); m.update(cfg); return m
    except FileNotFoundError:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH,"w") as f: json.dump(DEFAULT_CONFIG,f,indent=2)
        log("wrote default config ->", CONFIG_PATH); return dict(DEFAULT_CONFIG)
    except Exception as e:
        log("config error", e, "- using defaults"); return dict(DEFAULT_CONFIG)

def in_quiet_hours(cfg, now=None):
    try:
        qh=cfg.get("quiet_hours") or {}; start,end=qh.get("start"),qh.get("end")
        if not start or not end: return False
        now=now or datetime.now(); cur=now.hour*60+now.minute
        sh,sm=(int(x) for x in start.split(":")); eh,em=(int(x) for x in end.split(":"))
        s,e=sh*60+sm,eh*60+em
        return (s<=cur<e) if s<=e else (cur>=s or cur<e)
    except Exception: return False

def app_filtered(cfg, name):
    n=(name or "").lower()
    allow=[a.lower() for a in cfg.get("app_allowlist") or []]
    block=[b.lower() for b in cfg.get("app_blocklist") or []]
    if any(b in n for b in block): return True
    if allow and not any(a in n for a in allow): return True
    return False

def _strip(t): return re.sub(r"<[^>]+>","",t or "").strip()

def spool_write(entry):
    os.makedirs(SPOOL_DIR, exist_ok=True); q=[]
    try:
        with open(SPOOL_FILE) as f: q=json.load(f)
        if not isinstance(q,list): q=[]
    except Exception: q=[]
    q.append(entry); q=q[-SPOOL_MAX:]
    fd,tmp=tempfile.mkstemp(dir=SPOOL_DIR, suffix=".tmp")
    try:
        with os.fdopen(fd,"w") as f: json.dump(q,f)
        os.replace(tmp, SPOOL_FILE)
    except Exception:
        try: os.unlink(tmp)
        except OSError: pass

def to_wall(appid, title, body, cat):
    cfg=load_config()
    if not cfg.get("enabled",True): return
    friendly=friendly_app(appid)
    if in_quiet_hours(cfg): log("quiet hours - suppressed:", friendly); return
    if app_filtered(cfg, friendly) or app_filtered(cfg, appid):
        log("filtered app:", friendly); return
    title=_strip(title); body=_strip(body)
    mode=cfg.get("privacy_mode","full"); limit=int(cfg.get("max_preview_chars",120))
    is_call=(appid or "").lower() in ("com.apple.mobilephone","com.apple.facetime") \
            or cat in ("IncomingCall","MissedCall")
    if mode=="count": title, body = friendly, "1 notification"
    elif mode=="title": body=""
    if len(body)>limit: body=body[:limit-3]+"..."
    entry={"ts":time.time(),"app":friendly,"title":title or friendly,
           "body":body,"card_seconds":int(cfg.get("card_seconds",12)),
           "category":"call" if is_call else "message"}
    try: spool_write(entry); log(">> WALL:", friendly, "|", entry["title"], "|", entry["body"])
    except Exception as e: log("spool write failed:", e)

# --------------------------------------------------------------------- serialized attribute fetch
def finish(uid):
    if busy['timer'] is not None:
        try: GLib.source_remove(busy['timer'])
        except Exception: pass
        busy['timer']=None
    pending.pop(uid, None)
    busy['v']=False; busy['uid']=None
    dsbuf.clear()
    GLib.timeout_add(80, lambda:(process_next(),False)[1])
    if not req_q and not armed['v']:
        arm_check()

def process_next():
    if busy['v'] or not req_q: return
    uid=req_q.popleft()
    busy['v']=True; busy['uid']=uid
    dsbuf.clear()
    cmd=(bytes([0])+struct.pack('<I',uid)+bytes([0])
         +bytes([1])+struct.pack('<H',120)
         +bytes([3])+struct.pack('<H',255)
         +bytes([5])+struct.pack('<H',20))
    def on_to():
        if busy['v'] and busy['uid']==uid:
            busy['timer']=None; finish(uid)
        return False
    def ok(): busy['timer']=GLib.timeout_add(2000, on_to)
    def err(e): finish(uid)
    try:
        st['cp'].WriteValue(dbus.Array([dbus.Byte(c) for c in cmd], signature='y'), {},
                            reply_handler=ok, error_handler=err)
    except Exception:
        finish(uid)

# --------------------------------------------------------------------- BLE / ANCS
class Advertisement(dbus.service.Object):
    def __init__(self, bus, path):
        self.props={'Type':'peripheral','LocalName':dbus.String('MotiBeam Wall'),
                    'Discoverable':dbus.Boolean(True),'IncludeTxPower':dbus.Boolean(True),
                    'SolicitUUIDs':dbus.Array([ANCS], signature='s')}
        super().__init__(bus, path)
    @dbus.service.method(PROP_IFACE, in_signature='s', out_signature='a{sv}')
    def GetAll(self, iface): return self.props
    @dbus.service.method(PROP_IFACE, in_signature='ss', out_signature='v')
    def Get(self, iface, prop): return self.props[prop]
    @dbus.service.method(ADV_IFACE, in_signature='', out_signature='')
    def Release(self): pass

class Agent(dbus.service.Object):
    @dbus.service.method(AGT_IFACE, in_signature='', out_signature='')
    def Release(self): pass
    @dbus.service.method(AGT_IFACE, in_signature='os', out_signature='')
    def AuthorizeService(self, dev, uuid): pass
    @dbus.service.method(AGT_IFACE, in_signature='o', out_signature='u')
    def RequestPasskey(self, dev): return dbus.UInt32(0)
    @dbus.service.method(AGT_IFACE, in_signature='ouq', out_signature='')
    def DisplayPasskey(self, dev, passkey, entered): pass
    @dbus.service.method(AGT_IFACE, in_signature='os', out_signature='')
    def DisplayPinCode(self, dev, pin): pass
    @dbus.service.method(AGT_IFACE, in_signature='ou', out_signature='')
    def RequestConfirmation(self, dev, passkey): pass
    @dbus.service.method(AGT_IFACE, in_signature='o', out_signature='')
    def RequestAuthorization(self, dev): pass
    @dbus.service.method(AGT_IFACE, in_signature='', out_signature='')
    def Cancel(self): pass

def setup_ancs(bus, devpath):
    if st['ready']: return
    try: objs=dbus.Interface(bus.get_object(BUS,'/'), OM_IFACE).GetManagedObjects()
    except Exception as e: log('managed objects error:', e); return
    paths={}
    for p,ifs in objs.items():
        if p.startswith(devpath) and CHR_IFACE in ifs:
            u=str(ifs[CHR_IFACE]['UUID']).lower()
            if u in (NS,DS,CP): paths[u]=p
    if not all(k in paths for k in (NS,DS,CP)): return
    st['cp']=dbus.Interface(bus.get_object(BUS,paths[CP]), CHR_IFACE)
    st['ns_path']=paths[NS]; st['ds_path']=paths[DS]
    for u,lbl in ((DS,'DataSource'),(NS,'NotificationSource')):
        try: dbus.Interface(bus.get_object(BUS,paths[u]), CHR_IFACE).StartNotify()
        except Exception as e: log(lbl,'StartNotify error:', e)
    st['ready']=True
    log('>>> Subscribed to ANCS. New phone notifications now beam to the wall. <<<')

def do_pair(path):
    st['dev']=path
    dev=dbus.Interface(dbus.SystemBus().get_object(BUS,path), DEV_IFACE)
    def ok(): log('bonded with iPhone'); GLib.timeout_add(1500, lambda:(setup_ancs(dbus.SystemBus(),path),False)[1])
    def err(e):
        s=str(e)
        if 'Already' in s: log('already bonded'); setup_ancs(dbus.SystemBus(),path)
        else: log('pair note:', s)
    try: dev.Pair(reply_handler=ok, error_handler=err)
    except Exception as e: log('pair call error:', e)

def on_dev_props(iface, changed, inval, path=None):
    if iface!=DEV_IFACE: return
    if changed.get('Connected'):
        log('iPhone connected', path)
        try: dbus.Interface(dbus.SystemBus().get_object(BUS,path), PROP_IFACE).Set(DEV_IFACE,'Trusted',dbus.Boolean(True))
        except Exception: pass
        if not st['ready']: GLib.timeout_add(800, lambda:(do_pair(path),False)[1])
    if changed.get('ServicesResolved'):
        log('services resolved - wiring up ANCS'); setup_ancs(dbus.SystemBus(), path)

def on_char_props(iface, changed, inval, path=None):
    if iface!=CHR_IFACE or 'Value' not in changed: return
    val=bytes(changed['Value'])
    if path==st['ns_path']: handle_ns(val)
    elif path==st['ds_path']: handle_ds(val)

def handle_ns(b):
    if len(b)<8: return
    eid,flags,cat,cnt=b[0],b[1],b[2],b[3]; uid=struct.unpack('<I',b[4:8])[0]
    if eid==2: return                      # Removed
    pending[uid]=CATS.get(cat,str(cat))
    disarm_timer()
    req_q.append(uid)
    process_next()

def handle_ds(chunk):
    dsbuf.extend(chunk); b=bytes(dsbuf)
    if len(b)<5: return
    if b[0]!=0: dsbuf.clear(); return
    uid=struct.unpack('<I',b[1:5])[0]; i=5; attrs={}
    while i+3<=len(b):
        aid=b[i]; ln=struct.unpack('<H',b[i+1:i+3])[0]; i+=3
        if i+ln>len(b): return
        attrs[aid]=b[i:i+ln].decode('utf-8','replace'); i+=ln
    if 5 not in attrs and 3 not in attrs: return
    app=attrs.get(0,''); title=attrs.get(1,''); msg=attrs.get(3,''); date=attrs.get(5,'')
    cat=pending.get(uid)
    h=notif_key(app,title,msg,date)
    if h in seen:
        pass                               # already handled (dedupe across reconnects/restarts)
    elif not armed['v']:
        mark_seen(h)                       # seed the initial backlog silently
    else:
        log('NOTIF:', app, '|', title, '|', msg)
        to_wall(app, title, msg, cat)
        mark_seen(h)
    finish(uid)

def retry_resolve():
    if not st['ready'] and st['dev']: setup_ancs(dbus.SystemBus(), st['dev'])
    return True

def main():
    load_config(); load_seen()
    if seen: armed['v']=True              # we already have history -> show new ones immediately
    log('starting with', len(seen), 'known notifications;', 'armed' if armed['v'] else 'will seed backlog first')
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus=dbus.SystemBus()
    ap=dbus.Interface(bus.get_object(BUS,ADAPTER), PROP_IFACE)
    for k,v in [('Powered',dbus.Boolean(True)),('Pairable',dbus.Boolean(True)),('Discoverable',dbus.Boolean(True)),('Alias',dbus.String('MotiBeam Wall'))]:
        try: ap.Set(ADAPTER_IFACE,k,v)
        except Exception as e: log('adapter set',k,e)
    agent=Agent(bus, AGENT_PATH)
    am=dbus.Interface(bus.get_object(BUS,'/org/bluez'), AGT_MGR_IFACE)
    try: am.RegisterAgent(AGENT_PATH,'NoInputNoOutput'); am.RequestDefaultAgent(AGENT_PATH)
    except Exception as e: log('agent:', e)
    adv=Advertisement(bus, ADV_PATH)
    adm=dbus.Interface(bus.get_object(BUS,ADAPTER), ADV_MGR_IFACE)
    adm.RegisterAdvertisement(ADV_PATH, {}, reply_handler=lambda: log("advertising 'MotiBeam Wall'"), error_handler=lambda e: log('adv err', e))
    bus.add_signal_receiver(on_dev_props, dbus_interface=PROP_IFACE, signal_name='PropertiesChanged', arg0=DEV_IFACE, path_keyword='path')
    bus.add_signal_receiver(on_char_props, dbus_interface=PROP_IFACE, signal_name='PropertiesChanged', arg0=CHR_IFACE, path_keyword='path')
    try:
        objs=dbus.Interface(bus.get_object(BUS,'/'), OM_IFACE).GetManagedObjects()
        for p,ifs in objs.items():
            if DEV_IFACE in ifs and ifs[DEV_IFACE].get('Connected'):
                log('existing connection', p); st['dev']=p; GLib.timeout_add(800, lambda p=p:(do_pair(p),False)[1])
    except Exception as e: log('initial scan', e)
    GLib.timeout_add_seconds(3, retry_resolve)
    log('READY (v6, dedupe + persist). Spooling to', SPOOL_FILE)
    GLib.MainLoop().run()

try: main()
except KeyboardInterrupt: log('stopped')
