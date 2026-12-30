// The checkout UUID is a bearer secret. Never put it in a query string or path.
/** @param {string} value */
export function recoveryCode(value){
 const code=value.trim().toLowerCase();
 return /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(code)?code:null;
}
/** @param {string} hash */
export function codeFromHash(hash){return hash.startsWith('#recuperar=')?recoveryCode(hash.slice(11)):null;}
/** @param {string} origin @param {string} token */
export function recoveryLink(origin,token){const code=recoveryCode(token);if(!code)throw new Error('Código inválido.');return `${origin}/#recuperar=${code}`;}
/** @param {string} value @param {typeof fetch} fetcher */
export async function recoverOrder(value,fetcher=fetch){
 const token=recoveryCode(value);if(!token)throw new Error('Código de recuperação inválido.');
 const response=await fetcher('/api/orders/recover',{method:'POST',headers:{'X-Order-Token':token},cache:'no-store',referrerPolicy:'no-referrer'});
 if(!response.ok)throw new Error(response.status===404?'Pedido não encontrado. Confira o código.':'Não foi possível recuperar o pedido. Tente novamente.');
 const order=await response.json();
 if(!order||typeof order.id!=='string'||typeof order.court!=='string'||!Array.isArray(order.ranges)||!['replay','full_hour'].includes(order.mode)||!['combined','individual','both'].includes(order.delivery)||typeof order.status!=='string'||(order.quality!==undefined&&!['original','social'].includes(order.quality)))throw new Error('Resposta inválida do servidor.');
 return {order,entry:{token,court:order.court,body:{mode:order.mode,delivery:order.delivery,ranges:order.ranges,...(order.quality?{quality:order.quality}:{})},id:order.id,lastStatus:order.status}};
}
