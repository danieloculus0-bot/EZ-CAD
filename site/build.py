"""Stage the real desktop workspace with its static mesh adapter."""
from pathlib import Path
from shutil import copyfile
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'_site';OUT.mkdir(exist_ok=True)
html=(ROOT/'ezcad/index.html').read_text(encoding='utf-8')
assert '<script>' in html and '<script src="/workshop.js"></script>' in html
html=html.replace('<script>','<script src="demo-engine.js"></script><script>',1).replace('<script src="/workshop.js"></script>','<script src="workshop.js"></script><script src="workspace.js"></script>')
html=html.replace('<script src="/workbenches.js"></script>','<script src="workbenches.js"></script>')
copyfile(ROOT/'ezcad/workbenches.js',OUT/'workbenches.js')
(OUT/'workspace.html').write_text(html,encoding='utf-8')
for name in ('index.html','demo-engine.js','workspace.js'):copyfile(ROOT/'site'/name,OUT/name)
copyfile(ROOT/'ezcad/workshop.js',OUT/'workshop.js')
copyfile(ROOT/'assets/ezcad.svg',OUT/'ezcad.svg')
(OUT/'.nojekyll').touch()
print('Static EZ-CAD preview built at',OUT)
