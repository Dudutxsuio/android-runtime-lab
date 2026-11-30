#!/usr/bin/env python3
"""Extend only the disposable build checkout; leave the original fixture in Git unchanged."""
from pathlib import Path
p=Path('webview-fixture/src/lab/synthetic/webview/MainActivity.java')
s=p.read_text()
old='        setContentView(view);'
new='        getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);\n'+old
html_old=r'''<button onclick=\"this.textContent='TAPPED'\">TAP</button>'''
html_new=r'''<p id='heartbeat'>HEARTBEAT 0</p><button onclick=\"window.clicks++;this.textContent=window.clicks===1?'TAPPED':'TAPPED '+window.clicks\">TAP</button><script>window.clicks=0;window.beats=0;setInterval(function(){document.getElementById('heartbeat').textContent='HEARTBEAT '+(++window.beats);},5000);</script>'''
assert s.count(old)==1 and s.count(html_old)==1
p.write_text(s.replace(old,new).replace(html_old,html_new))
