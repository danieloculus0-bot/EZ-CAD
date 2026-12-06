"""Read local 3Dconnexion HID motion without a browser extension.
The wheel provides HIDAPI itself. No shell, network or device output reports.
"""
import struct
import threading
import time

VENDORS=(0x256f,0x046d)
LEGACY_PRODUCTS={0xc603,0xc605,0xc606,0xc621,0xc623,0xc625,0xc626,0xc627,0xc628,0xc629,0xc62b}
def decode_report(report, split_only=False):
    data=bytes(report)
    if not data: return None
    if not split_only and data[0]==1 and len(data)>=13:
        return 0,struct.unpack_from("<6h",data,1)
    if data[0] in (1,2) and len(data)>=7:
        return (0 if data[0]==1 else 3),struct.unpack_from("<3h",data,1)
    return None

def candidates(hid):
    matches=[]
    for vendor in VENDORS:
        for item in hid.enumerate(vendor,0):
            if vendor==0x046d and item.get("product_id") not in LEGACY_PRODUCTS: continue
            if item.get("usage_page")==1 and item.get("usage")==8: matches.append(item)
    return matches

class Reader:
    def __init__(self):
        self.lock=threading.Lock()
        self.axes=[0]*6
        self.stamps=[0.,0.]
        self.state="disconnected"
        self.message=""
        self.name=""
        self.thread=None
        self.stop_event=threading.Event()
        self.last_client=0.
    def start(self):
        with self.lock:
            self.last_client=time.monotonic()
            if self.thread is None or not self.thread.is_alive():
                self.stop_event=threading.Event()
                self.state="connecting"
                self.axes=[0]*6
                self.thread=threading.Thread(target=self.run,daemon=True)
                self.thread.start()
        return self.snapshot()
    def stop(self):
        with self.lock:
            self.stop_event.set()
            self.axes=[0]*6
            self.state="disconnected"
        return self.snapshot(touch=False)
    def snapshot(self,touch=True):
        with self.lock:
            now=time.monotonic()
            if touch: self.last_client=now
            values=[a if now-self.stamps[i//3]<.25 and self.state=="connected" else 0
                    for i,a in enumerate(self.axes)]
            return {"state":self.state,"name":self.name,"message":self.message,"axes":values}
    def run(self):
        dev=None
        try:
            import hid
            devices=candidates(hid)
            if not devices: raise RuntimeError("No supported 3Dconnexion motion interface found")
            last=None
            split_only=False
            for item in devices:
                try:
                    dev=hid.device()
                    dev.open_path(item["path"])
                    # SpacePilot Pro sends separate reports 1 and 2. Windows
                    # can pad shorter reports to the maximum report length.
                    split_only=item.get("vendor_id")==0x046d and item.get("product_id")==0xc629
                    with self.lock:
                        self.name=item.get("product_string") or "3Dconnexion"
                        self.state="connected";self.message=""
                    break
                except OSError as exc:
                    last=exc
                    if dev is not None:
                        try: dev.close()
                        except Exception: pass
                    dev=None
            if dev is None: raise RuntimeError("Cannot open SpaceMouse; close other HID readers or 3DxWare") from last
            while not self.stop_event.is_set():
                with self.lock:
                    if time.monotonic()-self.last_client>5: break
                report=decode_report(dev.read(64,100),split_only=split_only)
                if report:
                    offset,values=report
                    with self.lock:
                        if self.stop_event.is_set(): break
                        self.axes[offset:offset+len(values)]=values
                        self.stamps[offset//3]=time.monotonic()
                        if len(values)==6:self.stamps[1]=self.stamps[0]
        except Exception as exc:
            with self.lock:
                self.state="error";self.message=str(exc)[:300]
        finally:
            if dev is not None:
                try:dev.close()
                except Exception:pass
            with self.lock:
                self.axes=[0]*6
                if self.state!="error":self.state="disconnected"
reader=Reader()
