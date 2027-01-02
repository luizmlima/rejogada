/** Requests to the arena: registered by the server, answered by a person, read with the protocol. */
export const SUPPORT_KEY='arena-replay.support.v1';
/** @typedef {{protocol:string,kind:string,order_id:string|null,message:string,created_at:string,answer:string|null,answered_at:string|null}} Ticket */
export const kinds=[['duvida','Dúvida'],['reclamacao','Problema ou reclamação'],['cancelamento','Cancelamento ou desistência'],['privacidade','Meus dados e minha imagem']];
/** @param {Storage|null} storage @returns {string[]} */
export function savedProtocols(storage){
 try{const list=JSON.parse(storage?.getItem(SUPPORT_KEY)??'[]');return Array.isArray(list)?list.filter(p=>typeof p==='string'&&p.length<=20).slice(0,20):[];}catch{return [];}
}
/** @param {Storage|null} storage @param {string} protocol */
export function saveProtocol(storage,protocol){
 const list=[protocol,...savedProtocols(storage).filter(p=>p!==protocol)].slice(0,20);
 try{storage?.setItem(SUPPORT_KEY,JSON.stringify(list));return !!storage;}catch{return false;}
}
/** @param {string} hash */
export function orderFromHash(hash){return /^#pedido=([0-9a-f-]{36})$/.exec(hash)?.[1]??'';}
const reasons={404:'Protocolo não encontrado. Confira os caracteres.',422:'Confira a mensagem e tente novamente.',429:'Muitas solicitações seguidas. Aguarde um pouco e tente novamente.'};
/** @param {string} path @param {unknown} body @param {Record<string,string>} headers @param {typeof fetch} fetcher @returns {Promise<Ticket>} */
async function send(path,body,headers,fetcher){
 let response;
 try{response=await fetcher(path,{method:'POST',headers:{'Content-Type':'application/json',...headers},body:JSON.stringify(body),cache:'no-store'});}
 catch{throw new Error('Não foi possível conectar. Verifique sua internet e tente novamente.');}
 if(!response.ok)throw new Error(reasons[response.status]??'Não foi possível concluir agora. Tente novamente em instantes.');
 return response.json();
}
/** Repeating with the same key never opens a second request.
 * @param {{key:string,kind:string,message:string}} request @param {{id:string,token:string}|null} order @param {typeof fetch} fetcher */
export const openTicket=(request,order=null,fetcher=fetch)=>send('/api/support',{...request,...(order?{order_id:order.id}:{})},order?{'X-Order-Token':order.token}:{},fetcher);
/** @param {string} protocol @param {typeof fetch} fetcher */
export const readTicket=(protocol,fetcher=fetch)=>send('/api/support/status',{protocol:protocol.trim()},{},fetcher);
