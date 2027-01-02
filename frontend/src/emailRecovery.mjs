// Opens purchases with the e-mail of the payment. The session is an HttpOnly cookie that
// this page never sees; only the public half of the pending code is kept, for this tab.
import {requestFiles} from './checkout.mjs';
export const PENDING_KEY='arena-replay.recovery.v1';
export const EMPTY='Não encontramos compras disponíveis para este e-mail. Os vídeos ficam disponíveis por 2 horas após estarem prontos.';
export const SEND_FAILED='Não foi possível enviar o código agora. Tente novamente.';
const OFFLINE='Não foi possível conectar. Verifique sua internet e tente novamente.';
const CHALLENGE=/^[A-Za-z0-9_-]{20,60}$/;

/** @typedef {{challenge:string,until:number,again:number}} Pending */
/** The phone may discard this tab while the customer reads the e-mail.
 * @param {Storage|null} storage @param {number} now @returns {Pending|'open'|null} */
export function readPending(storage,now=Date.now()){
 try{
  const value=JSON.parse(storage?.getItem(PENDING_KEY)??'null');
  if(value==='open')return 'open';
  return value&&CHALLENGE.test(value.challenge)&&value.until>now&&Number.isFinite(value.again)?{challenge:value.challenge,until:value.until,again:value.again}:null;
 }catch{return null;}
}
/** @param {Storage|null} storage @param {Pending|'open'|null} value */
export function savePending(storage,value){
 try{if(value)storage?.setItem(PENDING_KEY,JSON.stringify(value));else storage?.removeItem(PENDING_KEY);}catch{/* storage blocked: only a reload is lost */}
}
/** @param {string} value */
export function onlyDigits(value){return value.replace(/\D/g,'').slice(0,6);}

class RecoveryError extends Error{/** @param {string} message @param {number} wait */constructor(message,wait=0){super(message);this.wait=wait;}}
/** @param {typeof fetch} fetcher @param {string} path @param {unknown} [body] @param {AbortSignal} [signal] */
async function ask(fetcher,path,body,signal){
 try{return await fetcher('/api/recovery/'+path,{cache:'no-store',signal,...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});}
 catch(e){if(signal?.aborted)throw e;throw new RecoveryError(OFFLINE);}
}
/** @param {string} email @param {typeof fetch} fetcher @param {number} now @returns {Promise<Pending>} */
export async function requestCode(email,fetcher=fetch,now=Date.now()){
 const response=await ask(fetcher,'code',{email:email.trim()});
 if(response.status===429){
  const wait=Number(response.headers.get('Retry-After'))||60;
  throw new RecoveryError(wait>60?'Muitos pedidos de código. Tente novamente mais tarde.':'Aguarde um instante para pedir outro código.',wait);
 }
 if(response.status===422)throw new RecoveryError('Informe um e-mail válido.');
 if(!response.ok)throw new RecoveryError(SEND_FAILED);
 const data=await response.json();
 if(!CHALLENGE.test(data?.challenge)||!(data.expires_in>0)||!(data.retry_after>=0))throw new RecoveryError(SEND_FAILED);
 return {challenge:data.challenge,until:now+data.expires_in*1000,again:now+data.retry_after*1000};
}
/** Whether the message could not leave. Unknown counts as no. @param {string} challenge @param {typeof fetch} fetcher */
export async function codeFailed(challenge,fetcher=fetch){
 try{const response=await ask(fetcher,'code/'+encodeURIComponent(challenge));return response.ok&&(await response.json()).failed===true;}catch{return false;}
}
/** @param {any} value */
function orders(value){
 if(!Array.isArray(value)||value.some(o=>!o||typeof o.id!=='string'||typeof o.court!=='string'||typeof o.status!=='string'||!Array.isArray(o.ranges)))throw new RecoveryError('Resposta inválida do servidor.');
 return value;
}
/** @param {string} challenge @param {string} code @param {typeof fetch} fetcher */
export async function confirmCode(challenge,code,fetcher=fetch){
 const response=await ask(fetcher,'verify',{challenge,code});
 if(response.status===429)throw new RecoveryError('Muitas tentativas. Peça um novo código.');
 if(response.status===400||response.status===422)throw new RecoveryError('Código incorreto ou vencido.');
 if(!response.ok)throw new RecoveryError('Não foi possível confirmar o código. Tente novamente.');
 return orders(await response.json());
}
/** null when the session ended. @param {AbortSignal} [signal] @param {typeof fetch} fetcher */
export async function recoveredOrders(signal,fetcher=fetch){
 const response=await ask(fetcher,'orders',undefined,signal);
 if(response.status===401||response.status===404)return null;
 if(!response.ok)throw new RecoveryError('Não foi possível consultar suas compras. Tente novamente.');
 return orders(await response.json());
}
/** Files of one recovered order, read by the same checks as any other.
 * @param {string} id @param {AbortSignal} [signal] @param {typeof fetch} [fetcher] */
export function recoveredFiles(id,signal,fetcher=fetch){
 return requestFiles({id},()=>fetcher(`/api/recovery/orders/${encodeURIComponent(id)}/files`,{cache:'no-store',signal}));
}
/** Ends the session on the server too. @param {typeof fetch} fetcher */
export async function closeRecovery(fetcher=fetch){try{await ask(fetcher,'close',{});}catch{/* it also ends alone within the hour */}}
