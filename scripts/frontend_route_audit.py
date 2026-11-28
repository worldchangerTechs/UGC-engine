"""Static frontend-to-FastAPI route and HTML-ID integrity audit."""
from __future__ import annotations
import re
from html.parser import HTMLParser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
js=(ROOT/'static/app.js').read_text(encoding='utf-8')
api=(ROOT/'ugc_engine/api.py').read_text(encoding='utf-8')
routes=re.findall(r"@app\.(?:get|post|put|delete|patch)\(['\"]([^'\"]+)",api)
known={re.sub(r'\{[^}]+\}','PARAM',r) for r in routes}
used=set()
for m in re.finditer(r"api\((['\"`])([^'\"`]+)\1",js):
    path=m.group(2)
    if path.startswith('/api/'):
        path=re.sub(r'\$\{[^}]+\}','PARAM',path).split('?',1)[0]
        used.add(path)
unmatched=[]
for path in sorted(used):
    shape=re.sub(r'\{[^}]+\}','PARAM',path)
    if shape not in known: unmatched.append(path)
if unmatched: raise SystemExit('Frontend routes without backend handlers: '+', '.join(unmatched))
class IDs(HTMLParser):
    def __init__(self): super().__init__(); self.ids=[]
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if d.get('id'): self.ids.append(d['id'])
for page in sorted((ROOT/'static').glob('*.html')):
    parser=IDs(); parser.feed(page.read_text(encoding='utf-8'))
    dup=sorted({x for x in parser.ids if parser.ids.count(x)>1})
    if dup: raise SystemExit(f'Duplicate HTML IDs in {page.name}: {dup}')
# Only /api/health is intentionally public.
if not re.search(r"@app\.get\([\"']/api/health[\"]?\)",api): raise SystemExit('Expected public health route is missing')
for path in routes:
    if path=='/api/health': continue
    pattern=r"@app\.[a-z]+\(['\"]"+re.escape(path)+r"['\"],\s*dependencies=\[Depends\(auth\)\]"
    if not re.search(pattern,api): raise SystemExit(f'API route is not protected by auth: {path}')
print(f'Frontend route audit: PASS ({len(used)} frontend route patterns matched {len(routes)} API handlers)')
print('HTML integrity: PASS (no duplicate IDs in active pages)')
print('API authentication audit: PASS (all routes except /api/health require X-Token)')
