import csv, http.cookiejar, io, json, os, subprocess, sys, tempfile, time, unittest, urllib.request, urllib.error
from pathlib import Path
import server
class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import socket
        cls.temp=tempfile.TemporaryDirectory()
        sock=socket.socket();sock.bind(('127.0.0.1',0));cls.port=sock.getsockname()[1];sock.close()
        cls.base=f'http://127.0.0.1:{cls.port}'
        cls.proc=subprocess.Popen([sys.executable,'server.py','--db',str(Path(cls.temp.name)/'test.sqlite3'),'serve','--demo','--port',str(cls.port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base+'/api/config',timeout=.25);break
            except Exception:time.sleep(.07)
        else:raise RuntimeError('Test server did not start')
    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate();cls.proc.wait(timeout=5);cls.temp.cleanup()
    def client(self,role):
        jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        self.req(opener,'/api/login',{'login':role,'password':'DemoQuickWins!26'},expect=200)
        return opener,self.req(opener,'/api/context')
    def req(self,client,p,data=None,csrf=None,expect=200,raw=False):
        headers={}
        if data is not None:headers['Content-Type']='application/json'
        if csrf:headers['X-CSRF-Token']=csrf
        req=urllib.request.Request(self.base+p,data=json.dumps(data).encode() if data is not None else None,headers=headers)
        try:
            with client.open(req,timeout=5) as r:status=r.status;body=r.read()
        except urllib.error.HTTPError as e:status=e.code;body=e.read()
        self.assertEqual(status,expect,body)
        return body if raw else json.loads(body)
    def test_auth(self):
        cl=urllib.request.build_opener();self.req(cl,'/api/context',expect=401);self.req(cl,'/api/login',{'login':'consultant','password':'wrong'},expect=401)
        self.req(cl,'/',raw=True)
    def test_decisions_and_confirmed(self):
        con,x=self.client('consultant');spo,y=self.client('sponsor');own,z=self.client('owner');emp,w=self.client('employee')
        self.assertEqual(len(x['decisions']),3);self.assertEqual({d['card'] for d in z['decisions']},{1,2});self.assertEqual(w['decisions'],[])
        q={'card':2,'title':'Вопрос','detail':'Почему важно','due':'2030-01-10'}
        self.req(own,'/api/decisions',q,z['csrf'],403);self.req(spo,'/api/decisions',q,y['csrf'],403);self.req(con,'/api/decisions',q,'bad',403)
        for bad in ({**q,'card':999},{**q,'card':'2'},{**q,'title':''},{**q,'due':'скоро'}):self.req(con,'/api/decisions',bad,x['csrf'],400)
        self.req(con,'/api/decisions',q,x['csrf'],201);id=self.req(spo,'/api/context')['decisions'][0]['id'];path=f'/api/decisions/{id}/answer'
        self.req(con,path,{'verdict':'Согласовано'},x['csrf'],403);self.req(spo,path,{'verdict':'Отклонено','comment':''},y['csrf'],400);self.req(spo,path,{'verdict':'Да'},y['csrf'],400)
        self.req(spo,path,{'verdict':'Нужно уточнить','comment':'Сколько документов?'},y['csrf']);rep=f'/api/decisions/{id}/reply';a={'reply':'Двадцать','due':'2030-02-01'};self.req(spo,rep,a,y['csrf'],403);self.req(own,rep,a,z['csrf'],403);self.req(con,rep,{**a,'reply':''},x['csrf'],400);self.req(con,rep,a,x['csrf']);self.req(con,rep,a,x['csrf'],409);item=self.req(spo,'/api/context')['decisions'][0];self.assertEqual((item['status'],item['due'],item['comment']),('Ждёт решения','2030-02-01',''));self.assertIn('Сколько документов?',item['detail']);self.assertIn('Двадцать',item['detail']);self.req(spo,path,{'verdict':'Согласовано','comment':''},y['csrf']);self.req(spo,path,{'verdict':'Отклонено','comment':'Поздно'},y['csrf'],409)
        self.req(spo,'/api/decisions/999/answer',{'verdict':'Согласовано'},y['csrf'],404)
        done=self.req(con,'/api/context');self.assertEqual(done['decisions'][0]['status'],'Согласовано');self.assertIn('Согласовано: Вопрос',[e['action'] for e in done['cards'][1]['events']])
        good={'month':50000,'note':'Акт'};self.req(own,'/api/cards/1/confirm',good,z['csrf'],403);self.req(spo,'/api/cards/1/confirm',good,y['csrf'],403)
        for bad in ({'month':-1,'note':'Акт'},{'month':1,'note':''},{'month':'1','note':'Акт'}):self.req(con,'/api/cards/3/confirm',bad,x['csrf'],400)
        self.req(con,'/api/cards/3/confirm',good,x['csrf']);self.assertEqual(self.req(con,'/api/context')['cards'][2]['confirmed_month'],50000)
        self.assertIn('Подтверждено финансами',self.req(con,'/api/report.csv',raw=True).decode())
    def test_consultant_and_employee(self):
        cl,x=self.client('consultant');self.assertEqual(len(x['cards']),4)
        self.req(cl,'/api/diagnostics',{'kind':'Рабочая группа','question':'Вопрос теста','result':'Ответ'},expect=403)
        self.req(cl,'/api/diagnostics',{'kind':'Рабочая группа','question':'Вопрос теста','result':'Ответ'},x['csrf'],201)
        employee,y=self.client('employee');self.assertEqual({c['id'] for c in y['cards']},{3,4});self.assertEqual(y['users'],[])
        self.req(employee,'/api/cards/1/edit',{'status':'Проба'},y['csrf'],403)
        self.req(employee,'/api/cards/3/edit',{'status':'Проба','blocker':'','next':'Тест','baseline_minutes':999,'owner':2},y['csrf'])
        y=self.req(employee,'/api/context');c=next(c for c in y['cards'] if c['id']==3);self.assertEqual(c['baseline_minutes'],45);self.assertEqual(c['owner'],1)
        self.req(employee,'/api/diagnostics',{'kind':'ИТ/ИБ','question':'Запись','result':'Данные'},y['csrf'],403)
        self.req(employee,'/api/diagnostics',{'kind':'Опрос сотрудников','question':'Что повторяется?','result':'Счета'},y['csrf'],201)
        y=self.req(employee,'/api/context');self.assertEqual(len(y['diagnostics']),1)
        self.req(employee,'/api/labs',{'scenario':'invoice','response':'Ошибка суммы'},y['csrf'],201)
        self.req(employee,'/api/cards/3/measure',{'day':server.today(),'work':20,'review':10,'volume':120,'quality':99,'adoption':50,'note':'6 образцов'},y['csrf'],201)
        y=self.req(employee,'/api/context');self.assertEqual(next(c for c in y['cards'] if c['id']==3)['effect']['hours'],15)
        self.req(employee,'/api/cards/3/measure',{'day':server.today(),'work':20,'review':10,'volume':120,'quality':99,'adoption':50,'note':'дубликат'},y['csrf'],409)
        b=self.req(employee,'/api/report.csv',raw=True).decode('utf-8-sig');self.assertIn('Проверка входящего счета',b);self.assertNotIn('Сравнение предложений поставщиков',b)
    def test_sponsor_read_only(self):
        cl,x=self.client('sponsor');self.assertGreaterEqual(len(x['cards']),4);self.req(cl,'/api/cards/1/edit',{'status':'Завершено'},x['csrf'],403)
    def test_owner_scope_and_logout(self):
        cl,x=self.client('owner');self.assertEqual({c['id'] for c in x['cards']},{1,2});self.assertEqual(x['cards'][0]['effect']['hours'],31.3)
        self.req(cl,'/api/logout',{},x['csrf']);self.req(cl,'/api/context',expect=401)
    def test_create_and_bad_input(self):
        cl,x=self.client('admin');v={'title':'=Формула','function':'Финансы','owner':1,'task':'Тестовая задача','tool':'','data':'','criteria':'Критерий','status':'Идея','due':server.today(),'baseline_minutes':20,'baseline_quality':90,'volume':12,'blocker':'','next':''}
        y=self.req(cl,'/api/cards',v,x['csrf'],201);self.assertTrue(y['id'])
        b=self.req(cl,'/api/report.csv',raw=True).decode('utf-8-sig');self.assertIn("'=Формула",b)
        self.req(cl,'/api/cards',{**v,'owner':4},x['csrf'],400)
        self.req(cl,'/api/cards',{**v,'baseline_quality':101},x['csrf'],400)
        self.req(cl,'/api/cards/1/measure',{'day':'2020-01-01','work':0,'review':0,'volume':10,'quality':80,'adoption':100,'note':'низкое качество'},x['csrf'],201)
    def test_program_limits(self):
        # лимиты берутся из настроек проекта: проверяем два набора
        cl,x=self.client('consultant');csrf=x['csrf'];p=x['project'];base={'kind':'Встреча','group_name':'Группа 1','month':1,'date':server.today(),'minutes':60,'note':'Тестовая встреча'}
        self.assertEqual((p['groups'],p['calls'],p['hours']),(3,6,10))
        before=len(x['program_log']);calls=sum(l['kind']=='Встреча' for l in x['program_log'])
        save=lambda **k:self.req(cl,'/api/project',{**p,**k},csrf)
        save(calls=calls+1,hours=2,groups=1)
        self.req(cl,'/api/program',{**base,'group_name':'Группа 2'},csrf,400);self.req(cl,'/api/program',base,csrf,201);self.req(cl,'/api/program',base,csrf,409)
        self.req(cl,'/api/program',{**base,'kind':'Экспертная поддержка','minutes':31},csrf,409);self.req(cl,'/api/program',{**base,'kind':'Экспертная поддержка','minutes':30},csrf,201)
        save();self.req(cl,'/api/program',{**base,'group_name':'Группа 2'},csrf,201)
        save(product='Старт');self.req(cl,'/api/program',base,csrf,409);self.assertNotIn('support',self.req(cl,'/api/context')['sections']);save()
        con=self.req(cl,'/api/context');self.assertEqual(len(con['program_log']),before+3)
        sp,sv=self.client('sponsor');self.req(sp,'/api/program',base,sv['csrf'],403);self.req(sp,'/api/project',p,sv['csrf'],403)
        em,ev=self.client('employee');self.assertEqual(ev['program_log'],[]);self.req(em,'/api/program',base,ev['csrf'],403)
        for bad in ({'calls':-1},{'calls':1.5},{'product':'Мини'},{'session':'завтра'}):self.req(cl,'/api/project',{**p,**bad},csrf,400)
    def test_protocol(self):
        cl,x=self.client('consultant');a={'text':'Собрать 30 счетов','due':'2030-01-10','card':3};base={'kind':'Встреча','group_name':'Общее','month':1,'date':server.today(),'minutes':45,'note':'Итоги','people':'Все'}
        for bad in ([a]*4,[{**a,'card':999}],[{**a,'text':''}],['x']):self.req(cl,'/api/program',{**base,'actions':bad},x['csrf'],400)
        self.req(cl,'/api/program',{**base,'actions':[a]},x['csrf'],201);y=self.req(cl,'/api/context');card=next(c for c in y['cards'] if c['id']==3)
        self.assertEqual(card['next'],a['text']);self.assertTrue(any('Поручение' in e['action'] for e in card['events']));log=max(y['program_log'],key=lambda l:l['id']);self.assertEqual(log['actions'][0]['who'],'Сотрудник (демо)')
    def test_survey_privacy(self):
        cl,x=self.client('consultant');sp,z=self.client('sponsor');em,w=self.client('employee');anon=urllib.request.build_opener()
        self.assertIsNone(z['surveys'][-1]['token']);self.assertEqual(w['surveys'],[]);self.assertNotIn('answers',x);self.assertEqual(x['surveys'][0]['hidden'],3);self.assertNotIn('HR',[f[0] for f in x['surveys'][0]['functions']])
        self.req(em,'/api/survey',{'action':'open'},w['csrf'],403);self.req(cl,'/api/survey',{'action':'open'},x['csrf']);y=self.req(cl,'/api/context');tok=y['surveys'][-1]['token'];old=y['surveys'][0]['token'];self.assertEqual(y['surveys'][-1]['count'],0)
        a={'function':'Финансы','task':'Сверка','hours':'2–5 часов','uses':'Иногда','tool':'Личная подписка','allowed':'Не знаю','barrier':'Нет доступа'};url='/api/survey/'+tok
        self.assertIn('form',self.req(anon,url));self.req(anon,'/s/'+tok,raw=True);self.req(anon,'/api/survey/'+'x'*24,expect=404);self.req(anon,'/api/survey/'+old,a,expect=404)
        for bad in ({**a,'uses':'Да'},{**a,'function':'Иное'},{**a,'task':'x'*201}):self.req(anon,url,bad,expect=400)
        for i in range(4):self.req(anon,url,a,expect=201)
        last=self.req(cl,'/api/context')['surveys'][-1];self.assertEqual(last['count'],4);self.assertNotIn('uses',last);self.assertNotIn('tasks',last)
        self.req(anon,url,a,expect=201);last=self.req(cl,'/api/context')['surveys'][-1];self.assertEqual((last['uses'],last['shadow']),(100,100));self.assertEqual(last['tasks'],[['Сверка','Финансы',5,'2–5 часов']])
        self.req(cl,'/api/survey',{'action':'close'},x['csrf']);self.req(anon,url,a,expect=404)
    def test_session(self):
        cl,x=self.client('consultant');em,w=self.client('employee');sp,z=self.client('sponsor');t={'title':'Задача теста','function':'Финансы','source':'Сессия'}
        self.req(sp,'/api/tasks',t,z['csrf'],403);self.req(em,'/api/tasks',t,w['csrf'],201);id=max(q['id'] for q in self.req(cl,'/api/context')['tasks']);u=f'/api/tasks/{id}'
        for bad in ({'benefit':0,'ease':3},{'benefit':5,'ease':6},{'benefit':'5','ease':5}):self.req(em,u+'/vote',bad,w['csrf'],400)
        self.req(em,u+'/vote',{'benefit':5,'ease':4},w['csrf']);self.req(em,u+'/vote',{'benefit':3,'ease':4},w['csrf']);self.req(sp,u+'/vote',{'benefit':4,'ease':2},z['csrf'])
        q=next(q for q in self.req(em,'/api/context')['tasks'] if q['id']==id);self.assertEqual((q['votes'],q['benefit'],q['ease'],q['my']),(2,3.5,3.0,[3,4]))
        self.req(em,u+'/pick',{'owner':1,'due':'2030-01-01'},w['csrf'],403);self.req(cl,u+'/pick',{'owner':4,'due':'2030-01-01'},x['csrf'],400);new=self.req(cl,u+'/pick',{'owner':1,'due':'2030-01-01'},x['csrf'],201)['id']
        self.req(cl,u+'/pick',{'owner':1,'due':'2030-01-01'},x['csrf'],409);self.assertIn(new,[c['id'] for c in self.req(em,'/api/context')['cards']])
    def test_docs_checks_final(self):
        cl,x=self.client('consultant');em,w=self.client('employee');sp,z=self.client('sponsor');d={'body':'Текст','link':''}
        self.assertEqual([bool(q['body']) for q in w['docs']],[True,False,False])
        self.req(sp,'/api/docs/data/answer',{'verdict':'Утвердить'},z['csrf'],409);self.req(cl,'/api/docs/data/send',{**d,'link':'javascript:alert(1)'},x['csrf'],400);self.req(cl,'/api/docs/data/send',d,x['csrf']);self.req(cl,'/api/docs/data/answer',{'verdict':'Утвердить'},x['csrf'],403)
        self.req(sp,'/api/docs/data/answer',{'verdict':'Вернуть','comment':''},z['csrf'],400);self.req(sp,'/api/docs/data/answer',{'verdict':'Утвердить'},z['csrf']);self.assertEqual(self.req(em,'/api/context')['docs'][2]['body'],'Текст')
        self.req(cl,'/api/docs/data/save',d,x['csrf']);self.assertEqual(self.req(sp,'/api/context')['docs'][2]['status'],'Черновик');self.req(cl,'/api/docs/other/save',d,x['csrf'],404)
        c={'key':'mail','status':'Готово','owner':'ИТ','comment':'','blocks':None};self.req(em,'/api/checks',c,w['csrf'],403);self.req(cl,'/api/checks',{**c,'key':'нет'},x['csrf'],400);self.req(cl,'/api/checks',{**c,'blocks':999},x['csrf'],400);self.req(cl,'/api/checks',c,x['csrf'])
        f={'goal':'Ц','failed':'Н','next':'Д'};self.req(sp,'/api/final',f,z['csrf'],403);self.req(sp,'/api/final/approve',{'x':1},z['csrf'],409);self.req(cl,'/api/final',{**f,'send':True},x['csrf']);self.req(cl,'/api/final/approve',{'x':1},x['csrf'],403);self.req(sp,'/api/final/approve',{'x':1},z['csrf']);self.assertEqual(self.req(sp,'/api/context')['final']['status'],'Утверждён');self.assertIsNone(self.req(em,'/api/context')['final'])
    def test_usage_assets_pulse_labs(self):
        cl,x=self.client('consultant');em,w=self.client('employee');ow,o=self.client('owner');sp,z=self.client('sponsor')
        for bad in ({'month':'2026-13','active':1,'licenses':2},{'month':'2026-10','active':3,'licenses':2}):self.req(cl,'/api/usage',bad,x['csrf'],400)
        self.req(cl,'/api/usage',{'month':'2026-10','active':5,'licenses':30},x['csrf']);self.assertEqual(self.req(sp,'/api/context')['usage'][0]['active'],5);self.assertEqual(self.req(em,'/api/context')['usage'],[])
        self.req(em,'/api/assets',{'title':'Т','body':'Б','card':1},w['csrf'],400);self.req(em,'/api/assets',{'title':'Т','body':'Б','card':3},w['csrf'],201);self.req(sp,'/api/assets',{'title':'Т','body':'Б'},z['csrf'],403)
        a={'useful':4,'trouble':'Ничего','help':''};self.req(sp,'/api/pulse',a,z['csrf'],403);self.req(em,'/api/pulse',a,w['csrf'],201);self.req(em,'/api/pulse',a,w['csrf'],409);m=self.req(sp,'/api/context')['pulse'][-1];self.assertEqual((m['count'],m['useful'],m['trouble']),(1,None,[]));self.assertTrue(self.req(em,'/api/context')['pulse_done'])
        self.req(ow,'/api/labs',{'scenario':'memo','response':'Нет задания'},o['csrf'],400);self.req(ow,'/api/labs',{'scenario':'invoice','response':'Да','selfcheck':'2 из 3'},o['csrf'],201);id=self.req(cl,'/api/context')['labs_all'][0]['id'];self.req(ow,f'/api/labs/{id}/accept',{'x':1},o['csrf'],403);self.req(cl,f'/api/labs/{id}/accept',{'x':1},x['csrf']);self.assertTrue(self.req(ow,'/api/context')['labs'][0]['accepted'])
        done=self.req(cl,'/api/context')['labs_done'];self.assertGreaterEqual(done['people'],1);self.assertLessEqual(done['accepted'],done['people']);self.assertNotIn('labs_done',self.req(ow,'/api/context'))
    def test_users_in_demo_locked(self):
        cl,x=self.client('admin');self.req(cl,'/api/users',{'login':'newuser','display':'Н','role':'employee','password':'x'*12},x['csrf'],403);self.req(cl,'/api/password',{'old':'DemoQuickWins!26','new':'y'*12},x['csrf'],403);co,y=self.client('consultant');self.req(co,'/api/users',{'login':'newuser'},y['csrf'],403)
    def test_capacity_formula(self):
        from sqlite3 import Row
        cl,x=self.client('consultant')
        c=next(c for c in x['cards'] if c['id']==1)
        self.assertAlmostEqual(c['effect']['capacity_week'],125120.0,places=1)
        self.assertEqual(c['effect']['hours'],31.3)
    def test_baseline_lock(self):
        cl,x=self.client('consultant');v=dict(x['cards'][0]);v['baseline_minutes']=100
        self.req(cl,'/api/cards/1/edit',v,x['csrf'],409)
    def test_z_measure_guard(self):
        cl,x=self.client('consultant');v={'title':'Проверка базы','function':'Финансы','owner':1,'task':'Тест','tool':'','data':'','criteria':'Тест','status':'Идея','due':server.today(),'baseline_minutes':0,'baseline_quality':90,'volume':12,'hourly_cost':1000,'blocker':'','next':''}
        y=self.req(cl,'/api/cards',v,x['csrf'],201)
        uri='/api/cards/'+str(y['id'])
        m={'day':server.today(),'work':1.5,'review':.5,'volume':12,'quality':90.5,'adoption':90.5,'note':'Контрольная выборка'}
        self.req(cl,uri+'/measure',m,x['csrf'],400)
        self.req(cl,uri+'/edit',{**v,'baseline_minutes':2.5},x['csrf'])
        self.req(cl,uri+'/measure',{**m,'note':''},x['csrf'],400)
        self.req(cl,uri+'/measure',m,x['csrf'],201)
        x=self.req(cl,'/api/context')
        self.assertEqual(next(c for c in x['cards'] if c['id']==y['id'])['effect']['quality_ok'],True)
    def test_z_csv_types(self):
        self.assertEqual(server.csvsafe(-12.5),-12.5)
        self.assertEqual(server.csvsafe('  =1+1'),"'  =1+1")
        self.assertEqual(server.csvsafe('\ttext'),"'\ttext")
class LiveTests(AppTests):
    """Рабочий режим: пользователи и пароли в интерфейсе, старая база обновляется сама."""
    @classmethod
    def setUpClass(cls):
        import socket,sqlite3
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'live.sqlite3'
        old=sqlite3.connect(path);old.executescript(server.SCHEMA)
        old.execute("INSERT INTO users VALUES(1,'boss','Админ','admin',?)",(server.pw_hash('LongPassword-1'),))
        old.execute("INSERT INTO cards(title,function,owner,task,tool,data,criteria,status,due,baseline_minutes,baseline_quality,volume,blocker,next,created,updated) VALUES('Старая','Финансы',1,'З','','','К','Пилот','2027-01-01',10,90,5,'','','','')")
        old.execute("INSERT INTO program_log(kind,group_name,month,date,minutes,note,uid) VALUES('Созвон','Общее',2,'2026-12-01',60,'Н',1)");old.execute("INSERT INTO diagnostics(kind,question,result,uid,day) VALUES('Стейкхолдеры','В','О',1,'2026-12-01')");old.commit();old.close()
        sock=socket.socket();sock.bind(('127.0.0.1',0));cls.port=sock.getsockname()[1];sock.close();cls.base=f'http://127.0.0.1:{cls.port}'
        cls.proc=subprocess.Popen([sys.executable,'server.py','--db',str(path),'serve','--port',str(cls.port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:urllib.request.urlopen(cls.base+'/api/config',timeout=.25);break
            except Exception:time.sleep(.07)
    def login(self,l,p,code=200):
        o=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()));self.req(o,'/api/login',{'login':l,'password':p},expect=code);return o
    def test_live(self):
        a=self.login('boss','LongPassword-1');x=self.req(a,'/api/context');self.assertEqual((x['cards'][0]['status'],x['program_log'][0]['kind'],x['diagnostics'][0]['kind']),('Проба','Встреча','Руководители'))
        n={'login':'anna','display':'Анна','role':'consultant','password':'AnotherPass-22'}
        for bad in ({**n,'password':'short'},{**n,'login':'а б'},{**n,'role':'root'}):self.req(a,'/api/users',bad,x['csrf'],400)
        self.req(a,'/api/users',n,x['csrf'],201);self.req(a,'/api/users',n,x['csrf'],409);b=self.login('anna','AnotherPass-22');b2=self.login('anna','AnotherPass-22');y=self.req(b,'/api/context')
        self.req(b,'/api/password',{'old':'нет','new':'ThirdPassword-3'},y['csrf'],403);self.req(b,'/api/password',{'old':'AnotherPass-22','new':'ThirdPassword-3'},y['csrf']);self.req(b,'/api/context');self.req(b2,'/api/context',expect=401)
        uid=y['user']['id'];self.req(b,f'/api/users/{uid}/reset',{'password':'FourthPassword'},y['csrf'],403);self.req(a,f'/api/users/{uid}/reset',{'password':'FourthPassword'},x['csrf']);self.req(b,'/api/context',expect=401);self.login('anna','ThirdPassword-3',401);self.login('anna','FourthPassword')
for name in [n for n in dir(AppTests) if n.startswith('test_')]:setattr(LiveTests,name,None)
if __name__=='__main__':unittest.main(verbosity=2)
