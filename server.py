#!/usr/bin/env python3
"""Single-tenant Quick Wins MVP. Standard library only, no outbound calls."""
import argparse, contextlib, csv, datetime as dt, getpass, hashlib, hmac, http.cookies, io, json, os, re, secrets, sqlite3, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
ROOT=Path(__file__).parent.resolve()
ROLES=['employee','owner','consultant','sponsor','admin']
MANAGE={'consultant','admin'}
STATUSES=['Идея','Диагностика','Готово к пилоту','Пилот','В работе','Заблокировано','Завершено']
FUNCTIONS=['Финансы','Закупки','Юридическая функция','HR','ИТ и внутренний сервис','Другое']
SCENARIOS=[
 {"id":"procure","function":"Закупки","name":"Сравнение коммерческих предложений","input":"3–10 предложений (PDF/XLSX), критерии отбора.","output":"Таблица цен, сроков, условий и отклонений с источниками.","test":"10 тестовых подборок; все ключевые условия подтверждены источником; решение о выборе принимает специалист.","fit":"Без записи в ERP; ручная загрузка обезличенных файлов.","weeks":2,"exercise":"Сравните поставщиков А: 120 тыс., 14 дн., аванс 30%; Б: 115 тыс., 21 дн., аванс 50%; В: 125 тыс., 10 дн., оплата по факту. Критерии: срок ≤14 дн., лимит 130 тыс.","answer":"А и В проходят срок и бюджет. Б дешевле, но не проходит срок. Сверьте НДС, цену доставки, полноту данных и не принимайте закупочное решение автоматически."},
 {"id":"legal","function":"Юридическая функция","name":"Извлечение обязательств из договора","input":"Обезличенные договоры и чек-лист.","output":"Обязательства, сроки, риски, цитаты с номерами пунктов.","test":"20 документов; не менее 95% обязательных полей; эксперт подтверждает риски.","fit":"Поиск по тексту; окончательное решение юриста.","weeks":3,"exercise":"Договор: поставка до 20-го, оплата в течение 10 рабочих дней после акта. За просрочку поставки штраф 0,1%/день.","answer":"Выделите три обязательства: поставка к 20-му, оплата от акта (10 рабочих дней), штраф за просрочку. Не придумывайте дату акта или договорную сумму."},
 {"id":"invoice","function":"Финансы","name":"Предварительная проверка счета","input":"Обезличенные счета, реквизиты заказа и чек-лист.","output":"Отмеченные расхождения и пакет на проверку бухгалтеру.","test":"30 счетов; все критические расхождения обнаружены; никаких автоплатежей.","fit":"Без интеграции с банк-клиентом и без записи в учет.","weeks":3,"exercise":"Счет: количество 12, цена 1 000, итог 13 000. Заказ: 12 шт. по 1 000.","answer":"Расчет 12 000. Итог счета выше на 1 000; проверьте НДС/сборы, не утверждайте платеж."},
 {"id":"hr","function":"HR","name":"Подготовка ответа по внутренним политикам","input":"Утвержденные FAQ и регламенты без персональных данных.","output":"Ответ с ссылкой на документ и передачей сложного случая HR.","test":"20 вопросов; 95% корректных ссылок; неизвестное направляется HR.","fit":"Только утвержденные документы; не принимать кадровых решений.","weeks":2,"exercise":"Регламент: командировка согласуется руководителем за 5 рабочих дней. Сотрудник спрашивает, можно ли купить билет завтра.","answer":"Уточните дату поездки и наличие согласования. Сошлитесь на правило пяти рабочих дней, при исключении направьте к руководителю."},
 {"id":"it","function":"ИТ и внутренний сервис","name":"Классификация обращений в службу поддержки","input":"Синтетические заявки, категории и матрица маршрутизации.","output":"Категория, приоритет, рекомендуемое действие и эскалация.","test":"25 заявок; 90% корректной классификации; критические исключения передаются человеку.","fit":"Рекомендации без изменения настроек и учетных записей.","weeks":2,"exercise":"Заявка: «После обновления не открывается CRM, проблема только у одного сотрудника».","answer":"Категория: доступность приложения; уточнить ошибку, устройство, статус остальных пользователей. Не менять права без согласования."}
]
SCHEMA='''
CREATE TABLE IF NOT EXISTS workspace_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, login TEXT UNIQUE NOT NULL, display TEXT NOT NULL, role TEXT NOT NULL, pw TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid INTEGER NOT NULL REFERENCES users(id), csrf TEXT NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS cards(id INTEGER PRIMARY KEY, title TEXT NOT NULL, function TEXT NOT NULL, owner INTEGER NOT NULL REFERENCES users(id), task TEXT NOT NULL, tool TEXT NOT NULL, data TEXT NOT NULL, criteria TEXT NOT NULL, status TEXT NOT NULL, due TEXT NOT NULL, baseline_minutes REAL NOT NULL, baseline_quality REAL NOT NULL, volume REAL NOT NULL, blocker TEXT NOT NULL, next TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL, hourly_cost REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS measurements(id INTEGER PRIMARY KEY, card INTEGER NOT NULL REFERENCES cards(id), day TEXT NOT NULL, work REAL NOT NULL, review REAL NOT NULL, volume REAL NOT NULL, quality REAL NOT NULL, adoption REAL NOT NULL, note TEXT NOT NULL, uid INTEGER NOT NULL REFERENCES users(id), UNIQUE(card,day));
CREATE TABLE IF NOT EXISTS diagnostics(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, question TEXT NOT NULL, result TEXT NOT NULL, uid INTEGER NOT NULL REFERENCES users(id), day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, card INTEGER REFERENCES cards(id), uid INTEGER NOT NULL REFERENCES users(id), day TEXT NOT NULL, action TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS labs(id INTEGER PRIMARY KEY, scenario TEXT NOT NULL, uid INTEGER NOT NULL REFERENCES users(id), response TEXT NOT NULL, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS program_log(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, group_name TEXT NOT NULL, month INTEGER NOT NULL, date TEXT NOT NULL, minutes INTEGER NOT NULL, note TEXT NOT NULL, uid INTEGER NOT NULL REFERENCES users(id));
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY, card INTEGER REFERENCES cards(id), title TEXT NOT NULL, detail TEXT NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Ждёт решения', comment TEXT NOT NULL DEFAULT '', uid INTEGER NOT NULL REFERENCES users(id), created TEXT NOT NULL, answered_by INTEGER REFERENCES users(id), answered TEXT NOT NULL DEFAULT '');
'''
VERDICTS=['Согласовано','Отклонено','Нужно уточнить']
DATABASE=ROOT/'data'/'workspace.sqlite3'
DEMO=False
SECURE=False
LOCK=threading.Lock(); ATTEMPTS={}
def now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
def today(): return dt.date.today().isoformat()
@contextlib.contextmanager
def db():
    # sqlite3 сам не закрывает соединение при выходе из with
    conn=sqlite3.connect(DATABASE,timeout=10)
    try:
        conn.row_factory=sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        with conn:yield conn
    finally:conn.close()
def init():
    DATABASE.parent.mkdir(parents=True,exist_ok=True)
    with db() as c:
        c.executescript(SCHEMA)
        if 'hourly_cost' not in [row['name'] for row in c.execute('PRAGMA table_info(cards)')]:c.execute('ALTER TABLE cards ADD COLUMN hourly_cost REAL NOT NULL DEFAULT 0')
        have=[row['name'] for row in c.execute('PRAGMA table_info(cards)')]
        for col,kind in (('confirmed_month','REAL NOT NULL DEFAULT 0'),('confirmed_note',"TEXT NOT NULL DEFAULT ''"),('confirmed_day',"TEXT NOT NULL DEFAULT ''")):
            if col not in have:c.execute(f'ALTER TABLE cards ADD COLUMN {col} {kind}')
        c.execute('PRAGMA journal_mode=WAL')
    os.chmod(DATABASE,0o600)
def pw_hash(password):
    salt=secrets.token_hex(16)
    return salt+':'+hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),310000).hex()
def verify(password,hashed):
    salt,digest=hashed.split(':')
    return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),310000).hex(),digest)
def add_user(login,display,role,password):
    if not re.fullmatch(r'[a-zA-Z0-9._-]{3,48}',login) or role not in ROLES or not 1<=len(display)<=100 or not 12<=len(password)<=256: raise ValueError('Некорректные данные. Пароль от 12 символов.')
    with db() as c: c.execute('INSERT INTO users(login,display,role,pw) VALUES(?,?,?,?)',(login,display,role,pw_hash(password)))
def seed():
    with db() as c:
        if c.execute('SELECT 1 FROM users LIMIT 1').fetchone(): raise ValueError('Демонстрационный режим требует пустой базы. Укажите отдельный --db.')
    for login,display,role in [('employee','Сотрудник (демо)','employee'),('owner','Владелец (демо)','owner'),('consultant','Консультант (демо)','consultant'),('sponsor','Руководитель (демо)','sponsor'),('admin','Администратор (демо)','admin')]:
        add_user(login,display,role,'DemoQuickWins!26')
    with db() as c:
        c.execute("INSERT INTO workspace_meta(key,value) VALUES('demo','1')")
        cards=[
          ('Сравнение предложений поставщиков','Закупки',2,'Сопоставить предложения с критериями и выделить отклонения','Корпоративный ИИ-ассистент','Обезличенные PDF/XLSX; согласование ИТ','10 тестов; все ключевые условия подтверждены','В работе',90,96,60,'','Сверить выборку и правила оценки'),
          ('Контроль обязательств по договорам','Юридическая функция',2,'Выделить дату, обязательство, штраф','Корпоративный чат','Синтетические договоры, чек-лист','20 документов; 95% полноты','Пилот',60,97,30,'Ожидается согласование данных','Назначить встречу с ИБ'),
          ('Проверка входящего счета','Финансы',1,'Сверить реквизиты и суммы по чек-листу','Разрешенный ассистент','Тестовые счета/заказы','30 счетов; все критичные ошибки','Готово к пилоту',45,99,120,'','Подготовить контрольную выборку'),
          ('Ответы на вопросы сотрудников','HR',1,'Подготовить ответы со ссылками на регламент','Корпоративный поиск','Утвержденный FAQ','20 вопросов; 95% верных ссылок','Диагностика',30,95,80,'Неполная база FAQ','Уточнить владельца документов')
        ]
        for title,fn,owner,task,tool,data,criteria,status,baseline,q,v,block,next_ in cards:
            c.execute('INSERT INTO cards(title,function,owner,task,tool,data,criteria,status,due,baseline_minutes,baseline_quality,volume,blocker,next,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(title,fn,owner,task,tool,data,criteria,status,(dt.date.today()+dt.timedelta(days=45)).isoformat(),baseline,q,v,block,next_,now(),now()))
        c.execute('UPDATE cards SET hourly_cost=4000 WHERE id IN (1,2)');c.execute('UPDATE cards SET hourly_cost=2500 WHERE id IN (3,4)')
        for card,work,review,volume,q,adopt,note,uid in [(1,32,12,60,97,68,'Проверка на 10 обезличенных операциях',2),(2,35,20,30,96,35,'Пилот, требуется сверка юристом',2)]:
            c.execute('INSERT INTO measurements(card,day,work,review,volume,quality,adoption,note,uid) VALUES(?,?,?,?,?,?,?,?,?)',(card,(dt.date.today()-dt.timedelta(days=7)).isoformat(),work,review,volume,q,adopt,note,uid))
        for kind,q,r in [('Стейкхолдеры','Какой эффект важен?','Сокращение трудоемкости с сохранением качества'),('ИТ/ИБ','Разрешенный стек?','Корпоративный ассистент; без записи в ERP'),('Опрос сотрудников','Какие операции повторяются?','Сравнение предложений, проверка договоров и счетов')]:
            c.execute('INSERT INTO diagnostics(kind,question,result,uid,day) VALUES(?,?,?,?,?)',(kind,q,r,3,now()))
        c.execute('UPDATE cards SET confirmed_month=90000,confirmed_note=?,confirmed_day=? WHERE id=1',('Сокращён объём работ внешнего подрядчика, акт за прошлый месяц',today()))
        soon=lambda n:(dt.date.today()+dt.timedelta(days=n)).isoformat()
        for card,title,detail,due,status,comment,by,when in [(2,'Разрешить пилот на обезличенных договорах','Нужно 20 договоров без персональных данных. Без решения пилот стоит. Рекомендуем согласовать: данные не выходят из контура компании.',soon(3),'Ждёт решения','',None,''),(None,'Начать третью рабочую группу с проверки счетов','Второй вариант: ответы на вопросы сотрудников. Рекомендуем счета: объём больше, контрольная выборка уже готовится.',soon(6),'Ждёт решения','',None,''),(1,'Перевести сравнение предложений в постоянную работу','Качество 97% при базе 96%, время на операцию снизилось с 90 до 44 минут.',soon(-7),'Согласовано','Согласовано. Через месяц показать повторный замер.',4,now())]:
            c.execute('INSERT INTO decisions(card,title,detail,due,status,comment,uid,created,answered_by,answered) VALUES(?,?,?,?,?,?,3,?,?,?)',(card,title,detail,due,status,comment,now(),by,when))
        c.execute('INSERT INTO events(card,uid,day,action) VALUES(1,3,?,?)',(now(),'Карточка создана в демонстрационном проекте'))
def rowdict(r): return dict(r) if r else None
def public_user(r): return {k:r[k] for k in ('id','login','display','role')}
def textval(d,k,maxlen=2000,required=False):
    v=d.get(k,'')
    if not isinstance(v,str) or len(v)>maxlen or (required and not v.strip()): raise ValueError('Проверьте поле: '+k)
    return v.strip()
def number(d,k,maxv=1e7,minv=0):
    v=d.get(k)
    if type(v) not in (int,float) or not minv<=v<=maxv: raise ValueError('Проверьте число: '+k)
    return float(v)
def dayval(d,k):
    v=textval(d,k,10,True)
    try: return dt.date.fromisoformat(v).isoformat()
    except Exception: raise ValueError('Укажите дату в формате ГГГГ-ММ-ДД.')
def enumval(d,k,enum):
    v=textval(d,k,100,True)
    if v not in enum: raise ValueError('Недопустимое значение: '+k)
    return v
def scope(user):
    return ('',[]) if user['role'] in {'admin','consultant','sponsor'} else (' WHERE cards.owner=?',[user['id']])
def can_card(c,user,id,write=False):
    card=c.execute('SELECT * FROM cards WHERE id=?',(id,)).fetchone()
    if not card: return None
    if user['role'] in MANAGE or (not write and user['role']=='sponsor') or (user['role'] in {'owner','employee'} and card['owner']==user['id']):return card
    return None
def audit(c,card,user,action): c.execute('INSERT INTO events(card,uid,day,action) VALUES(?,?,?,?)',(card,user['id'],now(),action))
def calc(card,m):
    if not m:return None
    saved=card['baseline_minutes']-m['work']-m['review']
    valid=m['quality']>=card['baseline_quality']
    return {'net_minutes':saved,'hours':round(saved*m['volume']*m['adoption']/100/60,1),'quality_ok':valid,'capacity_week':round(saved*m['volume']*m['adoption']/100/60*card['hourly_cost'],2) if card['hourly_cost']>0 else None}
def context(c,user):
    where,args=scope(user)
    cards=[dict(r) for r in c.execute('SELECT cards.*,users.display AS owner_name FROM cards JOIN users ON cards.owner=users.id'+where+' ORDER BY cards.id',args)]
    for card in cards:
        card['measurements']=[dict(r) for r in c.execute('SELECT * FROM measurements WHERE card=? ORDER BY day DESC',(card['id'],))]
        card['effect']=calc(card,card['measurements'][0] if card['measurements'] else None)
        card['events']=[dict(r) for r in c.execute('SELECT events.day,events.action,users.display FROM events JOIN users ON events.uid=users.id WHERE card=? ORDER BY events.id DESC LIMIT 50',(card['id'],))]
    diag_where=' WHERE diagnostics.uid=?' if user['role'] in ('owner','employee') else ''; diag_args=[user['id']] if diag_where else []; diagnostics=[dict(r) for r in c.execute('SELECT diagnostics.*,users.display FROM diagnostics JOIN users ON diagnostics.uid=users.id'+diag_where+' ORDER BY diagnostics.id DESC',diag_args)]
    program_log=[dict(r) for r in c.execute('SELECT program_log.*,users.display FROM program_log JOIN users ON program_log.uid=users.id ORDER BY program_log.date DESC, program_log.id DESC')] if user['role'] in ('sponsor','admin','consultant') else []
    mine={x['id'] for x in cards};broad=user['role'] in ('sponsor','admin','consultant')
    decisions=[dict(r) for r in c.execute("SELECT decisions.*,a.display AS author,b.display AS answered_name FROM decisions JOIN users a ON a.id=decisions.uid LEFT JOIN users b ON b.id=decisions.answered_by ORDER BY decisions.id DESC") if broad or r['card'] in mine]
    return {'decisions':decisions,'program_log':program_log,'user':public_user(user),'cards':cards,'users':[public_user(r) for r in c.execute('SELECT * FROM users ORDER BY display')] if user['role'] in MANAGE else [],'diagnostics':diagnostics,'labs':[dict(r) for r in c.execute('SELECT * FROM labs WHERE uid=? ORDER BY id DESC',(user['id'],))],'scenarios':SCENARIOS,'functions':FUNCTIONS,'statuses':STATUSES,'demo':DEMO,'server_day':today()}
def csvsafe(v):
    if not isinstance(v,str):return v
    return "'"+v if v.lstrip().startswith(('=','+','-','@')) or v.startswith(('\t','\r','\n')) else v
class Handler(BaseHTTPRequestHandler):
    server_version='QuickWins/0.5'; sys_version=''; timeout=15
    def log_message(self,fmt,*args): print(self.command,urlparse(self.path).path,file=sys.stderr)
    def respond(self,status,payload,typ='application/json; charset=utf-8',cookie=None,extra=None):
        data=json.dumps(payload,ensure_ascii=False).encode() if typ.startswith('application/json') else (payload if isinstance(payload,bytes) else payload.encode())
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        if cookie:self.send_header('Set-Cookie',cookie)
        if extra:
            for k,v in extra.items():self.send_header(k,v)
        self.end_headers();self.wfile.write(data)
    def error(self,status,message): self.respond(status,{'error':message})
    def cookie(self,value,age):return f'qw_session={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict'+('; Secure' if SECURE else '')
    def session(self,c):
        try:
            cv=http.cookies.SimpleCookie(self.headers.get('Cookie',''))
            token=cv['qw_session'].value
            if len(token)!=64:return None
            return c.execute('SELECT users.*,sessions.csrf,sessions.token FROM sessions JOIN users ON sessions.uid=users.id WHERE sessions.token=? AND expires>?',(hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
        except (KeyError,http.cookies.CookieError):return None
    def body_json(self):
        if self.headers.get_content_type()!='application/json':raise ValueError('Ожидается JSON.')
        l=int(self.headers.get('Content-Length','0'))
        if not 0<l<=32768:raise ValueError('Размер запроса вне допустимого диапазона.')
        d=json.loads(self.rfile.read(l))
        if not isinstance(d,dict):raise ValueError('Ожидается объект JSON.')
        return d
    def do_GET(self):
        p=urlparse(self.path).path
        files={'/':('index.html','text/html; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/app.js':('app.js','application/javascript; charset=utf-8')}
        if p in files:
            name,typ=files[p];return self.respond(200,(ROOT/name).read_bytes(),typ)
        if p=='/api/config':return self.respond(200,{'demo':DEMO})
        with db() as c:
            user=self.session(c)
            if not user:return self.error(401,'Войдите в систему.')
            if p=='/api/context':
                ctx=context(c,user);ctx['csrf']=user['csrf'];return self.respond(200,ctx)
            if p=='/api/report.csv':
                buf=io.StringIO();w=csv.writer(buf,delimiter=';');w.writerow(['Инициатива','Функция','Ответственный','Статус','Срок','Дата замера','Базовые мин.','Работа мин.','Проверка мин.','Объем/нед.','Использование %','Качество %','Часы/нед. (модель)','Стоимость часа сотрудника, ₽','Стоимость высвобожденного времени, ₽/нед.','Подтверждено финансами, ₽/мес.','Основание','Оговорка','Блокер'])
                for card in context(c,user)['cards']:
                    m=card['measurements'][0] if card['measurements'] else {};e=card['effect'];w.writerow([csvsafe(v) for v in [card['title'],card['function'],card['owner_name'],card['status'],card['due'],m.get('day',''),card['baseline_minutes'],m.get('work',''),m.get('review',''),m.get('volume',''),m.get('adoption',''),m.get('quality',''),e['hours'] if e and e['quality_ok'] else '',card['hourly_cost'] or '',e['capacity_week'] if e and e['quality_ok'] and e['capacity_week'] is not None else '',card['confirmed_month'] or '',card['confirmed_note'],'Сценарная оценка, не денежная экономия' if e and e['quality_ok'] else 'Качество ниже baseline или нет замера',card['blocker']]])
                return self.respond(200,'\ufeff'+buf.getvalue(),'text/csv; charset=utf-8',extra={'Content-Disposition':'attachment; filename="quick-wins-report.csv"'})
        self.error(404,'Не найдено.')
    def do_POST(self):
        p=urlparse(self.path).path
        origin=self.headers.get('Origin')
        if origin and urlparse(origin).netloc!=self.headers.get('Host'):return self.error(403,'Недопустимый источник запроса.')
        try:d=self.body_json()
        except (ValueError,TypeError,UnicodeDecodeError) as e:return self.error(400,str(e))
        try:
            with db() as c:
                if p=='/api/login':
                    login=textval(d,'login',48,True);password=d.get('password','');
                    if not isinstance(password,str) or not 1<=len(password)<=256:raise ValueError('Некорректный пароль.')
                    ip=self.client_address[0];t=time.time()
                    with LOCK:
                        if len(ATTEMPTS)>10000:ATTEMPTS.clear()
                        prev=[x for x in ATTEMPTS.get(ip,[]) if t-x<300]
                        if len(prev)>=10:return self.error(429,'Слишком много попыток. Повторите через 5 минут.')
                        ATTEMPTS[ip]=prev+[t]
                    u=c.execute('SELECT * FROM users WHERE login=?',(login,)).fetchone()
                    if not u or not verify(password,u['pw']):return self.error(401,'Неверный логин или пароль.')
                    with LOCK:ATTEMPTS.pop(ip,None)
                    token=secrets.token_hex(32);csrf=secrets.token_hex(32);c.execute('DELETE FROM sessions WHERE expires<?',(int(t),));c.execute('INSERT INTO sessions VALUES(?,?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),u['id'],csrf,int(t)+43200))
                    c.commit();return self.respond(200,{'ok':True},cookie=self.cookie(token,43200))
                user=self.session(c)
                if not user:return self.error(401,'Войдите в систему.')
                if not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),user['csrf']):return self.error(403,'Недопустимый CSRF-токен.')
                if p=='/api/logout':
                    c.execute('DELETE FROM sessions WHERE token=?',(user['token'],));c.commit();return self.respond(200,{'ok':True},cookie=self.cookie('',0))
                match=re.fullmatch(r'/api/decisions/(\d+)/answer',p)
                if match:
                    # решает только руководитель со стороны заказчика, консультант не согласует сам себе
                    if user['role']!='sponsor':return self.error(403,'Решение принимает руководитель.')
                    c.execute('BEGIN IMMEDIATE');item=c.execute('SELECT * FROM decisions WHERE id=?',(int(match.group(1)),)).fetchone()
                    if not item:return self.error(404,'Вопрос не найден.')
                    if item['status'] in ('Согласовано','Отклонено'):return self.error(409,'Решение уже принято.')
                    verdict=enumval(d,'verdict',VERDICTS);comment=textval(d,'comment',1000,verdict!='Согласовано')
                    c.execute('UPDATE decisions SET status=?,comment=?,answered_by=?,answered=? WHERE id=?',(verdict,comment,user['id'],now(),item['id']))
                    if item['card']:audit(c,item['card'],user,verdict+': '+item['title'])
                    c.commit();return self.respond(200,{'ok':True})
                if user['role']=='sponsor':return self.error(403,'Роль руководителя: просмотр и решения.')
                if p=='/api/cards':
                    if user['role'] not in MANAGE:return self.error(403,'Создание карточек: консультант или администратор.')
                    vals=self.card_values(c,d)
                    cur=c.execute('INSERT INTO cards(title,function,owner,task,tool,data,criteria,status,due,baseline_minutes,baseline_quality,volume,blocker,next,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(*vals[:14],now(),now()))
                    c.execute('UPDATE cards SET hourly_cost=? WHERE id=?',(vals[14],cur.lastrowid))
                    audit(c,cur.lastrowid,user,'Создана карточка');c.commit();return self.respond(201,{'id':cur.lastrowid})
                match=re.fullmatch(r'/api/decisions/(\d+)/reply',p)
                if match:
                    if user['role'] not in MANAGE:return self.error(403,'Уточнение вносит консультант.')
                    c.execute('BEGIN IMMEDIATE');item=c.execute('SELECT * FROM decisions WHERE id=?',(int(match.group(1)),)).fetchone()
                    if not item:return self.error(404,'Вопрос не найден.')
                    if item['status']!='Нужно уточнить':return self.error(409,'Уточнение по этому вопросу не запрошено.')
                    text=textval(d,'reply',1000,True);due=dayval(d,'due')
                    c.execute("UPDATE decisions SET status='Ждёт решения',detail=?,due=?,comment='' WHERE id=?",(item['detail']+'\n\nВопрос руководителя: '+item['comment']+'\nУточнение: '+text,due,item['id']))
                    if item['card']:audit(c,item['card'],user,'Дано уточнение: '+item['title'])
                    c.commit();return self.respond(200,{'ok':True})
                if p=='/api/decisions':
                    if user['role'] not in MANAGE:return self.error(403,'Вопрос на решение готовит консультант.')
                    card=d.get('card') or None
                    if card is not None and (type(card) is not int or not c.execute('SELECT 1 FROM cards WHERE id=?',(card,)).fetchone()):raise ValueError('Выберите инициативу из списка.')
                    title=textval(d,'title',200,True)
                    c.execute('INSERT INTO decisions(card,title,detail,due,uid,created) VALUES(?,?,?,?,?,?)',(card,title,textval(d,'detail',2000,True),dayval(d,'due'),user['id'],now()))
                    if card:audit(c,card,user,'Запрошено решение: '+title)
                    c.commit();return self.respond(201,{'ok':True})
                match=re.fullmatch(r'/api/cards/(\d+)/confirm',p)
                if match:
                    id=int(match.group(1))
                    if user['role'] not in MANAGE:return self.error(403,'Подтверждение вносит консультант по документу от финансов.')
                    if not can_card(c,user,id,True):return self.error(404,'Инициатива не найдена.')
                    month=number(d,'month',1e9);note=textval(d,'note',500,True)
                    c.execute('UPDATE cards SET confirmed_month=?,confirmed_note=?,confirmed_day=?,updated=? WHERE id=?',(month,note,today(),now(),id))
                    audit(c,id,user,f'Подтверждённый эффект: {month:.0f} ₽ в месяц. {note}');c.commit();return self.respond(200,{'ok':True})
                match=re.fullmatch(r'/api/cards/(\d+)/(edit|measure)',p)
                if match:
                    id=int(match.group(1));c.execute('BEGIN IMMEDIATE');card=can_card(c,user,id,True)
                    if not card:return self.error(403,'Нет доступа к карточке.')
                    if match.group(2)=='edit':
                        if user['role'] in MANAGE:
                            vals=self.card_values(c,d)
                            if c.execute('SELECT 1 FROM measurements WHERE card=? LIMIT 1',(id,)).fetchone() and (vals[9]!=card['baseline_minutes'] or vals[10]!=card['baseline_quality']):return self.error(409,'Исходный замер после добавления наблюдений заблокирован.')
                            c.execute('UPDATE cards SET title=?,function=?,owner=?,task=?,tool=?,data=?,criteria=?,status=?,due=?,baseline_minutes=?,baseline_quality=?,volume=?,blocker=?,next=?,updated=? WHERE id=?',(*vals[:14],now(),id));c.execute('UPDATE cards SET hourly_cost=? WHERE id=?',(vals[14],id))
                        else:
                            c.execute('UPDATE cards SET status=?,blocker=?,next=?,updated=? WHERE id=?',(enumval(d,'status',STATUSES),textval(d,'blocker'),textval(d,'next'),now(),id))
                        audit(c,id,user,'Обновлена карточка и план');c.commit();return self.respond(200,{'ok':True})
                    day=dayval(d,'day')
                    if card['baseline_minutes']<=0:raise ValueError('Сначала зафиксируйте положительную исходную трудоемкость.')
                    if day>today():raise ValueError('Дата замера не должна быть в будущем.')
                    c.execute('INSERT INTO measurements(card,day,work,review,volume,quality,adoption,note,uid) VALUES(?,?,?,?,?,?,?,?,?)',(id,day,number(d,'work',100000),number(d,'review',100000),number(d,'volume'),number(d,'quality',100),number(d,'adoption',100),textval(d,'note',2000,True),user['id']))
                    audit(c,id,user,'Добавлен замер '+day);c.commit();return self.respond(201,{'ok':True})
                if p=='/api/diagnostics':
                    if user['role'] not in MANAGE and (user['role'] not in ('owner','employee') or d.get('kind')!='Опрос сотрудников'):return self.error(403,'Эта часть диагностики доступна консультанту.')
                    c.execute('INSERT INTO diagnostics(kind,question,result,uid,day) VALUES(?,?,?,?,?)',(enumval(d,'kind',['Стейкхолдеры','Опрос сотрудников','ИТ/ИБ','Рабочая группа']),textval(d,'question',400,True),textval(d,'result',3000,True),user['id'],now()))
                    c.commit();return self.respond(201,{'ok':True})
                if p=='/api/program':
                    if user['role'] not in MANAGE:return self.error(403,'Журнал программы доступен консультанту.')
                    kind=enumval(d,'kind',['Созвон','Экспертная поддержка'])
                    group=enumval(d,'group_name',['Группа 1','Группа 2','Группа 3','Общее'])
                    month=number(d,'month',3,1)
                    if month!=int(month):raise ValueError('Месяц — целое число.')
                    date=dayval(d,'date');minutes=number(d,'minutes',600,1)
                    if minutes!=int(minutes):raise ValueError('Укажите целое число минут.')
                    if date>today():raise ValueError('Укажите дату проведенной работы, не будущую.')
                    # Lock before checking limits to avoid concurrent oversubscription.
                    c.execute('BEGIN IMMEDIATE')
                    if kind=='Созвон':
                        if month not in (2,3):raise ValueError('Включенные созвоны относятся к месяцу 2 или 3.')
                        if c.execute("SELECT COUNT(*) FROM program_log WHERE kind='Созвон'").fetchone()[0]>=4:return self.error(409,'Лимит включенных созвонов (4) исчерпан; дополнительная работа согласуется отдельно.')
                    else:
                        used=c.execute("SELECT COALESCE(SUM(minutes),0) FROM program_log WHERE kind='Экспертная поддержка'").fetchone()[0]
                        if used+minutes>600:return self.error(409,'Лимит включенной экспертной поддержки (10 часов) исчерпан; дополнительная работа согласуется отдельно.')
                    c.execute('INSERT INTO program_log(kind,group_name,month,date,minutes,note,uid) VALUES(?,?,?,?,?,?,?)',(kind,group,int(month),date,int(minutes),textval(d,'note',2000,True),user['id']))
                    c.commit();return self.respond(201,{'ok':True})
                if p=='/api/labs':
                    c.execute('INSERT INTO labs(scenario,uid,response,day) VALUES(?,?,?,?)',(enumval(d,'scenario',[s['id'] for s in SCENARIOS]),user['id'],textval(d,'response',3000,True),now()))
                    c.commit();return self.respond(201,{'ok':True})
                return self.error(404,'Не найдено.')
        except sqlite3.IntegrityError:return self.error(409,'Запись с такими данными уже существует или ссылка недопустима.')
        except (ValueError,TypeError,KeyError) as e:return self.error(400,str(e))
    def card_values(self,c,d):
        uid=d.get('owner')
        if type(uid) is not int or not c.execute("SELECT id FROM users WHERE id=? AND role IN ('employee','owner','consultant','admin')",(uid,)).fetchone():raise ValueError('Укажите допустимого владельца.')
        return (textval(d,'title',180,True),enumval(d,'function',FUNCTIONS),uid,textval(d,'task',4000,True),textval(d,'tool',300),textval(d,'data',2000),textval(d,'criteria',2000,True),enumval(d,'status',STATUSES),dayval(d,'due'),number(d,'baseline_minutes',100000),number(d,'baseline_quality',100),number(d,'volume'),textval(d,'blocker'),textval(d,'next'),number({'hourly_cost':d.get('hourly_cost',0)},'hourly_cost',1e7))
def cli():
    global DATABASE,DEMO,SECURE
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',type=Path,default=Path(os.environ.get('QW_DB',str(DATABASE))));sub=p.add_subparsers(dest='command',required=True)
    serve=sub.add_parser('serve');serve.add_argument('--host',default='127.0.0.1');serve.add_argument('--port',type=int,default=8765);serve.add_argument('--demo',action='store_true');serve.add_argument('--secure-cookie',action='store_true')
    add=sub.add_parser('create-user');add.add_argument('login');add.add_argument('display');add.add_argument('role',choices=ROLES)
    pw=sub.add_parser('reset-password');pw.add_argument('login')
    a=p.parse_args();DATABASE=a.db.expanduser().resolve();os.umask(0o077);init()
    if a.command=='create-user':
        pw=getpass.getpass('Пароль (12+ символов): ');again=getpass.getpass('Повторите пароль: ')
        if pw!=again:raise ValueError('Пароли различаются')
        add_user(a.login,a.display,a.role,pw);print('Пользователь создан.');return
    if a.command=='reset-password':
        pw=getpass.getpass('Новый пароль: ');again=getpass.getpass('Повторите пароль: ')
        if pw!=again or not 12<=len(pw)<=256:raise ValueError('Пароли различаются или неверной длины')
        with db() as c:
            u=c.execute('SELECT id FROM users WHERE login=?',(a.login,)).fetchone()
            if not u:raise ValueError('Пользователь не найден.')
            c.execute('UPDATE users SET pw=? WHERE id=?',(pw_hash(pw),u['id']));c.execute('DELETE FROM sessions WHERE uid=?',(u['id'],))
        print('Пароль изменен, сессии отозваны.');return
    DEMO=a.demo;SECURE=a.secure_cookie
    if DEMO:
        if a.host not in ('127.0.0.1','localhost'):raise ValueError('Демонстрационный режим допускает только localhost.')
        with db() as c:
            existing=c.execute('SELECT login FROM users').fetchall(); marker=c.execute("SELECT value FROM workspace_meta WHERE key='demo'").fetchone()
        if not existing:seed()
        elif not marker or marker['value']!='1' or {r['login'] for r in existing}!={'employee','owner','consultant','sponsor','admin'}:raise ValueError('Укажите отдельную демонстрационную базу.')
    else:
        with db() as c:
            marker=c.execute("SELECT value FROM workspace_meta WHERE key='demo'").fetchone();has_demo=c.execute("SELECT pw FROM users WHERE login='admin'").fetchone()
            if marker or (has_demo and verify('DemoQuickWins!26',has_demo['pw'])):raise ValueError('Демонстрационную БД запрещено использовать вне демо.')
        if a.host not in ('127.0.0.1','localhost') and not SECURE:raise ValueError('Для сетевого доступа требуется --secure-cookie и HTTPS reverse proxy.')
    print(f'Quick Wins: http://{a.host}:{a.port} (режим {"демо" if DEMO else "сервер"})',flush=True)
    ThreadingHTTPServer((a.host,a.port),Handler).serve_forever()
if __name__=='__main__':
    try:cli()
    except (ValueError,sqlite3.IntegrityError) as e:sys.exit(str(e))
