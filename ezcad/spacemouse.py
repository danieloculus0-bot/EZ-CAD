"""Read-only SpaceMouse HID input. Device layout is keyed by VID/PID, not padded report size."""
import struct
import threading
import time

# (combined motion report, number of valid button bytes)
DEVICES={
    (0x046d,0xc625):(False,3), (0x046d,0xc626):(False,2),
    (0x046d,0xc627):(False,2), (0x046d,0xc628):(False,2),
    (0x046d,0xc629):(False,4), (0x046d,0xc62b):(False,4),
    (0x256f,0xc62e):(True,2), (0x256f,0xc62f):(True,2),
    (0x256f,0xc631):(True,4), (0x256f,0xc632):(True,4),
    (0x256f,0xc633):(True,4), (0x256f,0xc635):(True,2),
}
STALE=.25
LEASE=1.5

def select_devices(rows):
    return [r for r in rows if (r.get('vendor_id'),r.get('product_id')) in DEVICES
            and r.get('usage_page')==1 and r.get('usage')==8 and r.get('path')]

class Reports:
    def __init__(self,combined,button_bytes):
        self.combined=combined;self.button_bytes=button_bytes
        self.t=[0]*3;self.r=[0]*3;self.tt=self.rt=-1e9
        self.buttons=0;self.presses=[0]*2

    def feed(self,data,now):
        data=bytes(data)
        if not data:return
        tag=data[0]
        if tag==1:
            if self.combined:
                if len(data)<13:return
                axes=struct.unpack_from('<6h',data,1)
                self.t=list(axes[:3]);self.r=list(axes[3:]);self.tt=self.rt=now
            elif len(data)>=7:
                self.t=list(struct.unpack_from('<3h',data,1));self.tt=now
        elif tag==2 and not self.combined and len(data)>=7:
            self.r=list(struct.unpack_from('<3h',data,1));self.rt=now
        elif tag==3 and len(data)>=1+self.button_bytes:
            buttons=int.from_bytes(data[1:1+self.button_bytes],'little')
            rising=buttons & ~self.buttons
            for i in range(2):
                if rising & (1<<i):self.presses[i]+=1
            self.buttons=buttons

    def snapshot(self,now):
        return {'axes':(self.t if now-self.tt<=STALE else [0]*3)+(self.r if now-self.rt<=STALE else [0]*3),
                'fresh':[now-self.tt<=STALE]*3+[now-self.rt<=STALE]*3,
                'buttons':self.buttons,'presses':self.presses.copy()}

class SpaceMouse:
    """One demand-driven reader; no hardware writes, stale motion or permanent polling."""
    def __init__(self):
        self.lock=threading.Lock();self.thread=None;self.deadline=0.
        self.generation=0;self.report=None;self.name=None;self.status='idle'
        self.closed=False

    def sample(self):
        with self.lock:
            if self.closed:return {'status':'idle','axes':[0]*6}
            now=time.monotonic();self.deadline=now+LEASE
            if not self.thread or not self.thread.is_alive():
                self.thread=threading.Thread(target=self._run,daemon=True,name='ezcad-spacemouse')
                self.thread.start()
            data=self.report.snapshot(now) if self.report else {'axes':[0]*6,'fresh':[False]*6,'buttons':0,'presses':[0,0]}
            return {**data,'status':self.status,'device':self.name,'generation':self.generation}

    def _active(self):
        with self.lock:return not self.closed and time.monotonic()<self.deadline

    def _state(self,status,name=None,report=None):
        with self.lock:
            self.status=status;self.name=name;self.report=report
            if report is not None:self.generation+=1

    def _run(self):
        try:
            try:import hid
            except ImportError:
                self._state('hidapi_unavailable')
                while self._active():time.sleep(.1)
                return
            while self._active():
                device=None
                try:
                    rows=select_devices(hid.enumerate())
                    if not rows:
                        self._state('not_found');time.sleep(.35);continue
                    row=rows[0];layout=DEVICES[(row['vendor_id'],row['product_id'])]
                    device=hid.device();device.open_path(row['path'])
                    report=Reports(*layout)
                    self._state('connected',row.get('product_string') or 'SpaceMouse',report)
                    check=time.monotonic()+1
                    while self._active():
                        packet=device.read(64,50)
                        now=time.monotonic()
                        if packet:
                            with self.lock:report.feed(packet,now)
                        if now>=check:
                            if not any(r['path']==row['path'] for r in select_devices(hid.enumerate())):
                                raise OSError('Device disconnected')
                            check=now+1
                except Exception:
                    self._state('unavailable');time.sleep(.35)
                finally:
                    if device is not None:
                        try:device.close()
                        except Exception:pass
                    with self.lock:self.report=None;self.name=None
        finally:
            with self.lock:
                self.status='idle';self.report=None;self.name=None;self.thread=None

    def close(self):
        with self.lock:self.closed=True;thread=self.thread
        if thread:thread.join(timeout=2)

reader=SpaceMouse()
