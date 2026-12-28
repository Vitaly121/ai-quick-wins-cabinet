window.demoRole='consultant';
const demoState=window.initialDemo;
const clone=x=>JSON.parse(JSON.stringify(x));
// демо не стареет: все даты сдвигаются к сегодняшнему дню
{const shift=Math.round((Date.parse(localDay())-Date.parse(demoState.server_day))/86400000);
 const move=v=>new Date(Date.parse(v.slice(0,10))+shift*86400000).toISOString().slice(0,10)+v.slice(10);
 const walk=o=>{for(const k in o){if(o[k]&&typeof o[k]==='object')walk(o[k]);else if(['day','due','created','updated','date','answered','confirmed_day'].includes(k)&&typeof o[k]==='string'&&/^\d{4}-\d\d-\d\d/.test(o[k]))o[k]=move(o[k])}};
 if(shift)walk(demoState)}
const demoTime=()=>new Date().toISOString();
function demoUser(){return demoState.users.find(u=>u.role===window.demoRole)}
function demoEffect(c){const m=c.measurements[0];return m?{net_minutes:c.baseline_minutes-m.work-m.review,hours:Math.round((c.baseline_minutes-m.work-m.review)*m.volume*m.adoption/100/60*10)/10,quality_ok:m.quality>=c.baseline_quality,capacity_week:c.hourly_cost>0?Math.round((c.baseline_minutes-m.work-m.review)*m.volume*m.adoption/100/60*c.hourly_cost*100)/100:null}:null}
window.demoApi=async(path,method,data)=>{
 let u=demoUser(), manager=['admin','consultant'].includes(u.role), broad=manager||u.role==='sponsor';
 if(path==='/api/config')return {demo:true};
 if(path==='/api/context'){
   let copy=clone(demoState);copy.user=u;copy.cards=copy.cards.filter(c=>broad||c.owner===u.id);
   for(const c of copy.cards){c.effect=demoEffect(c);c.owner_name=demoState.users.find(x=>x.id===c.owner)?.display||'Сотрудник'}
   if(!manager)copy.users=[];if(!broad)copy.program_log=[];copy.diagnostics=copy.diagnostics.filter(d=>broad||d.uid===u.id);copy.labs=copy.labs.filter(l=>l.uid===u.id);{const mine=new Set(copy.cards.map(c=>c.id));copy.decisions=copy.decisions.filter(d=>broad||mine.has(d.card))}copy.demo=true;copy.csrf='demo';copy.server_day=localDay();return copy
 }
 const dm=path.match(/^\/api\/decisions\/(\d+)\/answer$/);
 if(dm){if(u.role!=='sponsor')throw Error('Решение принимает руководитель.');const x=demoState.decisions.find(d=>d.id===Number(dm[1]));if(!x)throw Error('Вопрос не найден.');if(['Согласовано','Отклонено'].includes(x.status))throw Error('Решение уже принято.');if(!['Согласовано','Отклонено','Нужно уточнить'].includes(data.verdict))throw Error('Недопустимое значение: verdict');if(data.verdict!=='Согласовано'&&!data.comment?.trim())throw Error('Напишите, что изменить или почему нет.');Object.assign(x,{status:data.verdict,comment:data.comment||'',answered_by:u.id,answered_name:u.display,answered:demoTime()});const c=demoState.cards.find(c=>c.id===x.card);if(c)c.events.unshift({day:demoTime(),action:data.verdict+': '+x.title,display:u.display});return {ok:true}}
 if(method!=='POST'||u.role==='sponsor')throw Error('Доступно только чтение в этой роли.');
 const rp=path.match(/^\/api\/decisions\/(\d+)\/reply$/);
 if(rp&&manager){const x=demoState.decisions.find(d=>d.id===Number(rp[1]));if(x?.status!=='Нужно уточнить')throw Error('Уточнение по этому вопросу не запрошено.');if(!data.reply?.trim())throw Error('Напишите уточнение.');Object.assign(x,{status:'Ждёт решения',detail:x.detail+'\n\nВопрос руководителя: '+x.comment+'\nУточнение: '+data.reply,due:data.due,comment:''});return {ok:true}}
 if(path==='/api/decisions'&&manager){demoState.decisions.unshift({id:Math.max(0,...demoState.decisions.map(d=>d.id))+1,card:data.card||null,title:data.title,detail:data.detail,due:data.due,status:'Ждёт решения',comment:'',uid:u.id,author:u.display,created:demoTime(),answered_by:null,answered:'',answered_name:null});return {ok:true}}
 const cf=path.match(/^\/api\/cards\/(\d+)\/confirm$/);
 if(cf&&manager){const c=demoState.cards.find(x=>x.id===Number(cf[1]));if(!data.note?.trim())throw Error('Укажите документ или основание.');Object.assign(c,{confirmed_month:data.month,confirmed_note:data.note,confirmed_day:localDay()});c.events.unshift({day:demoTime(),action:'Подтверждённый эффект: '+data.month+' ₽ в месяц (демо)',display:u.display});return {ok:true}}
 if(path==='/api/cards'&&manager){let id=Math.max(0,...demoState.cards.map(c=>c.id))+1;demoState.cards.push({confirmed_month:0,confirmed_note:'',confirmed_day:'',...data,id,created:demoTime(),updated:demoTime(),owner_name:demoState.users.find(x=>x.id===data.owner)?.display,measurements:[],events:[{day:demoTime(),action:'Создана карточка (демо)',display:u.display}]});return {id}}
 let m=path.match(/^\/api\/cards\/(\d+)\/(edit|measure)$/);
 if(m){let c=demoState.cards.find(x=>x.id===Number(m[1]));if(!c||(!manager&&c.owner!==u.id))throw Error('Карточка недоступна.');if(m[2]==='edit'){
   if(manager){if(c.measurements.length&&(c.baseline_minutes!==data.baseline_minutes||c.baseline_quality!==data.baseline_quality))throw Error('Исходные значения после замеров заблокированы.');Object.assign(c,data)}else Object.assign(c,{status:data.status,next:data.next,blocker:data.blocker});
   c.events.unshift({day:demoTime(),action:'Карточка изменена (демо)',display:u.display})
 }else{if(c.baseline_minutes<=0)throw Error('Сначала зафиксируйте положительную исходную трудоемкость.');if(!data.note?.trim()||data.note.length>2000)throw Error('Укажите метод замера.');if(c.measurements.some(x=>x.day===data.day))throw Error('Замер за этот день уже существует.');if(data.day>localDay())throw Error('Нельзя внести замер в будущем.');c.measurements.push({...data,card:c.id,uid:u.id});c.measurements.sort((a,b)=>b.day.localeCompare(a.day));c.events.unshift({day:demoTime(),action:'Добавлен замер '+data.day+' (демо)',display:u.display})}return {ok:true}}
 if(path==='/api/diagnostics'&&(manager||data.kind==='Опрос сотрудников')){demoState.diagnostics.unshift({...data,uid:u.id,day:demoTime(),display:u.display});return {ok:true}}
 if(path==='/api/program'&&manager){let logs=demoState.program_log||[];if(data.date>localDay())throw Error('Дата не должна быть в будущем.');if(data.kind==='Созвон'){if(![2,3].includes(data.month))throw Error('Созвоны в месяцах 2–3.');if(logs.filter(l=>l.kind==='Созвон').length>=4)throw Error('Лимит 4 созвона исчерпан.')}else if(logs.filter(l=>l.kind==='Экспертная поддержка').reduce((a,l)=>a+l.minutes,0)+data.minutes>600)throw Error('Лимит 10 часов исчерпан.');logs.unshift({...data,uid:u.id,display:u.display});demoState.program_log=logs;return {ok:true}}
 if(path==='/api/labs'){demoState.labs.unshift({...data,uid:u.id,day:demoTime()});return {ok:true}}
 throw Error('Операция недоступна в этой демороли.');
};
