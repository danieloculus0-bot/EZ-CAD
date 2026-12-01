from pathlib import Path
from PIL import Image, ImageDraw
root=Path(__file__).resolve().parent.parent
out=root/'build';out.mkdir(exist_ok=True)
scale=4
im=Image.new('RGBA',(256*scale,256*scale));d=ImageDraw.Draw(im)
def polygon(points,color,outline=None):
    d.polygon([(x*scale,y*scale) for x,y in points],fill=color,outline=outline)
d.rounded_rectangle((5*scale,5*scale,251*scale,251*scale),radius=47*scale,fill='#192329',outline='#52634f',width=3*scale)
polygon([(128,26),(220,79),(220,174),(128,228),(36,174),(36,79)],'#182229','#607986')
polygon([(128,26),(220,79),(128,132),(36,79)],'#425761')
polygon([(36,79),(128,132),(128,228),(36,174)],'#303f49')
polygon([(128,132),(220,79),(220,174),(128,228)],'#202d35')
polygon([(63,86),(128,48),(193,86),(169,100),(128,76),(91,98),(128,120),(169,96),(193,110),(128,148),(63,110)],'#bcf36b')
polygon([(63,127),(87,141),(87,169),(113,184),(113,212),(63,183)],'#bcf36b')
polygon([(145,150),(193,122),(193,151),(170,164),(170,181),(193,168),(193,194),(145,222)],'#8fc253')
im=im.resize((256,256),Image.Resampling.LANCZOS)
im.save(out/'ezcad.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
im.save(out/'ezcad.png')
