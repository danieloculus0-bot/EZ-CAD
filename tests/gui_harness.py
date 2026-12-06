"""Shared harness: launch the real EZ-CAD server and a Chromium page."""
import subprocess, sys, time, urllib.request, contextlib
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
@contextlib.contextmanager
def app(port=18800, width=1440, height=900):
    server=subprocess.Popen([sys.executable,'-m','ezcad','--port',str(port),'--no-browser'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        url=f'http://127.0.0.1:{port}/'
        for _ in range(300):
            try: urllib.request.urlopen(url,timeout=.3).close();break
            except OSError: time.sleep(.1)
        with sync_playwright() as p:
            b=p.chromium.launch(args=['--no-sandbox'])
            page=b.new_page(viewport={'width':width,'height':height},accept_downloads=True)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url); page.wait_for_function("typeof model!=='undefined'")
            page.errors=errors
            yield page
            b.close()
    finally:
        server.terminate(); server.wait()
def ready(page):
    page.wait_for_function("!document.body.classList.contains('busy') && !window.__ezBusy",timeout=60000)
