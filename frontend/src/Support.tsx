/** The site's own service comes first; the Instagram profile complements it. */
export default function Support({href,order}:{href:string|null;order?:string}){
 return <p className="support">Dúvida, problema ou cancelamento? <a href={order?`/atendimento#pedido=${order}`:'/atendimento'} target="_blank">Abra o Atendimento.</a>{href&&<> <Instagram href={href}/></>}</p>;
}
export function Instagram({href}:{href:string}){return <a href={href} target="_blank" rel="noopener noreferrer">Fale conosco pelo Instagram.</a>;}
