from PIL import Image, ImageDraw
from math import cos,sin,pi
from pathlib import Path
S=4
im=Image.new('RGBA',(256*S,256*S));d=ImageDraw.Draw(im)
def xy(p):return tuple(round(v*S) for v in p)
def poly(p,c):d.polygon([xy(v) for v in p],fill=c)
def ellipse(b,c):d.ellipse(xy(b),fill=c)
def line(p,c,w):d.line([xy(v) for v in p],fill=c,width=round(w*S),joint='curve')
d.rounded_rectangle(xy((5,5,251,251)),radius=47*S,fill='#182126',outline='#43545b',width=3*S)
gear=[]
for i in range(12):
    for off,r in [(-.5,55),(-.33,55),(-.27,68),(.27,68),(.33,55),(.5,55)]:
        t=(i+off)*2*pi/12-pi/2;gear.append((128+r*cos(t),92+r*sin(t)))
poly(gear,'#617986');ellipse((79,43,177,141),'#182126')
line([(128,26),(128,46)],'#bcf36b',9)
poly([(121,55),(133,60),(102,128),(91,130),(88,125)],'#bcf36b')
poly([(123,60),(135,55),(168,125),(165,130),(154,128)],'#bcf36b')
poly([(91,126),(102,128),(87,152),(86,139)],'#e2f2e6')
poly([(154,128),(165,126),(170,152),(158,139)],'#e2f2e6')
line([(111,98),(145,98)],'#e1eddf',5)
ellipse((112,36,144,68),'#bcf36b');ellipse((120,44,136,60),'#273a2d');ellipse((124,48,132,56),'#e1eddf')
poly([(48,166),(122,166),(122,179),(64,179),(64,190),(113,190),(113,203),(64,203),(64,215),(122,215),(122,229),(48,229)],'#e9f2ed')
poly([(134,166),(208,166),(208,180),(154,215),(208,215),(208,229),(134,229),(134,215),(188,180),(134,180)],'#bcf36b')
im=im.resize((256,256),Image.Resampling.LANCZOS)
out=Path(__file__).resolve().parent.parent/'build';out.mkdir(exist_ok=True)
im.save(out/'ezcad.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
im.save(out/'ezcad.png')
