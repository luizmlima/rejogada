import {pixBlock,type PaymentConfig} from './checkout.mjs';

type Props={payment:PaymentConfig;cents:number;email:string;onEmail:(value:string)=>void;disabled?:boolean};
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
/** E-mail required by the provider, plus the reason a real Pix is blocked. */
export default function PixFields({payment,cents,email,onEmail,disabled}:Props){
 const block=pixBlock(payment,cents,email);
 return <><label>E-mail para o pagamento<input type="email" autoComplete="email" maxLength={254} value={email} disabled={disabled} onChange={e=>onEmail(e.target.value)} placeholder="seu@email.com" /></label>
  <small>Utilizado pelo Mercado Pago para gerar a cobrança, sem cadastro na Rejogada.</small>
  {block==='suspended'?<small>Novas cobranças temporariamente desativadas.</small>:block==='amount'?<small>Limite de homologação: {money(payment.pix_max_cents)} por pedido.</small>:null}</>;
}
