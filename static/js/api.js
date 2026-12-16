// No session persistence, implicit auth, request retries, or logs.
export class ApiError extends Error{
 constructor(status,code,fields=[]){super(code);this.status=status;this.code=code;this.fields=fields}
}
export async function request(path,{method='GET',token,body,signal,timeout=20000}={}){
 if(!path.startsWith('/api/')||path.startsWith('//'))throw new Error('Invalid API path');
 const controller=new AbortController();
 const abort=()=>controller.abort();
 if(signal?.aborted)abort();else signal?.addEventListener('abort',abort,{once:true});
 const timer=setTimeout(abort,timeout);
 try{
  const headers={Accept:'application/json'};
  if(token)headers.Authorization='Bearer '+token;
  if(body!==undefined)headers['Content-Type']='application/json';
  const response=await fetch(path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),signal:controller.signal,cache:'no-store',credentials:'omit',redirect:'error'});
  let data;try{data=await response.json()}catch{throw new ApiError(response.ok?0:response.status,'bad_response')}
  if(!response.ok)throw new ApiError(response.status,data?.error?.code||data?.status||'http_error',data?.error?.details?.fields||[]);
  return data;
 }catch(e){if(e instanceof ApiError)throw e;throw new ApiError(0,'network_error')}
 finally{clearTimeout(timer);signal?.removeEventListener('abort',abort)}
}
export const isUncertain=e=>e.status===0||e.status>=500;
export const UNKNOWN='Не удалось подтвердить сохранение данных. Введённая информация сохранена в форме. Проверьте состояние записи перед повторной отправкой.';
export function errorText(e){
 const m={invalid_credentials:'Неверный e-mail или пароль.',unauthorized:'Сессия истекла. Войдите снова.',validation_error:'Проверьте заполненные поля.',claim_revision_mismatch:'Редакция утверждения изменилась. Проверьте актуальный состав.',claim_in_active_consent:'Утверждение входит в действующее разрешение. Изменение недоступно.',claim_archived:'Архивное утверждение нельзя изменить.',already_archived:'Утверждение уже в архиве.',claim_not_found:'Утверждение не найдено.',consent_not_found:'Разрешение не найдено.',already_revoked:'Разрешение уже отозвано.'};
 return m[e.code]||(e.status===0?'Не удалось связаться с сервером. Проверьте подключение и повторите попытку.':'Не удалось выполнить запрос. Повторите позже.');
}
export function session(){
 let jwt=null,user=null,generation=0,controller=new AbortController();
 return {
  get user(){return user},
  get generation(){return generation},
  start(data){this.clear();jwt=data.token;user=data.user},
  clear(){jwt=null;user=null;generation++;controller.abort();controller=new AbortController()},
  async api(path,opts={}){if(!jwt)throw new ApiError(401,'unauthorized');return request(path,{...opts,token:jwt,signal:controller.signal})}
 };
}
