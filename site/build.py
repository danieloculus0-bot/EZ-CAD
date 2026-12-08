"""Stage the desktop UI and every local script with its static mesh adapter."""
import os
import re
from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '_site'
OUT.mkdir(exist_ok=True)
html = (ROOT / 'ezcad/index.html').read_text(encoding='utf-8')
assert '<script>' in html and '<script src="/workshop.js"></script>' in html

# Keep all first-party desktop script references in sync with the source page.
# Relative URLs are necessary under the /EZ-CAD/ Pages subpath.
def stage_script(match):
    name = match.group(1)
    source = ROOT / 'ezcad' / name
    if not source.is_file():
        raise FileNotFoundError(f'Desktop script missing: {source}')
    copyfile(source, OUT / name)
    return f'<script src="{name}">'

html = re.sub(r'<script src="/([\w.-]+\.js)">', stage_script, html)
html = html.replace('<script>', '<script src="demo-engine.js"></script><script>', 1)
assert '</body>' in html
html = html.replace('</body>', '<script src="workspace.js"></script></body>', 1)
for name in ('index.html', 'demo-engine.js', 'workspace.js'):
    copyfile(ROOT / 'site' / name, OUT / name)
copyfile(ROOT / 'assets/ezcad.svg', OUT / 'ezcad.svg')
# Fail the deployment instead of silently publishing broken script references.
for name in re.findall(r'<script src="([^"]+)"', html):
    if name.startswith('/') or not (OUT / name).is_file():
        raise RuntimeError(f'Unstaged preview script: {name}')
# Browser-only navigation; leave the installed desktop UI unchanged.
portfolio = 'https://danieloculus0-bot.github.io/BEAN/portfolio/#demos'
assert '</header>' in html
html = html.replace('</header>', f'<a href="{portfolio}" target="_top" style="color:var(--accent);white-space:nowrap;margin-left:8px">All demos</a></header>', 1)

# Publish the exact source revision and invalidate cached workspace/script URLs.
revision = os.environ.get('GITHUB_SHA', '')
if re.fullmatch(r'[0-9a-f]{40}', revision):
    html = re.sub(r'(<script src=")([^"]+\.js)(")', lambda m: m[1] + m[2] + '?v=' + revision + m[3], html)
    landing = (OUT / 'index.html').read_text(encoding='utf-8')
    landing = landing.replace('workspace.html"', f'workspace.html?v={revision}"')
    landing = landing.replace('<span data-preview-revision></span>', f'<span data-preview-revision> · Preview source <a href="https://github.com/danieloculus0-bot/EZ-CAD/commit/{revision}">{revision[:12]}</a></span>')
    (OUT / 'index.html').write_text(landing, encoding='utf-8')
(OUT / 'workspace.html').write_text(html, encoding='utf-8')
(OUT / '.nojekyll').touch()
print('Static EZ-CAD preview built at', OUT)
