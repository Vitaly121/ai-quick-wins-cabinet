"""Разделы кабинета под продукты «Старт», «Стандарт», «Комплекс»: проект, опрос, сессия, ИТ-подготовка,
документы, использование ИИ, наработки, опрос участников, итоговый отчёт, пользователи.
Основной сервер передаёт сюда себя (s), чтобы проверки полей и журнал были общими."""
import datetime as dt, hashlib, json, re, secrets, statistics, time

PRODUCTS={
 'Старт':['home','diagnostics','session','cards','materials','report'],
 'Стандарт':['home','diagnostics','itprep','session','docs','cards','materials','report'],
 'Комплекс':['home','diagnostics','itprep','session','docs','cards','support','materials','report']}
# лимиты сопровождения задаются в настройках проекта, здесь только значения для нового проекта
PROJECT={'client':'','product':'Комплекс','session':'','groups':3,'calls':6,'hours':10}
CHECKS=[
 ('place','Где обрабатываются данные','Облако, контур компании или смешанный вариант'),
 ('backup','Резервирование','Где хранятся копии и кто за них отвечает'),
 ('tool','Разрешённый ИИ-инструмент','Какой инструмент согласован и для каких данных'),
 ('erp','Подключение к 1С','Готовые отчёты, выгрузки или прямое подключение'),
 ('mail','Почта и документы','Откуда берутся письма, вложения и сканы'),
 ('access','Права доступа','Кто выдаёт доступ и на какой срок'),
 ('anon','Обезличивание','Что убирается из документов до обработки'),
 ('env','Среда для проб','Отдельное место для проверки, без рабочих данных')]
CHECK_STATUS=['Не начато','В работе','Готово','Не требуется']
ERP=[
 ('Готовый отчёт из 1С','Сотрудник выгружает отчёт в XLSX и передаёт инструменту','Подходит для первой пробы'),
 ('Выгрузка по расписанию','1С сама складывает файл в папку','Нужен администратор 1С'),
 ('Нестандартный отчёт','Сначала настраивается отчёт, затем выгрузка','Нужен разработчик 1С'),
 ('Чтение через веб-сервис 1С','Инструмент запрашивает данные сам','Нужны права только на чтение и согласование ИБ'),
 ('Прямое чтение базы','Запросы к базе в обход 1С','Не рекомендуем: риск ошибок и нарушения прав'),
 ('Запись в 1С','Инструмент создаёт черновик, проводит сотрудник','Только после подтверждённого качества')]
DOCS=[
 ('priorities','Приоритеты ИИ и план развития ИТ','1. Зачем компании ИИ: какие показатели хотим улучшить.\n2. Функции, с которых начинаем, и почему.\n3. Что из плана развития ИТ нужно сделать раньше.\n4. Кто отвечает за направление.\n5. Как и когда пересматриваем приоритеты.'),
 ('policy','Политика использования ИИ','1. Какие инструменты разрешены.\n2. Для каких задач их можно использовать.\n3. Что запрещено: решения без человека, личные аккаунты для рабочих данных.\n4. Кто проверяет результат.\n5. Куда обращаться с вопросами.'),
 ('data','Правила работы с данными','1. Какие данные можно передавать инструменту.\n2. Что обезличиваем: названия компаний, имена, реквизиты.\n3. Кто выдаёт доступ.\n4. Где хранятся результаты и сколько.\n5. Что делать при ошибке или утечке.')]
SURVEY={
 'hours':['До 2 часов','2–5 часов','5–10 часов','Больше 10 часов'],
 'uses':['Каждый день','Иногда','Не пользуюсь'],
 'tool':['Корпоративный','Бесплатный из интернета','Личная подписка','Никакой'],
 'allowed':['Да','Нет','Не знаю'],
 'barrier':['Нет доступа','Не знаю, можно ли','Не доверяю результату','Нет времени разобраться','Ничего не мешает']}
MIN_GROUP=5   # меньшие группы не показываем, чтобы нельзя было узнать человека
MIN_PULSE=3
SCHEMA='''
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL, function TEXT NOT NULL, source TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', card INTEGER REFERENCES cards(id), dropped INTEGER NOT NULL DEFAULT 0, uid INTEGER NOT NULL REFERENCES users(id), day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS votes(task INTEGER NOT NULL REFERENCES tasks(id), uid INTEGER NOT NULL REFERENCES users(id), benefit INTEGER NOT NULL, ease INTEGER NOT NULL, PRIMARY KEY(task,uid));
CREATE TABLE IF NOT EXISTS checks(key TEXT PRIMARY KEY, status TEXT NOT NULL, owner TEXT NOT NULL, comment TEXT NOT NULL, blocks INTEGER REFERENCES cards(id), updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS docs(key TEXT PRIMARY KEY, body TEXT NOT NULL, link TEXT NOT NULL, status TEXT NOT NULL, comment TEXT NOT NULL DEFAULT '', person TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS surveys(n INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, open INTEGER NOT NULL, day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS answers(id INTEGER PRIMARY KEY, survey INTEGER NOT NULL REFERENCES surveys(n), function TEXT NOT NULL, task TEXT NOT NULL, hours TEXT NOT NULL, uses TEXT NOT NULL, tool TEXT NOT NULL, allowed TEXT NOT NULL, barrier TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage(month TEXT PRIMARY KEY, active INTEGER NOT NULL, licenses INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY, title TEXT NOT NULL, card INTEGER REFERENCES cards(id), body TEXT NOT NULL, uid INTEGER NOT NULL REFERENCES users(id), day TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pulse(month TEXT NOT NULL, who TEXT NOT NULL, useful INTEGER NOT NULL, trouble TEXT NOT NULL, help TEXT NOT NULL, PRIMARY KEY(month,who));
'''
STATUS_MAP={'Диагностика':'Подготовка','Готово к пилоту':'Подготовка','Пилот':'Проба','Заблокировано':'Остановлено'}
BROAD=('sponsor','admin','consultant')

def cols(c,table): return [r['name'] for r in c.execute(f'PRAGMA table_info({table})')]
def migrate(c):
    c.executescript(SCHEMA)
    for table,items in (('cards',(('plan_minutes','REAL NOT NULL DEFAULT 0'),('plan_adoption','REAL NOT NULL DEFAULT 0'))),
                        ('labs',(('selfcheck',"TEXT NOT NULL DEFAULT ''"),('accepted',"TEXT NOT NULL DEFAULT ''"))),
                        ('program_log',(('people',"TEXT NOT NULL DEFAULT ''"),('actions',"TEXT NOT NULL DEFAULT '[]'")))):
        have=cols(c,table)
        for col,kind in items:
            if col not in have:c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {kind}')
    for a,b in STATUS_MAP.items():c.execute('UPDATE cards SET status=? WHERE status=?',(b,a))
    c.execute("UPDATE diagnostics SET kind='Руководители' WHERE kind='Стейкхолдеры'")
def meta(c,key,default):
    r=c.execute('SELECT value FROM workspace_meta WHERE key=?',(key,)).fetchone()
    return {**default,**json.loads(r['value'])} if r else dict(default)
def put(c,key,value): c.execute('INSERT INTO workspace_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps(value,ensure_ascii=False)))
def project(c): return meta(c,'project',PROJECT)

def summary(rows):
    """Сводка опроса. Пока ответов меньше MIN_GROUP, отдаём только их число."""
    n=len(rows);out={'count':n,'min':MIN_GROUP}
    if n<MIN_GROUP:return out
    share=lambda k,part:round(100*sum(1 for r in part if k(r))/len(part))
    uses=lambda r:r['uses']!='Не пользуюсь'
    shadow=lambda r:uses(r) and (r['tool'] in ('Бесплатный из интернета','Личная подписка') or r['allowed']!='Да')
    out.update(uses=share(uses,rows),shadow=share(shadow,rows),unsure=share(lambda r:r['allowed']=='Не знаю',rows),
        barriers=sorted(([b,share(lambda r:r['barrier']==b,rows)] for b in SURVEY['barrier']),key=lambda x:-x[1]),functions=[],tasks=[],hidden=0)
    for fn in dict.fromkeys(r['function'] for r in rows):
        part=[r for r in rows if r['function']==fn]
        if len(part)<MIN_GROUP:out['hidden']+=len(part);continue
        out['functions'].append([fn,len(part),share(uses,part),share(shadow,part)])
        seen={}
        for r in part:
            t=r['task'].strip()
            if t:seen.setdefault(t.lower(),[t,fn,0,[]]);seen[t.lower()][2]+=1;seen[t.lower()][3].append(SURVEY['hours'].index(r['hours']))
        out['tasks']+=[[t,f,k,SURVEY['hours'][round(statistics.mean(h))]] for t,f,k,h in seen.values()]
    out['tasks'].sort(key=lambda x:-x[2]);out['tasks']=out['tasks'][:30]
    return out

def extra(s,c,user,ctx):
    """Дополняет ответ /api/context данными новых разделов с учётом роли."""
    broad=user['role'] in BROAD;manager=user['role'] in s.MANAGE;mine={x['id'] for x in ctx['cards']}
    p=project(c);ctx['project']=p;ctx['sections']=PRODUCTS[p['product']];ctx['products']=list(PRODUCTS)
    tasks=[dict(r) for r in c.execute('SELECT * FROM tasks WHERE dropped=0 ORDER BY id')]
    for t in tasks:
        v=c.execute('SELECT uid,benefit,ease FROM votes WHERE task=?',(t['id'],)).fetchall();t['votes']=len(v)
        t['benefit']=round(sum(x['benefit'] for x in v)/len(v),1) if v else 0;t['ease']=round(sum(x['ease'] for x in v)/len(v),1) if v else 0
        t['my']=next(([x['benefit'],x['ease']] for x in v if x['uid']==user['id']),None)
    ctx['tasks']=tasks
    have={r['key']:dict(r) for r in c.execute('SELECT * FROM checks')}
    ctx['checks']=[{'key':k,'title':t,'hint':h,'status':'Не начато','owner':'','comment':'','blocks':None,**{a:b for a,b in have.get(k,{}).items() if a!='key'}} for k,t,h in CHECKS]
    ctx['check_status']=CHECK_STATUS;ctx['erp']=ERP
    dv={r['key']:dict(r) for r in c.execute('SELECT * FROM docs')}
    ctx['docs']=[{'key':k,'title':t,'body':body,'link':'','status':'Черновик','comment':'','person':'','updated':'',**dv.get(k,{})} for k,t,body in DOCS]
    if not broad:ctx['docs']=[d if d['status']=='Утверждён' else {**d,'body':'','link':'','comment':''} for d in ctx['docs']]
    rounds=[]
    for r in c.execute('SELECT * FROM surveys ORDER BY n'):
        rounds.append({'n':r['n'],'open':bool(r['open']),'day':r['day'],'token':r['token'] if manager else None,**summary(c.execute('SELECT * FROM answers WHERE survey=?',(r['n'],)).fetchall())})
    ctx['surveys']=rounds if broad else [];ctx['survey_form']=SURVEY
    ctx['usage']=[dict(r) for r in c.execute('SELECT * FROM usage ORDER BY month')] if broad else []
    ctx['assets']=[dict(r) for r in c.execute('SELECT assets.*,users.display FROM assets JOIN users ON users.id=assets.uid ORDER BY assets.id DESC')]
    ctx['final']=meta(c,'final',{'goal':'','failed':'','next':'','status':'Черновик','person':'','day':''}) if broad else None
    rows=[dict(r) for r in c.execute('SELECT * FROM pulse ORDER BY month')];months=[]
    for m in dict.fromkeys(r['month'] for r in rows):
        part=[r for r in rows if r['month']==m];ok=len(part)>=MIN_PULSE
        months.append({'month':m,'count':len(part),'min':MIN_PULSE,'useful':round(sum(r['useful'] for r in part)/len(part),1) if ok else None,'trouble':sorted(r['trouble'] for r in part if r['trouble']) if ok else [],'help':sorted(r['help'] for r in part if r['help']) if ok else []})
    ctx['pulse']=months if broad else [];ctx['pulse_done']=any(r['who']==who(c,user) and r['month']==s.today()[:7] for r in rows)
    for l in ctx['program_log']:l['actions']=json.loads(l['actions'])
    if broad:ctx['labs_done']=dict(zip(('people','accepted'),c.execute("SELECT COUNT(DISTINCT uid),COUNT(DISTINCT CASE WHEN accepted<>'' THEN uid END) FROM labs").fetchone()))
    if manager:ctx['labs_all']=[dict(r) for r in c.execute('SELECT labs.*,users.display FROM labs JOIN users ON users.id=labs.uid ORDER BY labs.id DESC')]
    return ctx
def who(c,user):
    """Отметка «ответил в этом месяце» без имени: по ней нельзя узнать человека без ключа из базы."""
    salt=meta(c,'pulse_salt',{'v':''})
    if not salt['v']:salt={'v':secrets.token_hex(16)};put(c,'pulse_salt',salt)
    return hashlib.sha256((salt['v']+str(user['id'])).encode()).hexdigest()

def score(d,k):
    v=d.get(k)
    if type(v) is not int or not 1<=v<=5:raise ValueError('Оценка от 1 до 5.')
    return v
def count(d,k,maxv):
    v=s_number(d,k,maxv)
    if v!=int(v):raise ValueError('Нужно целое число.')
    return int(v)
def s_number(d,k,maxv):
    v=d.get(k)
    if type(v) not in (int,float) or not 0<=v<=maxv:raise ValueError('Проверьте число: '+k)
    return v
def weblink(s,d,k):
    v=s.textval(d,k,500)
    if v and not re.match(r'https?://[^\s<>"]+$',v):raise ValueError('Ссылка должна начинаться с https://')
    return v
def take_answer(s,c,token,d):
    r=c.execute('SELECT n FROM surveys WHERE token=? AND open=1',(token,)).fetchone()
    if not r:return None
    vals=[s.enumval(d,'function',s.FUNCTIONS),s.textval(d,'task',200)]+[s.enumval(d,k,SURVEY[k]) for k in ('hours','uses','tool','allowed','barrier')]
    c.execute('INSERT INTO answers(survey,function,task,hours,uses,tool,allowed,barrier) VALUES(?,?,?,?,?,?,?,?)',(r['n'],*vals));return True

def post(s,h,c,user,p,d):
    """Возвращает True, если запрос обработан здесь."""
    role=user['role'];manager=role in s.MANAGE;ok=lambda code=200,**x:(c.commit(),h.respond(code,{'ok':True,**x}),True)[2];no=lambda code,t:(h.error(code,t),True)[1]
    if p=='/api/project':
        if not manager:return no(403,'Настройки проекта меняет консультант.')
        v={'client':s.textval(d,'client',120),'product':s.enumval(d,'product',list(PRODUCTS)),'session':s.dayval(d,'session') if d.get('session') else '','groups':count(d,'groups',20),'calls':count(d,'calls',100),'hours':count(d,'hours',1000)}
        put(c,'project',v);return ok()
    if p=='/api/tasks':
        if role=='sponsor':return no(403,'Задачи добавляют консультант и сотрудники.')
        c.execute('INSERT INTO tasks(title,function,source,note,uid,day) VALUES(?,?,?,?,?,?)',(s.textval(d,'title',180,True),s.enumval(d,'function',s.FUNCTIONS),s.enumval(d,'source',['Опрос','Интервью','Сессия','Публичная диагностика']),s.textval(d,'note',1000),user['id'],s.now()));return ok(201)
    m=re.fullmatch(r'/api/tasks/(\d+)/(vote|pick|drop)',p)
    if m:
        t=c.execute('SELECT * FROM tasks WHERE id=? AND dropped=0',(int(m[1]),)).fetchone()
        if not t:return no(404,'Задача не найдена.')
        if t['card']:return no(409,'По этой задаче уже создана инициатива.')
        if m[2]=='vote':
            c.execute('INSERT INTO votes(task,uid,benefit,ease) VALUES(?,?,?,?) ON CONFLICT(task,uid) DO UPDATE SET benefit=excluded.benefit,ease=excluded.ease',(t['id'],user['id'],score(d,'benefit'),score(d,'ease')));return ok()
        if not manager:return no(403,'Выбор фиксирует консультант.')
        if m[2]=='drop':c.execute('UPDATE tasks SET dropped=1 WHERE id=?',(t['id'],));return ok()
        owner=d.get('owner')
        if type(owner) is not int or not c.execute("SELECT 1 FROM users WHERE id=? AND role!='sponsor'",(owner,)).fetchone():raise ValueError('Укажите ответственного.')
        cur=c.execute('INSERT INTO cards(title,function,owner,task,tool,data,criteria,status,due,baseline_minutes,baseline_quality,volume,blocker,next,created,updated) VALUES(?,?,?,?,?,?,?,?,?,0,100,0,?,?,?,?)',(t['title'],t['function'],owner,t['note'] or t['title'],'','','Определить до начала пробы','Идея',s.dayval(d,'due'),'','Измерить исходное время, качество и объём операций',s.now(),s.now()))
        c.execute('UPDATE tasks SET card=? WHERE id=?',(cur.lastrowid,t['id']));s.audit(c,cur.lastrowid,user,'Выбрана на сессии');return ok(201,id=cur.lastrowid)
    if p=='/api/checks':
        if not manager:return no(403,'Чек-лист ведёт консультант.')
        key=s.enumval(d,'key',[k for k,_,_ in CHECKS]);card=d.get('blocks') or None
        if card is not None and (type(card) is not int or not c.execute('SELECT 1 FROM cards WHERE id=?',(card,)).fetchone()):raise ValueError('Выберите инициативу из списка.')
        c.execute('INSERT INTO checks(key,status,owner,comment,blocks,updated) VALUES(?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET status=excluded.status,owner=excluded.owner,comment=excluded.comment,blocks=excluded.blocks,updated=excluded.updated',(key,s.enumval(d,'status',CHECK_STATUS),s.textval(d,'owner',120),s.textval(d,'comment',1000),card,s.now()));return ok()
    m=re.fullmatch(r'/api/docs/([a-z]+)/(save|send|answer)',p)
    if m:
        base=next((x for x in DOCS if x[0]==m[1]),None)
        if not base:return no(404,'Документ не найден.')
        cur=c.execute('SELECT * FROM docs WHERE key=?',(m[1],)).fetchone();status=cur['status'] if cur else 'Черновик'
        if m[2]=='answer':
            if role!='sponsor':return no(403,'Документ утверждает руководитель.')
            if status!='На согласовании':return no(409,'Документ не отправлен на согласование.')
            yes=s.enumval(d,'verdict',['Утвердить','Вернуть'])=='Утвердить'
            c.execute('UPDATE docs SET status=?,comment=?,person=?,updated=? WHERE key=?',('Утверждён' if yes else 'Черновик',s.textval(d,'comment',1000,not yes),user['display'],s.now(),m[1]));return ok()
        if not manager:return no(403,'Документы готовит консультант.')
        body=s.textval(d,'body',20000,True);link=weblink(s,d,'link')
        c.execute("INSERT INTO docs(key,body,link,status,comment,person,updated) VALUES(?,?,?,?,'','',?) ON CONFLICT(key) DO UPDATE SET body=excluded.body,link=excluded.link,status=excluded.status,comment='',person='',updated=excluded.updated",(m[1],body,link,'На согласовании' if m[2]=='send' else 'Черновик',s.now()));return ok()
    if p=='/api/survey':
        if not manager:return no(403,'Опрос открывает консультант.')
        act=s.enumval(d,'action',['open','close']);c.execute('UPDATE surveys SET open=0')
        if act=='open':c.execute('INSERT INTO surveys(token,open,day) VALUES(?,1,?)',(secrets.token_urlsafe(18),s.today()))
        return ok()
    if p=='/api/usage':
        if not manager:return no(403,'Данные вносит консультант.')
        month=s.textval(d,'month',7,True)
        if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',month):raise ValueError('Месяц в формате ГГГГ-ММ.')
        a,l=count(d,'active',1000000),count(d,'licenses',1000000)
        if a>l:raise ValueError('Активных пользователей не может быть больше, чем лицензий.')
        c.execute('INSERT INTO usage VALUES(?,?,?) ON CONFLICT(month) DO UPDATE SET active=excluded.active,licenses=excluded.licenses',(month,a,l));return ok()
    if p=='/api/assets':
        if role=='sponsor':return no(403,'Наработки добавляют участники проекта.')
        card=d.get('card') or None
        if card is not None and (type(card) is not int or not s.can_card(c,user,card)):raise ValueError('Выберите инициативу из списка.')
        c.execute('INSERT INTO assets(title,card,body,uid,day) VALUES(?,?,?,?,?)',(s.textval(d,'title',180,True),card,s.textval(d,'body',10000,True),user['id'],s.now()));return ok(201)
    if p=='/api/pulse':
        if role not in ('owner','employee'):return no(403,'Опрос для участников рабочих групп.')
        c.execute('INSERT INTO pulse VALUES(?,?,?,?,?)',(s.today()[:7],who(c,user),score(d,'useful'),s.textval(d,'trouble',500),s.textval(d,'help',500)));return ok(201)
    if p in ('/api/final','/api/final/approve'):
        f=meta(c,'final',{'goal':'','failed':'','next':'','status':'Черновик','person':'','day':''})
        if p.endswith('approve'):
            if role!='sponsor':return no(403,'Отчёт утверждает руководитель.')
            if f['status']!='На согласовании':return no(409,'Отчёт не отправлен на утверждение.')
            f.update(status='Утверждён',person=user['display'],day=s.today())
        else:
            if not manager:return no(403,'Выводы вносит консультант.')
            f.update({k:s.textval(d,k,3000) for k in ('goal','failed','next')},status='На согласовании' if d.get('send') is True else 'Черновик',person='',day='')
        put(c,'final',f);return ok()
    m=re.fullmatch(r'/api/labs/(\d+)/accept',p)
    if m:
        if not manager:return no(403,'Ответ принимает консультант.')
        if not c.execute('UPDATE labs SET accepted=? WHERE id=?',(user['display'],int(m[1]))).rowcount:return no(404,'Ответ не найден.')
        return ok()
    if p=='/api/password':
        if s.DEMO:return no(403,'В демо пароли не меняются.')
        row=c.execute('SELECT pw FROM users WHERE id=?',(user['id'],)).fetchone()
        if not isinstance(d.get('old'),str) or not s.verify(d['old'],row['pw']):return no(403,'Текущий пароль неверный.')
        set_password(s,c,user['id'],d.get('new'),keep=user['token']);return ok()
    m=re.fullmatch(r'/api/users(?:/(\d+)/reset)?',p)
    if m:
        if role!='admin':return no(403,'Пользователями управляет администратор.')
        if s.DEMO:return no(403,'В демо пользователи не создаются.')
        if m[1]:
            if not c.execute('SELECT 1 FROM users WHERE id=?',(int(m[1]),)).fetchone():return no(404,'Пользователь не найден.')
            set_password(s,c,int(m[1]),d.get('password'));return ok()
        login,display,r=s.textval(d,'login',48,True),s.textval(d,'display',100,True),s.enumval(d,'role',s.ROLES)
        if not re.fullmatch(r'[a-zA-Z0-9._-]{3,48}',login):raise ValueError('Логин: латинские буквы, цифры, точка, дефис, от 3 знаков.')
        c.execute('INSERT INTO users(login,display,role,pw) VALUES(?,?,?,?)',(login,display,r,s.pw_hash(good(d.get('password')))));return ok(201)
    return False
def good(pw):
    if not isinstance(pw,str) or not 12<=len(pw)<=256:raise ValueError('Пароль от 12 символов.')
    return pw
def set_password(s,c,uid,pw,keep=None):
    c.execute('UPDATE users SET pw=? WHERE id=?',(s.pw_hash(good(pw)),uid));c.execute('DELETE FROM sessions WHERE uid=? AND token IS NOT ?',(uid,keep))

def actions(s,c,user,d,day):
    """Поручения из протокола встречи: до трёх, каждое сразу видно в карточке инициативы."""
    items=d.get('actions') or []
    if not isinstance(items,list) or len(items)>3:raise ValueError('Не больше трёх поручений.')
    out=[]
    for a in items:
        if not isinstance(a,dict):raise ValueError('Проверьте поручения.')
        text,due,card=s.textval(a,'text',300,True),s.dayval(a,'due'),a.get('card') or None
        row=c.execute('SELECT cards.title,users.display FROM cards JOIN users ON users.id=cards.owner WHERE cards.id=?',(card,)).fetchone() if type(card) is int else None
        if card and not row:raise ValueError('Выберите инициативу из списка.')
        if row:c.execute('UPDATE cards SET next=?,updated=? WHERE id=?',(text,s.now(),card));s.audit(c,card,user,f'Поручение со встречи {day}: {text}')
        out.append({'text':text,'due':due,'card':card,'title':row['title'] if row else '','who':row['display'] if row else ''})
    return json.dumps(out,ensure_ascii=False)

def seed(s,c):
    day=lambda n:(dt.date.today()+dt.timedelta(days=n)).isoformat()
    put(c,'project',{**PROJECT,'client':'АО «Пример» (демо)','session':day(-28)})
    c.execute('UPDATE cards SET plan_minutes=40,plan_adoption=80 WHERE id=1');c.execute('UPDATE cards SET plan_minutes=35,plan_adoption=60 WHERE id=2');c.execute('UPDATE cards SET plan_minutes=20,plan_adoption=70 WHERE id=3')
    for card,ago,work,review,volume,q,a in ((1,28,58,20,60,96,25),(1,21,45,18,60,96,42),(1,14,36,14,60,97,55),(2,21,48,20,30,97,15),(2,14,40,20,30,97,25)):
        c.execute('INSERT INTO measurements(card,day,work,review,volume,quality,adoption,note,uid) VALUES(?,?,?,?,?,?,?,?,2)',(card,day(-ago),work,review,volume,q,a,'Контрольная выборка, 10 операций'))
    for t,f,src,votes,card in (('Сравнение предложений поставщиков','Закупки','Интервью',((5,4),(5,4),(4,4)),1),('Контроль обязательств по договорам','Юридическая функция','Опрос',((4,3),(5,3)),2),('Проверка входящего счета','Финансы','Опрос',((5,4),(4,5)),3),('Ответы на вопросы сотрудников','HR','Сессия',((3,4),(4,3)),4),('Разбор заявок в службу поддержки','ИТ и внутренний сервис','Опрос',((4,5),(3,4)),None),('Сводка по просроченной задолженности','Финансы','Интервью',((4,4),),None),('Подготовка протоколов встреч','Другое','Опрос',((2,5),(3,5)),None),('Прогноз закупок по всем складам','Закупки','Сессия',((5,1),(5,2)),None)):
        i=c.execute('INSERT INTO tasks(title,function,source,card,uid,day) VALUES(?,?,?,?,3,?)',(t,f,src,card,s.now())).lastrowid
        for u,(b,e) in zip((4,2,1),votes):c.execute('INSERT INTO votes VALUES(?,?,?,?)',(i,u,b,e))
    for k,st,o,cm,bl in (('place','Готово','Служба ИТ','Облако провайдера в России',None),('backup','Готово','Служба ИТ','Копии каждый день',None),('tool','Готово','Служба ИБ','Корпоративный ассистент',None),('erp','В работе','Администратор 1С','Начинаем с готовых отчётов',3),('access','В работе','Служба ИТ','Доступ на время пробы',None),('anon','Не начато','Юрист','Нужен перечень полей',2)):
        c.execute('INSERT INTO checks VALUES(?,?,?,?,?,?)',(k,st,o,cm,bl,s.now()))
    for (k,_,body),st,p in zip(DOCS,('Утверждён','На согласовании','Черновик'),('Руководитель (демо)','','')):c.execute("INSERT INTO docs VALUES(?,?,'',?,'',?,?)",(k,body,st,p,s.now()))
    c.execute('INSERT INTO surveys VALUES(1,?,1,?)',(secrets.token_urlsafe(18),day(-40)))
    pool={'Финансы':('Сверка счетов с заказами','Ввод первичных документов'),'Закупки':('Сравнение предложений','Поиск поставщиков'),'Юридическая функция':('Проверка договоров','Проверка договоров'),'HR':('Ответы сотрудникам','Подбор резюме')}
    for i in range(24):
        f=list(pool)[(0,0,0,1,1,2,2,3)[i%8]];u=SURVEY['uses'][(1,2,0,1,2,1)[i%6]];t='Никакой' if u=='Не пользуюсь' else SURVEY['tool'][(1,0,1,2)[i%4]]
        c.execute('INSERT INTO answers(survey,function,task,hours,uses,tool,allowed,barrier) VALUES(1,?,?,?,?,?,?,?)',(f,pool[f][i%2],SURVEY['hours'][(1,2,2,3)[i%4]],u,t,SURVEY['allowed'][(2,0,2,1,0)[i%5]],SURVEY['barrier'][(1,3,0,2,1,4)[i%6]]))
    m=dt.date.today().replace(day=1);prev=(m-dt.timedelta(days=1)).replace(day=1)
    c.execute('INSERT INTO usage VALUES(?,?,30)',(prev.isoformat()[:7],11));c.execute('INSERT INTO usage VALUES(?,?,30)',(m.isoformat()[:7],19))
    c.execute('INSERT INTO assets(title,card,body,uid,day) VALUES(?,?,?,?,?)',('Промпт: сравнить предложения по критериям',1,'Составь таблицу по предложениям из файлов. Столбцы: поставщик, цена с НДС, срок, аванс, доставка, отклонения от требований. Для каждого значения укажи файл и страницу. Если данных нет, напиши «не указано». Вывод о выборе не делай.',2,s.now()))
    for i,(u,t,hp) in enumerate(((4,'Мало времени на проверку','Показать пример проверки'),(3,'Не все файлы читаются',''),(5,'',''))):c.execute('INSERT INTO pulse VALUES(?,?,?,?,?)',(prev.isoformat()[:7],'демо'+str(i),u,t,hp))
    c.execute('INSERT INTO program_log(kind,group_name,month,date,minutes,note,uid,people,actions) VALUES(?,?,1,?,60,?,3,?,?)',('Встреча','Группа 1',day(-14),'Разобрали две ошибки в сравнении предложений, уточнили критерии.','Владелец, консультант',json.dumps([{'text':'Сверить выборку и правила оценки','due':day(3),'card':1,'title':'Сравнение предложений поставщиков','who':'Владелец (демо)'}],ensure_ascii=False)))
    c.execute('INSERT INTO program_log(kind,group_name,month,date,minutes,note,uid) VALUES(?,?,1,?,90,?,3)',('Экспертная поддержка','Группа 1',day(-10),'Помощь с промптом и проверкой результата.'))
    put(c,'final',{'goal':'Сократить время на сравнение предложений, проверку договоров и счетов без потери качества.','failed':'','next':'','status':'Черновик','person':'','day':''})
