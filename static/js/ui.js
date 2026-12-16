export const CATEGORIES={goal:'Цель',value:'Ценность',preference:'Предпочтение',habit:'Привычка',boundary:'Границы',context:'Контекст'};
export const ROLES={psychologist:'Психолог',coach:'Коуч',mentor:'Ментор',other:'Другое'};
export const STATUS={active:'Активно',expired:'Срок истёк',revoked:'Отозвано',archived:'В архиве'};
export const NOTICE='Все данные вымышленные. Не вводите реальные сведения.';
export const DENIAL={invalid_token:'Неверный токен доступа.',permission_revoked:'Владелец отозвал доступ.',permission_expired:'Срок действия доступа истёк.',permission_not_granted:'Доступ не предоставлен.'};
const ICONS=new Set(['arrow-left','chevron-down','copy','refresh-cw','search','check','x','loader-circle','plus','pencil','info','user-round']);
export function h(tag,attrs={},...children){
  const n=document.createElement(tag);
  for(const [k,v] of Object.entries(attrs)){
    if(v===null||v===undefined||v===false)continue;
    if(k==='class')n.className=v;
    else if(k==='on')for(const [event,fn] of Object.entries(v))n.addEventListener(event,fn);
    else if(k==='value')n.value=String(v);
    else if(k==='checked'||k==='disabled'||k==='selected'||k==='required')n[k]=Boolean(v);
    else n.setAttribute(k,v===true?'':String(v));
  }
  function append(v){if(Array.isArray(v))v.forEach(append);else if(v!==undefined&&v!==null&&v!==false)n.append(v instanceof Node?v:document.createTextNode(String(v)));}
  children.forEach(append);return n;
}
export const stack=(...children)=>h('div',{class:'stack'},children);
export const card=(...children)=>h('section',{class:'card'},children);
export const muted=text=>h('p',{class:'muted'},text);
export const small=text=>h('p',{class:'small'},text);
export function icon(name,extra=''){
 if(!ICONS.has(name))throw new Error('Unknown icon');
 const el=h('span',{class:'icon '+extra,'aria-hidden':'true'});
 el.style.setProperty('--icon','url("/static/assets/lucide/'+name+'.svg")');return el;
}
export function btn(label,action,{kind='secondary',disabled=false,iconName,full=false,type='button'}={}){
 return h('button',{class:'btn '+kind+(full?' full':''),type,disabled,on:action?{click:action}:null},iconName?icon(iconName):null,label);
}
export function actions(...children){return h('div',{class:'actions'},children)}
export function segment(items,active,change){
 return h('div',{class:'segment'},items.map(([key,label])=>h('button',{type:'button','aria-pressed':String(active===key),on:{click:()=>change(key)}},label)));
}
let fieldCounter=0;
export function field(label,control,hint){
 const id=control.id||'field-'+(++fieldCounter);
 control.id=id;
 if(hint){control.setAttribute('aria-describedby',id+'-hint')}
 return h('div',{class:'field'},h('label',{for:id},label),control,hint?h('small',{id:id+'-hint'},hint):null);
}
export function input(name,{type='text',value='',max,required=false,placeholder,autocomplete,cls}={}){
 return h('input',{name,type,value,maxlength:max,required,placeholder,autocomplete,class:cls});
}
export function select(name,options,value){
 const s=h('select',{name},options.map(([v,l])=>h('option',{value:v},l)));s.value=value;return s;
}
export function title(name,desc){return h('div',{class:'heading'},h('h1',{},name),desc?muted(desc):null)}
export function status(value){return h('span',{class:'status '+(Object.hasOwn(STATUS,value)?value:'' )},STATUS[value]||'Неизвестный статус')}
export function message(text,kind='',heading){return h('div',{class:'message '+kind,role:kind==='error'?'alert':'status'},heading?h('strong',{},heading):null,h('p',{},text))}
export function loading(text='Загрузка…'){return h('div',{class:'loading-state',role:'status'},icon('loader-circle','loading'),text)}
export function meta(items){return h('dl',{},items.map(([label,v])=>h('div',{class:'meta'},h('dt',{},label),h('dd',{},v??'—'))))}
export function date(value){
 if(!value)return '—';
 const d=new Date(value);if(Number.isNaN(d.valueOf()))return '—';
 return new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',timeZoneName:'short'}).format(d);
}
export function timeLocal(value){const d=new Date(value);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)}
export function record(c,{revision=false,open}={}){
 return h('article',{class:'card record'},h('span',{class:'accent small'},(CATEGORIES[c.category]||c.category)+(revision?' · Редакция '+c.revision:'')),h('p',{class:'claim-text'},c.text),open?btn('Открыть',open):null);
}
export function header({detail,context,back,user,profile}={}){
 return h('header',{class:'header'+(detail?' detail':'')},h('div',{class:'header-left'},h('span',{class:'brand'},'ORTA'),detail?h('button',{class:'icon-button',type:'button','aria-label':'Назад',on:{click:back}},icon('arrow-left','back')):null,detail?h('span',{class:'header-title'},detail):null),
 user?h('button',{class:'profile-trigger',type:'button','aria-label':'Профиль '+user.display_name,'aria-haspopup':'dialog',on:{click:profile}},h('span',{class:'profile-name'},user.display_name),h('span',{class:'avatar','aria-hidden':'true'},Array.from(user.display_name||'?')[0]?.toUpperCase()||'?')):h('span',{class:'header-context'},context||'Context Gateway'));
}
export const notice=()=>h('div',{class:'notice'},NOTICE);
export function workspace(...children){return h('main',{class:'workspace',id:'workspace',tabindex:'-1'},children)}
export function modal({title:text,body,confirm='Подтвердить',cancel='Отмена',danger=false,profile=false,action,extra}){
 const focused=document.activeElement;
 const previous=focused?.closest('dialog')?document.querySelector('.profile-trigger'):focused;
 const dialogId='dialog-title-'+(++fieldCounter);
 const d=h('dialog',{class:profile?'profile-dialog':'','aria-labelledby':dialogId});
 const close=()=>d.close();
 const cancelBtn=btn(cancel,close);
 cancelBtn.autofocus=true;
 const confirmBtn=btn(confirm,()=>{close();action?.()},{kind:danger?'danger':'primary'});
 d.append(stack(h('h2',{id:dialogId},text),body,extra,actions(cancelBtn,confirmBtn)));
 d.addEventListener('close',()=>{d.remove();if(previous?.isConnected&&!document.querySelector('dialog[open]'))previous.focus()},{once:true});
 document.body.append(d);d.showModal();cancelBtn.focus();return d;
}
export function showError(where,text){where.replaceChildren(message(text,'error'));where.querySelector('[role=alert]')?.scrollIntoView({block:'nearest'})}
export function busyButton(button,busy,label){button.disabled=busy;button.replaceChildren(...(busy?[icon('loader-circle','loading'),'Подождите…']:[label]));}
export function roleLabel(role){return ROLES[role]||role}


export function quantity(n,one,few,many){const v=Math.abs(n)%100;return n+' '+(v>=11&&v<=14?many:v%10===1?one:v%10>=2&&v%10<=4?few:many)}
