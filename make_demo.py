import json,tempfile
from pathlib import Path
import server
root=Path(__file__).parent
with tempfile.TemporaryDirectory() as t:
    server.DATABASE=Path(t)/'demo.sqlite3';server.init();server.seed()
    with server.db() as c:
        u=c.execute("SELECT * FROM users WHERE role='admin'").fetchone()
        data=server.context(c,u)
        # сырые ответы и голоса нужны демо, чтобы пересчитывать сводки в браузере; данные вымышленные
        data['answers']=[dict(r) for r in c.execute('SELECT * FROM answers')];data['votes_raw']=[dict(r) for r in c.execute('SELECT * FROM votes')];data['pulse_raw']=[dict(r) for r in c.execute('SELECT * FROM pulse')]
        for x in data['surveys']:x['token']='demo'
    data['demo']=True
    js='window.initialDemo='+json.dumps(data,ensure_ascii=False).replace('</','<\\/')+';\n'+(root/'demo_adapter.js').read_text()+'\n'+(root/'sections.js').read_text().replace("'use strict';",'',1)+'\n'+(root/'app.js').read_text()
    html=(root/'index.html').read_text().replace('<link rel="stylesheet" href="/style.css">','<style>'+(root/'style.css').read_text()+'</style>').replace('<script defer src="/sections.js"></script><script defer src="/app.js"></script>','').replace('</body>','<script>'+js+'</script></body>')
    (root/'demo.html').write_text(html)
