import {h,btn,card,stack,actions,segment,field,input,title,header,notice,workspace,muted,small,meta,message,loading,record,roleLabel,date,CATEGORIES,DENIAL,quantity} from './js/ui.js';
import {request,errorText} from './js/api.js';
const root=document.querySelector('#app');
let token=null,controller=null,epoch=0,projection=null,mode='list';
function mount(main,detail=false){root.replaceChildren(header({context:'Просмотр специалиста'}),notice(),main);if(detail){const heading=main.querySelector('h1')||main;heading.tabIndex=-1;heading.focus({preventScroll:true})}}
function clear(){epoch++;controller?.abort();controller=null;token=null;projection=null;mode='list';root.replaceChildren()}
function close(){clear();entry();document.querySelector('input')?.focus()}
function entry(error=''){
 const secret=input('token',{type:'password',required:true,autocomplete:'off',cls:'secret'});
 secret.setAttribute('spellcheck','false');
 const form=h('form',{class:'card auth-card',on:{submit:e=>{e.preventDefault();if(!secret.value.trim())return;token=secret.value.trim();secret.value='';read()}}},
 title('Предоставленный контекст','Введите токен, полученный от владельца контекста.'),
 error?message(error,'error'):null,field('Токен доступа',secret),btn('Открыть контекст',null,{type:'submit',kind:'primary'}),small('Регистрация в ORTA не требуется. Не передавайте токен другим людям.'));
 const main=workspace(form);main.classList.add('auth-workspace','recipient-entry');mount(main);
}
async function read(){
 if(!token)return close();
 controller?.abort();controller=new AbortController();const current=++epoch;projection=null;
 mount(workspace(title('Предоставленный контекст'),loading('Получаем контекст…'),btn('Завершить просмотр',close,{full:true})),true);
 try{
  const data=await request('/api/projection',{token,signal:controller.signal});
  if(current!==epoch)return;
  if(data.status!=='ok'||!data.consent||!Array.isArray(data.records)||!Array.isArray(data.boundaries)){
   clear();entry('Не удалось подтвердить доступ. Введите токен снова.');return;
  }
  projection=data;showProjection();
 }catch(e){
  if(current!==epoch)return;
  if(DENIAL[e.code]||e.status===401||e.status===403){clear();entry(DENIAL[e.code]||'Доступ недоступен.');root.querySelector('input')?.focus();return;}
  // No records are retained after a failed refresh.
  mount(workspace(title('Не удалось получить контекст'),message(errorText(e),'error'),actions(btn('Повторить чтение',read,{kind:'primary'}),btn('Завершить просмотр',close))),true);
 }
}
function showProjection(){
 if(!projection)return;
 const c=projection.consent;const records=projection.records;
 const conditions=card(h('h3',{},'Условия доступа'),meta([['Получатель (как указано)',c.recipient_name+' · '+roleLabel(c.recipient_role)],['Доступ до',date(c.expires_at)]]),small('Доступ может быть отозван владельцем до указанного срока.'));
 let contents;
 if(!records.length)contents=message('Нет доступных утверждений.');
 else if(mode==='list')contents=stack(records.map(r=>record(r)));
 else{
   const groups=new Map();for(const r of records){if(!groups.has(r.category))groups.set(r.category,[]);groups.get(r.category).push(r)}
   contents=stack([...groups.entries()].map(([k,rs])=>stack(h('h3',{},CATEGORIES[k]||k),rs.map(r=>record(r)))));
 }
 const list=stack(h('div',{class:'row spread'},h('h2',{},'Утверждения'),small(quantity(records.length,'запись','записи','записей'))),
 segment([['list','Список'],['category','По категориям']],mode,x=>{mode=x;showProjection();root.querySelector('.segment button[aria-pressed=true]')?.focus({preventScroll:true})}),contents);
 const boundaries=card(h('h3',{},'Границы интерпретации'),projection.boundaries.map(b=>h('p',{class:'boundaries muted'},b)));
 const main=workspace(h('span',{class:'accent'},'Контекст получен'),title(c.purpose),actions(btn('Обновить',read),btn('Завершить просмотр',close)),small('После завершения просмотра для повторного чтения потребуется токен.'),h('div',{class:'recipient-layout'},conditions,list,boundaries));main.classList.add('recipient-workspace');mount(main,true);
}
window.addEventListener('pagehide',clear);
window.addEventListener('pageshow',e=>{if(e.persisted)close()});
entry();

