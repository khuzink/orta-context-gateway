import {h,btn,card,stack,actions,segment,field,input,select,title,header,notice,workspace,muted,small,meta,message,loading,record,roleLabel,date,status,icon,modal,showError,busyButton,CATEGORIES,ROLES,DENIAL,timeLocal,quantity} from './js/ui.js';
import {request,session,errorText,isUncertain,UNKNOWN} from './js/api.js';

const root=document.querySelector('#app'),auth=session();
let history=[],route={view:'access',tab:'recipients'},screenVersion=0,mutationBusy=false,loginAbort=null,loginEpoch=0,tokenOnce=null;
const roots={access:'Доступ',claims:'Мой контекст',audit:'История'};
const labels={recipient:'Получатель',claim:'Утверждение',claimForm:'Утверждение',builder:'Предоставить доступ',confirm:'Разрешение',token:'Токен доступа',permission:'Разрешение',revoke:'Отзыв доступа'};
const events={granted:'Доступ предоставлен',read_allowed:'Контекст выдан по токену',read_denied:'В чтении отказано',revoked:'Доступ отозван'};
const fresh=(view,props={})=>({view,...props});
function section(r){return r.section||(r.view==='claims'||r.view==='claim'||r.view==='claimForm'?'claims':r.view==='audit'?'audit':'access')}
function valid(v){return v===screenVersion&&!!auth.user}
function clearDialog(){document.querySelectorAll('dialog').forEach(d=>{d.close();d.remove()})}
function wipeOnce(){if(tokenOnce){tokenOnce.value=null;tokenOnce=null}}
function clearAll(){
 loginEpoch++;loginAbort?.abort();loginAbort=null;auth.clear();screenVersion++;history=[];route=fresh('access',{tab:'recipients'});wipeOnce();mutationBusy=false;clearDialog();root.replaceChildren();
}
function logout(){clearAll();login()}
function resetSession(){clearAll();login('Сессия истекла. Войдите снова.')}
function login(error=''){
 const email=input('email',{type:'email',max:200,required:true,autocomplete:'username'});
 const password=input('password',{type:'password',max:200,required:true,autocomplete:'off'});
 const feedback=h('div',{class:'stack'},error?message(error,'error'):null);
 const submit=btn('Войти',null,{type:'submit',kind:'primary'});
 const form=h('form',{class:'card auth-card',autocomplete:'off'},title('Войти в ORTA','Учебная среда Context Gateway'),feedback,field('E-mail',email,'Учебная учётная запись'),field('Пароль',password,'Пароль из тестовой среды'),submit);
 form.addEventListener('submit',async e=>{
  e.preventDefault();if(submit.disabled||!form.reportValidity())return;
  const ver=++loginEpoch;loginAbort=new AbortController();feedback.replaceChildren();busyButton(submit,true,'Войти');email.disabled=true;password.disabled=true;
  const body={email:email.value.trim(),password:password.value};password.value='';
  try{
   const data=await request('/api/auth/login',{method:'POST',body,signal:loginAbort.signal});if(ver!==loginEpoch)return;
   if(typeof data.token!=='string'||!data.user?.id){showError(feedback,'Не удалось подтвердить вход.');return}
   auth.start(data);route=fresh('access',{tab:'recipients'});history=[];render();
  }catch(e){if(ver===loginEpoch)showError(feedback,errorText(e))}
  finally{body.password='';if(ver===loginEpoch&&submit.isConnected){email.disabled=false;password.disabled=false;busyButton(submit,false,'Войти');password.focus()}}
 });
 const main=workspace(form);main.classList.add('auth-workspace');root.replaceChildren(header(),notice(),main);
}
function profile(){
 if(mutationBusy)return;
 const u=auth.user;if(!u)return;
 modal({title:u.display_name,body:stack(muted(u.email),muted('Владелец контекста')),confirm:'Выйти из аккаунта',cancel:'Закрыть',profile:true,danger:true,action:requestLogout});
}
function requestLogout(){
 if(tokenOnce&&!tokenOnce.copied){
  modal({title:'Выйти без сохранения токена?',body:'Токен больше нельзя будет увидеть. Разрешение останется действующим.',confirm:'Выйти без сохранения токена',danger:true,action:logout});
 }else if(route.dirty){
  modal({title:'Выйти из аккаунта?',body:'Несохранённые изменения будут потеряны.',confirm:'Выйти без сохранения',danger:true,action:logout});
 }else logout();
}
function commitRoute(next,{push=true,rootNav=false}={}){
 if(rootNav)history=[];else if(push)history.push(route);
 route=next;render();
}
function leaveToken(){
 if(!tokenOnce)return;
 const id=tokenOnce.id;
 const finish=()=>{wipeOnce();history=[];commitRoute(fresh('permission',{id,tab:'composition'}),{push:false});};
 if(tokenOnce.copied)finish();
 else modal({title:'Закрыть без сохранения токена?',body:'Повторно показать токен невозможно. Разрешение останется действующим.',confirm:'Закрыть без сохранения',cancel:'Вернуться к токену',danger:true,action:finish});
}
function navigate(next,options={}){
 if(mutationBusy)return;
 if(route.view==='token'){leaveToken();return}
 if(route.dirty&&!options.keepDraft){
  modal({title:'Несохранённые изменения',body:'Если продолжить, изменения будут потеряны.',confirm:'Закрыть без сохранения',cancel:'Продолжить редактирование',danger:true,action:()=>{route.dirty=false;commitRoute(next,options)}});
 }else commitRoute(next,options);
}
function back({keepDraft=false}={}){
 if(mutationBusy)return;
 if(route.view==='token'){leaveToken();return}
 if(route.view==='confirm')keepDraft=true;
 const finish=()=>{route=history.pop()||fresh(section(route)==='claims'?'claims':'access');render()};
 if(route.dirty&&!keepDraft)modal({title:'Несохранённые изменения',body:'Если вернуться, изменения будут потеряны.',confirm:'Закрыть без сохранения',cancel:'Продолжить редактирование',danger:true,action:finish});else finish();
}
function afterMutation(next){history=[];route=next;render()}
function checkList(target){
 // Preserve the draft object in memory and offer explicit return from the list.
 const old=route;old.dirty=false;
 commitRoute(fresh(target,{returnDraft:old,tab:'permissions'}),{push:false});
}
function render({focus=true}={}){
 if(!auth.user){login();return}
 const current=++screenVersion;
 const active=section(route);
 const detail=labels[route.view]||null;
 const nav=h('nav',{class:'nav','aria-label':'Разделы'},Object.entries(roots).map(([v,l])=>h('button',{type:'button','aria-current':active===v?'page':null,disabled:mutationBusy,on:{click:()=>navigate(fresh(v,v==='access'?{tab:'recipients'}:{}),{rootNav:true})}},l)));
 const main=workspace(loading());
 root.replaceChildren(header({detail,back:()=>back(),user:auth.user,profile}),notice(),nav,main);
 if(focus)main.focus({preventScroll:true});
 const screen=route;
 Promise.resolve().then(()=>views[screen.view](screen,current)).then(content=>{
  if(!valid(current))return;
  main.replaceChildren(content);
  if(focus&&document.activeElement===main){const heading=main.querySelector('h1');if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true})}}
  if(screen.returnDraft)main.prepend(message('Сверьте состояние записи. Вернитесь к форме только после проверки.'),btn('Вернуться к форме',()=>{const draft=screen.returnDraft;draft.unknown=false;draft.dirty=true;route=draft;render()}));
 }).catch(e=>{
  if(!valid(current))return;
  if(e.status===401){resetSession();return}
  main.replaceChildren(stack(title('Не удалось загрузить экран'),message(errorText(e),'error'),btn('Повторить',()=>render(),{kind:'primary'}),detail?btn('Назад',()=>back()):null));
 });
}
async function api(path,opts){const generation=auth.generation;try{return await auth.api(path,opts)}catch(e){if(e.status===401&&auth.generation===generation)resetSession();throw e}}
function refresh(){render()}
function mutate({button,feedback,work,success,conflict,check='access',form,screen=route}){
 if(mutationBusy||screen.unknown)return;
 mutationBusy=true;const version=screenVersion;const oldLabel=button.textContent;feedback.replaceChildren();busyButton(button,true,oldLabel);
 const controls=[...root.querySelectorAll('button,input,select,textarea')].filter(x=>x!==button&&!x.disabled);
 controls.forEach(x=>x.disabled=true);
 Promise.resolve().then(work).then(result=>{if(valid(version)){mutationBusy=false;success(result)}}).catch(async e=>{
  if(!valid(version))return;
  if(isUncertain(e)){
   screen.unknown=true;feedback.replaceChildren(message(UNKNOWN,'error'),btn('Проверить список',()=>checkList(check)));button.disabled=true;
  }else if(conflict&&(e.status===409||e.code==='claim_not_found')){try{await conflict(e,feedback)}catch(err){if(valid(version))showError(feedback,errorText(err))}}
  else showError(feedback,errorText(e));
 }).finally(()=>{
  if(valid(version)){mutationBusy=false;controls.forEach(x=>{if(x.isConnected)x.disabled=false});if(button.isConnected){busyButton(button,false,oldLabel);if(screen.unknown)button.disabled=true}}
 });
}
function permissionCard(c){
 return h('section',{class:'card permission-card'},status(c.effective_status||c.status),h('h3',{},c.recipient_name+' · '+roleLabel(c.recipient_role)),h('p',{},c.purpose),small('До '+date(c.expires_at)),btn('Открыть разрешение',()=>navigate(fresh('permission',{id:c.id,tab:'composition'}))));
}
function claimCard(c){
 return h('article',{class:'card compact'},h('span',{class:'accent small'},(CATEGORIES[c.category]||c.category)+' · Редакция '+c.revision),h('p',{class:'claim-text'},c.text),small(c.status==='archived'?'В архиве':c.active_consent_count?'Действующих разрешений: '+c.active_consent_count:'Нет действующего доступа'),btn('Открыть',()=>navigate(fresh('claim',{id:c.id}))));
}
function recipientGroups(consents){
 const groups=new Map();for(const c of consents){const key=JSON.stringify([c.recipient_name,c.recipient_role]);if(!groups.has(key))groups.set(key,{name:c.recipient_name,role:c.recipient_role,consents:[]});groups.get(key).consents.push(c)}
 return [...groups.values()];
}
function newBuilder({name='',role='psychologist',claimId}={}){
 return fresh('builder',{draft:{name,role,purpose:'',expires:'',selected:new Map(),preselect:claimId||null},dirty:false});
}
// A replacement is a separate consent, never a rotation of the original token.
function copyBuilder(c,{revokedNow=false}={}){
 const r=newBuilder({name:c.recipient_name,role:c.recipient_role});
 r.draft.purpose=c.purpose;
 const until=new Date(c.expires_at);
 r.draft.expires=+until>Date.now()+60000?timeLocal(until):'';
 for(const item of c.claims)r.draft.selected.set(item.id,item);
 r.copySource={id:c.id,revokedNow};
 if(!r.draft.expires)r.copySource.expiryRequired=true;
 return r;
}
function openReplacement(c,{revokedNow=false}={}){
 // The source has already been closed; the new grant is still just a draft.
 history=[fresh('permission',{id:c.id,tab:'composition'})];
 route=copyBuilder(c,{revokedNow});render();
}
const views={};
views.access=async r=>{
 const consents=await api('/api/consents?status=all');let tab=r.tab||'recipients';
 const newBtn=btn('Новое разрешение',()=>navigate(newBuilder()),{kind:'primary',full:true});
 const list=h('div',{class:'stack'});
 function draw(){
  if(tab==='recipients'){
   const groups=recipientGroups(consents);
   list.replaceChildren(...(groups.length?groups.map(g=>card(h('h3',{},g.name),muted(roleLabel(g.role)+' · '+g.consents.filter(c=>c.effective_status==='active').length+' действующих разрешений'),btn('Открыть карточку',()=>navigate(fresh('recipient',{name:g.name,role:g.role}))))):[message('Получателей пока нет. Предоставьте доступ к контексту.')]));
  }else{
   const filter=select('status',[['all','Статус: все'],['active','Активно'],['expired','Срок истёк'],['revoked','Отозвано']],r.filter||'all');filter.className='control';
   const results=h('div',{class:'stack permissions-list'});
   function apply(){r.filter=filter.value;const data=consents.filter(c=>filter.value==='all'||c.effective_status===filter.value);results.replaceChildren(...(data.length?data.map(permissionCard):[message('Нет разрешений с выбранным статусом.')]))}
   filter.addEventListener('change',apply);apply();list.replaceChildren(h('div',{class:'permission-toolbar'},field('Статус разрешения',filter),newBtn),results);
  }
 }
 draw();return stack(r.issueWarning?message('Разрешение создано, но токен не получен. Проверьте список. Потерянный токен не восстанавливается.','error'):null,title('Доступ',tab==='recipients'?'Управление разрешениями на чтение вашего контекста.':'Разрешения на чтение вашего контекста.'),h('div',{class:tab==='recipients'?'grid-two':'stack'},stack(segment([['recipients','Получатели'],['permissions','Разрешения']],tab,k=>{r.tab=k;refresh()}),list),tab==='recipients'?newBtn:null));
};
views.recipient=async r=>{
 const consents=(await api('/api/consents?status=all')).filter(c=>c.recipient_name===r.name&&c.recipient_role===r.role);
 const active=consents.filter(c=>c.effective_status==='active'),past=consents.filter(c=>c.effective_status!=='active');
 return stack(title(r.name,roleLabel(r.role)+' · карточка получателя'),h('div',{class:'grid-two recipient-card-layout'},stack(message('Имя и роль указаны владельцем при выдаче разрешения; это не зарегистрированный контакт.','','Личность не подтверждена'),h('h2',{},'Действующие разрешения'),active.length?active.map(permissionCard):muted('Действующих разрешений нет.')),stack(h('h2',{},'Прошлые разрешения'),past.length?past.map(permissionCard):muted('Прошлых разрешений нет.'),btn('Поделиться контекстом',()=>navigate(newBuilder(r)),{kind:'primary'}),btn('К получателям',()=>navigate(fresh('access',{tab:'recipients'}),{rootNav:true})))));
};
views.claims=async r=>{
 const state=r.filterStatus||'active',data=await api('/api/claims?status='+state);
 const search=input('search',{type:'search',placeholder:'Найти утверждение',value:r.search||''});
 const filter=select('access',[['all','Все'],['yes','Есть действующий доступ'],['no','Нет действующего доступа']],r.access||'all');
 const list=h('div',{class:'stack claims-list'});
 function apply(){r.search=search.value;r.access=filter.value;const q=search.value.toLocaleLowerCase('ru');const items=data.filter(c=>(!q||c.text.toLocaleLowerCase('ru').includes(q))&&(filter.value==='all'||(filter.value==='yes'?c.active_consent_count>0:c.active_consent_count===0)));list.replaceChildren(h('h2',{},'Утверждения · '+items.length),...(items.length?items.map(claimCard):[message('Утверждений не найдено.')]))}
 search.addEventListener('input',apply);filter.addEventListener('change',apply);apply();
 return stack(title('Мой контекст','Утверждения, которые вы формулируете о себе.'),h('div',{class:'claims-layout'},h('div',{class:'claims-create'},btn('Создать утверждение',()=>navigate(fresh('claimForm',{category:'goal',text:''})),{kind:'primary',full:true})),h('div',{class:'claims-tabs'},segment([['active','Активные'],['archived','Архив']],state,k=>{r.filterStatus=k;refresh()})),h('div',{class:'stack claims-controls'},field('Поиск',search),field('Текущий доступ',filter)),list));
};
views.claim=async r=>{
 const [c,links]=await Promise.all([api('/api/claims/'+encodeURIComponent(r.id)),api('/api/claims/'+encodeURIComponent(r.id)+'/consents')]);
 const feedback=h('div',{class:'stack'});const active=c.status==='active';const archive=btn('Архивировать',()=>modal({title:'Архивировать утверждение?',body:'Утверждение будет исключено из текущих проекций. История разрешений сохранится.',confirm:'Архивировать',danger:true,action:()=>mutate({button:archive,feedback,work:()=>api('/api/claims/'+c.id+'/archive',{method:'POST'}),success:()=>refresh(),check:'claims'})}),{kind:'danger',disabled:r.unknown});
 if(r.unknown)feedback.append(message(UNKNOWN,'error'),btn('Проверить список',()=>checkList('claims')));
 return stack(title('Утверждение','Карточка утверждения'),h('div',{class:'grid-two claim-detail-layout'},card(status(c.status),h('span',{class:'accent'},CATEGORIES[c.category]||c.category),h('p',{class:'claim-text large'},c.text),small('Редакция '+c.revision)),stack(feedback,
 active?stack(btn('Редактировать',()=>navigate(fresh('claimForm',{id:c.id,category:c.category,text:c.text})),{disabled:c.active_consent_count>0}),c.active_consent_count?small('Изменение текста и категории недоступно, пока действует разрешение.'):null,btn('Предоставить доступ',()=>navigate(newBuilder({claimId:c.id})),{kind:'primary'}),archive):null,
 card(h('h3',{},'Действующих разрешений · '+c.active_consent_count),c.active_consents.length?c.active_consents.map(x=>btn(x.recipient_label+' · '+x.purpose,()=>navigate(fresh('permission',{id:x.id,tab:'composition'})))):muted('Сейчас утверждение никому не выдаётся.')),
 h('h2',{},'Связанные разрешения'),links.length?links.map(x=>card(status(x.status),h('strong',{},x.recipient_label),muted(x.purpose),x.granted===false?small('Выдача не подтверждена'):null,btn('Открыть разрешение',()=>navigate(fresh('permission',{id:x.id,tab:'composition'}))))):muted('Связанных разрешений нет.'),btn('К списку утверждений',()=>navigate(fresh('claims'),{rootNav:true})))));
};
views.claimForm=async r=>{
 const category=select('category',Object.entries(CATEGORIES),r.category||'goal');
 const text=h('textarea',{name:'text',maxlength:1000,required:true,rows:'5'});text.value=r.text||'';
 const feedback=h('div',{class:'stack'});const save=btn('Сохранить',null,{kind:'primary',type:'submit'});
 const form=h('form',{class:'stack'},field('Категория',category),field('Текст утверждения',text,'От 1 до 1000 символов.'),feedback,save,btn('Отмена',()=>back()));
 const changed=()=>{r.category=category.value;r.text=text.value;r.dirty=true};form.addEventListener('input',changed);form.addEventListener('change',changed);
 form.addEventListener('submit',e=>{
  e.preventDefault();if(!text.value.trim()){showError(feedback,'Введите текст утверждения.');return}
  r.category=category.value;r.text=text.value;r.dirty=true;
  mutate({button:save,feedback,form,work:()=>api(r.id?'/api/claims/'+r.id:'/api/claims',{method:r.id?'PATCH':'POST',body:{category:r.category,text:r.text.trim()}}),success:c=>{
   if(r.builder){const previous=r.builder;if(previous.draft.selected.size<20)previous.draft.selected.set(c.id,c);history.pop();route=previous;route.dirty=true;render()}else afterMutation(fresh('claim',{id:c.id}));
  },check:'claims'});
 });
 if(r.unknown){save.disabled=true;feedback.append(message(UNKNOWN,'error'),btn('Проверить список',()=>checkList('claims')))}
 return h('div',{class:'stack narrow-screen'},title(r.id?'Редактировать утверждение':'Создать утверждение'),card(form));
};
views.builder=async r=>{
 const data=await api('/api/claims?status=active'),d=r.draft;
 if(d.preselect){const c=data.find(c=>c.id===d.preselect);if(c)d.selected.set(c.id,c);d.preselect=null}
 // The checked revision is preserved across return from confirmation; only explicit
 // conflict recovery replaces it with the current server revision.
 const removed=[...d.selected.keys()].filter(id=>!data.some(c=>c.id===id));removed.forEach(id=>d.selected.delete(id));
 if(r.copySource&&removed.length)r.copySource.excluded=true;
 const name=input('recipient_name',{value:d.name,max:100,required:true});
 const role=select('recipient_role',Object.entries(ROLES),d.role);
 const purpose=input('purpose',{value:d.purpose,max:500,required:true});
 const expiry=input('expires_at',{type:'datetime-local',value:d.expires,required:true});
 expiry.min=timeLocal(Date.now()+60000);expiry.max=timeLocal(Date.now()+90*86400000);
 const count=h('strong',{},'Выбрано: '+d.selected.size+' из 20'),tiny=small(d.selected.size+' из 20'),feedback=h('div',{class:'stack'});
 const checkboxes=[];
 const create=btn('Создать утверждение',()=>{change();navigate(fresh('claimForm',{category:'goal',text:'',builder:r,section:'access'}),{keepDraft:true})});
 const limitHint=small('Лимит достигнут. Снимите один выбор, чтобы добавить утверждение.');
 function update(){count.textContent='Выбрано: '+d.selected.size+' из 20';tiny.textContent=d.selected.size+' из 20';checkboxes.forEach(x=>x.disabled=!x.checked&&d.selected.size>=20);create.disabled=d.selected.size>=20;limitHint.hidden=d.selected.size<20}
 const change=()=>{d.name=name.value;d.role=role.value;d.purpose=purpose.value;d.expires=expiry.value;r.dirty=true};
 const fields=card(h('h2',{},'Условия доступа'),field('Получатель',name,'Имя указывается вами, личность не проверяется.'),field('Роль',role),field('Цель предоставления',purpose),field('Доступ до',expiry,'В будущем, не более 90 дней. Используется часовой пояс устройства.'));
 fields.classList.add('builder-fields');
 const claims=stack(h('div',{class:'row spread'},h('h2',{},'Утверждения'),tiny),small('Только активные утверждения. Выберите от 1 до 20.'),(removed.length||r.copySource?.excluded)?message('Недоступные утверждения исключены. Проверьте состав.','error'):null,
 data.length?data.map(c=>{
  const checked=h('input',{type:'checkbox',checked:d.selected.has(c.id)});
  checkboxes.push(checked);
  checked.addEventListener('change',()=>{r.dirty=true;if(checked.checked&&d.selected.size<20)d.selected.set(c.id,c);else{checked.checked=false;d.selected.delete(c.id)}update()});
  return h('label',{class:'checkbox-row'},checked,h('span',{},h('strong',{class:'accent small'},CATEGORIES[c.category]||c.category),h('span',{class:'claim-text'},c.text)));
 }):muted('Нет активных утверждений.'),create,limitHint);
 claims.classList.add('builder-claims');
 const review=btn('Проверить состав',null,{kind:'primary',type:'submit'});const foot=h('section',{class:'builder-footer'},count,muted('Проверьте точный состав и условия перед выдачей.'),feedback,h('div',{class:'builder-actions'},review,btn('Отмена',()=>back())));
 const form=h('form',{class:'grid-two builder-form'},fields,claims,foot);form.addEventListener('input',change);form.addEventListener('change',change);
 form.addEventListener('submit',e=>{
  e.preventDefault();change();const until=new Date(d.expires);
  if(!d.name.trim()||!d.purpose.trim()||!d.selected.size||d.selected.size>20||!Number.isFinite(+until)||until<=new Date()||until>Date.now()+90*86400000){showError(feedback,'Заполните условия, выберите от 1 до 20 утверждений и допустимый срок.');return}
  // Confirmation must show exactly latest selected revision, not hidden stale text.
  let revised=false;
  for(const [id,c] of d.selected){const latest=data.find(x=>x.id===id);if(latest&&latest.revision!==c.revision){d.selected.set(id,latest);revised=true}}
  if(revised){showError(feedback,'Состав изменён. Проверьте актуальный текст и подтвердите ещё раз.');return}
  navigate(fresh('confirm',{draft:d,builder:r,dirty:true}),{keepDraft:true});
 });update();return stack(title('Предоставить доступ','Выберите только те утверждения, которыми хотите поделиться.'),r.copySource?message((r.copySource.revokedNow?'Прежнее разрешение отозвано. ':'Прежнее разрешение не действует. ')+'Условия перенесены в черновик. Проверьте их и подтвердите новую выдачу.'+(r.copySource.expiryRequired?' Укажите новый срок доступа.':''),'','Новое разрешение на основе прежнего'):null,r.notice?message(r.notice,'error'):null,form);
};
views.confirm=async r=>{
 const d=r.draft,feedback=h('div',{class:'stack'});
 const submit=btn('Предоставить доступ',()=>mutate({button:submit,feedback,work:()=>api('/api/consents',{method:'POST',body:{recipient_name:d.name.trim(),recipient_role:d.role,purpose:d.purpose.trim(),expires_at:new Date(d.expires).toISOString(),claims:[...d.selected.values()].map(c=>({id:c.id,revision:c.revision}))}}),success:c=>{
  if(typeof c.consent_token!=='string'||!c.consent_token){afterMutation(fresh('access',{tab:'permissions',issueWarning:true}));return}
  const {consent_token,...safe}=c;tokenOnce={...safe,value:consent_token,copied:false};afterMutation(fresh('token',{id:c.id}));
 },conflict:async(e,where)=>{
  if(e.code==='claim_revision_mismatch'||e.code==='claim_not_found'){
   const latest=await api('/api/claims?status=active');if(route!==r)return;
   for(const id of d.selected.keys()){const match=latest.find(c=>c.id===id);if(match)d.selected.set(id,match);else d.selected.delete(id)}
   r.builder.notice='Состав изменился. Проверьте актуальные тексты и подтвердите ещё раз.';
   mutationBusy=false;history.pop();route=r.builder;render();
  }else showError(where,errorText(e));
 }}),{kind:'primary',disabled:r.unknown});
 if(r.unknown)feedback.append(message(UNKNOWN,'error'),btn('Проверить список',()=>checkList('access')));
 return stack(title('Проверьте разрешение','Доступ ещё не предоставлен. Проверьте точный состав перед подтверждением.'),h('div',{class:'confirmation-layout'},h('div',{class:'confirm-conditions'},card(h('h2',{},'Условия доступа'),meta([['Получатель (как указано)',d.name+' · '+roleLabel(d.role)],['Цель предоставления',d.purpose],['Доступ до',date(d.expires)]]))),h('div',{class:'stack confirm-records'},h('h2',{},'Выбранные утверждения · '+d.selected.size),[...d.selected.values()].map(c=>record(c,{revision:true})),message('Получатель с токеном сможет повторно читать разрешённый контекст до окончания срока или отзыва. Отзыв не вернёт уже сохранённые копии.','','Последствия предоставления доступа')),h('div',{class:'stack confirm-actions'},feedback,submit,btn('Вернуться к редактированию',()=>back({keepDraft:true})))));
};
views.token=async r=>{
 if(!tokenOnce||tokenOnce.id!==r.id)return message('Токен больше недоступен. Откройте разрешение.');
 const t=tokenOnce,feedback=h('div',{class:'stack'});const actual=h('p',{class:'token'},t.value);
 const copy=btn('Копировать токен',async()=>{
  try{if(!navigator.clipboard?.writeText)throw new Error();await navigator.clipboard.writeText(t.value);if(tokenOnce!==t)return;t.copied=true;feedback.replaceChildren(message('Токен скопирован.','success'))}
  catch{if(tokenOnce===t)showError(feedback,'Не удалось скопировать токен. Выделите и скопируйте вручную.')}
 },{kind:'primary',iconName:'copy'});
 return h('div',{class:'stack narrow-screen'},title('Доступ предоставлен','Разрешение успешно создано. Токен показывается только сейчас.'),card(h('span',{class:'accent'},'Разрешение активно'),h('h2',{},t.recipient_name+' · '+roleLabel(t.recipient_role)),small(quantity(t.claims.length,'утверждение','утверждения','утверждений')+' · до '+date(t.expires_at)),h('strong',{},'Токен доступа'),actual,copy,feedback,message('Передайте токен самостоятельно. Он действует до срока или отзыва. Потерянный токен не восстанавливается: в карточке разрешения выберите «Перевыпустить доступ».','','Сохраните токен перед закрытием'),btn('Закрыть и открыть разрешение',leaveToken)));
};
function auditCard(e,consents=[],link=true){
 const c=consents.find(x=>x.id===e.consent_id);
 const actor=e.actor_type==='owner'?'Владелец':'Получатель по токену';
 return h('section',{class:'card audit-card'},h('h3',{},events[e.event_type]||e.event_type),small(date(e.created_at)),muted(actor+(c?' · '+c.recipient_name+' · '+c.purpose:'')),e.event_type==='read_denied'&&e.details?.reason?small(DENIAL['permission_'+e.details.reason]||'Доступ не предоставлен.'):null,link?btn('Открыть разрешение',()=>navigate(fresh('permission',{id:e.consent_id,tab:'composition'}))):null);
}
views.permission=async r=>{
 const c=await api('/api/consents/'+encodeURIComponent(r.id)),tab=r.tab||'composition';
 let body;
 if(tab==='preview'){const p=await api('/api/consents/'+c.id+'/projection-preview');body=stack(h('h2',{},'Доступно сейчас · '+p.claims.length),muted('Предпросмотр владельца. Не создаёт событие чтения в журнале.'),p.active?(p.claims.length?p.claims.map(x=>record(x)):message('Нет доступных утверждений.')):message(DENIAL[p.status]||'Доступ закрыт.'))}
 else if(tab==='history'){const a=await api('/api/consents/'+c.id+'/audit?limit=50');body=stack(h('h2',{},'События разрешения'),muted('Только события этого разрешения.'),a.length?a.map(e=>auditCard(e,[c],false)):message('Событий пока нет.'))}
 else body=stack(h('h2',{},'Состав · '+c.claims.length),small('История связей. Показаны текущие редакции, а не снимок исходного текста.'),c.claims.map(x=>card(status(x.status),record(x,{revision:true}),btn('Открыть утверждение',()=>navigate(fresh('claim',{id:x.id,section:'access'}))))));
 const details=h('details',{class:'card permission-summary-card',open:r.conditionsOpen??matchMedia('(min-width: 768px)').matches,on:{toggle:e=>{r.conditionsOpen=e.currentTarget.open}}},
  h('summary',{class:'permission-summary'},
   h('span',{class:'permission-summary-top'},h('strong',{},c.recipient_name+' · '+roleLabel(c.recipient_role)),status(c.effective_status)),
   h('span',{class:'small'},'Личность не подтверждена'),
   h('span',{class:'permission-summary-bottom'},h('span',{class:'small'},'До '+date(c.expires_at)),h('span',{class:'permission-summary-toggle'},'Условия',icon('chevron-down')))),
  h('div',{class:'permission-summary-details'},small('Получатель указан владельцем.'),meta([['Выдано',date(c.created_at)],...(c.revoked_at?[['Отозвано',date(c.revoked_at)]]:[]),...(c.revoke_reason?[['Причина отзыва',c.revoke_reason]]:[])])));
 const localTabs=segment([['composition','Состав'],['preview','Предпросмотр'],['history','События']],tab,x=>{r.tab=x;refresh()});
 localTabs.classList.add('permission-tabs');localTabs.setAttribute('role','group');localTabs.setAttribute('aria-label','Разделы разрешения');
 const active=c.status==='active'&&c.effective_status==='active';
 const recovery=active?stack(small('Токен нельзя показать повторно. Если он потерян, перевыпустите доступ.'),btn('Перевыпустить доступ',()=>navigate(fresh('revoke',{id:c.id,reason:'Потерян токен доступа',reissue:true})))):btn('Создать на основе разрешения',()=>navigate(copyBuilder(c)));
 return stack(title(c.purpose,'Разрешение · условия неизменяемы'),h('div',{class:'permission-detail-layout'},h('div',{class:'permission-conditions'},details),h('div',{class:'stack permission-content'},localTabs,body),h('div',{class:'stack permission-actions'},recovery,active?btn('Отозвать доступ',()=>navigate(fresh('revoke',{id:c.id,reason:''})),{kind:'danger'}):null,btn('К списку разрешений',()=>navigate(fresh('access',{tab:'permissions'}),{rootNav:true})))));
};
views.revoke=async r=>{
 const c=await api('/api/consents/'+encodeURIComponent(r.id)),reason=input('reason',{value:r.reason||'',max:300});
 const feedback=h('div',{class:'stack'});reason.addEventListener('input',()=>{r.reason=reason.value;r.dirty=true});
 const submit=btn(r.reissue?'Отозвать и подготовить новое':'Подтвердить отзыв',()=>mutate({button:submit,feedback,work:()=>api('/api/consents/'+c.id+'/revoke',{method:'POST',body:{reason:reason.value.trim()||null}}),success:()=>r.reissue?openReplacement(c,{revokedNow:true}):afterMutation(fresh('permission',{id:c.id,tab:'composition'})),check:'access'}),{kind:'danger',disabled:r.unknown||c.status==='revoked'});
 if(r.unknown)feedback.append(message(UNKNOWN,'error'),btn('Проверить список',()=>checkList('access')));
 const closed=r.reissue&&c.status==='revoked';
 return h('div',{class:'stack narrow-screen'},title(r.reissue?'Перевыпустить доступ':'Отозвать доступ',r.reissue?'Потерянный токен не восстанавливается. Для нового токена необходимо выдать новое разрешение.':'Это действие прекращает дальнейшее чтение контекста по токену.'),card(status(c.effective_status),h('h2',{},c.recipient_name+' · '+roleLabel(c.recipient_role)),h('p',{},c.purpose),small(quantity(c.claims.length,'утверждение','утверждения','утверждений')+' · до '+date(c.expires_at)),closed?message('Прежнее разрешение уже отозвано. Можно подготовить новый черновик.'):field('Причина отзыва (необязательно)',reason),message(r.reissue?'Старый токен перестанет действовать. Затем мы перенесём условия в черновик; до подтверждения новой выдачи доступ будет закрыт.':'Отзыв не удалит уже полученные копии. Условия разрешения и журнал останутся доступны вам.','error','Важно'),r.reissue?small('Ранее сохранённые получателем копии не удаляются. История прежнего разрешения сохранится.'):null,feedback,closed?btn('Подготовить новое разрешение',()=>openReplacement(c,{revokedNow:true}),{kind:'primary'}):submit,btn('Отмена',()=>back())));
};
views.audit=async r=>{
 const consents=await api('/api/consents?status=all');
 const event=select('event_type',[['','Все события'],...Object.entries(events)],r.event||'');const consent=select('consent_id',[['','Все разрешения'],...consents.map(c=>[c.id,c.recipient_name+' · '+c.purpose])],r.consent||'');const offset=r.offset||0;
 const params=new URLSearchParams({limit:'50',offset:String(offset)});if(event.value)params.set('event_type',event.value);if(consent.value)params.set('consent_id',consent.value);
 const data=await api('/api/audit?'+params);
 function change(){r.event=event.value;r.consent=consent.value;r.offset=0;refresh()}
 event.addEventListener('change',change);consent.addEventListener('change',change);
 return stack(title('История доступа','События всех ваших разрешений. Можно отфильтровать по конкретному разрешению.'),h('div',{class:'actions'},field('События',event),field('Разрешения',consent)),h('h2',{},quantity(data.length,'событие','события','событий')+(offset?' · с '+(offset+1):'')),data.length?data.map(e=>auditCard(e,consents)):message('Нет событий по выбранным условиям.'),actions(offset?btn('Предыдущие',()=>{r.offset=Math.max(0,offset-50);refresh()}):null,data.length===50?btn('Следующие',()=>{r.offset=offset+50;refresh()}):null));
};
window.addEventListener('pagehide',clearAll);
window.addEventListener('pageshow',e=>{if(e.persisted){clearAll();login()}});
login();

