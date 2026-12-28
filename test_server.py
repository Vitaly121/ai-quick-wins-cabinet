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
        self.req(employee,'/api/cards/1/edit',{'status':'Пилот'},y['csrf'],403)
        self.req(employee,'/api/cards/3/edit',{'status':'Пилот','blocker':'','next':'Тест','baseline_minutes':999,'owner':2},y['csrf'])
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
        cl,x=self.client('consultant');csrf=x['csrf'];base={'kind':'Созвон','group_name':'Группа 1','month':2,'date':server.today(),'minutes':60,'note':'Тестовая встреча'}
        self.req(cl,'/api/program',{**base,'month':1},csrf,400)
        for i in range(4):self.req(cl,'/api/program',{**base,'group_name':'Общее' if i==0 else 'Группа '+str(i%3+1)},csrf,201)
        self.req(cl,'/api/program',base,csrf,409)
        self.req(cl,'/api/program',{**base,'kind':'Экспертная поддержка','minutes':599},csrf,201)
        self.req(cl,'/api/program',{**base,'kind':'Экспертная поддержка','minutes':2},csrf,409)
        self.req(cl,'/api/program',{**base,'kind':'Экспертная поддержка','minutes':1},csrf,201)
        con=self.req(cl,'/api/context');self.assertEqual(len(con['program_log']),6)
        sp,sv=self.client('sponsor');self.assertEqual(len(sv['program_log']),6);self.req(sp,'/api/program',base,sv['csrf'],403)
        em,ev=self.client('employee');self.assertEqual(ev['program_log'],[]);self.req(em,'/api/program',base,ev['csrf'],403)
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
if __name__=='__main__':unittest.main(verbosity=2)
