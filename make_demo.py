import json,tempfile
from pathlib import Path
import server
root=Path(__file__).parent
with tempfile.TemporaryDirectory() as t:
    server.DATABASE=Path(t)/'demo.sqlite3';server.init();server.seed()
    with server.db() as c:
        u=c.execute("SELECT * FROM users WHERE role='admin'").fetchone()
        data=server.context(c,u)
    data['demo']=True
    js='window.initialDemo='+json.dumps(data,ensure_ascii=False).replace('</','<\\/')+';\n'+(root/'demo_adapter.js').read_text()+'\n'+(root/'app.js').read_text()
    html=(root/'index.html').read_text().replace('<link rel="stylesheet" href="/style.css">','<style>'+(root/'style.css').read_text()+'</style>').replace('<script defer src="/app.js"></script>','').replace('</body>','<script>'+js+'</script></body>')
    (root/'demo.html').write_text(html)
