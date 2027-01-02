import EmailField from './EmailField';
import Privacy from './Privacy';
import type {Site} from './site.mjs';
import {payBlock,type PaymentConfig} from './checkout.mjs';

type Props={payment:PaymentConfig;site:Site;cents:number;email:string;onEmail:(value:string)=>void;disabled?:boolean};
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
/** One address for the charge and for finding the purchase, plus why a real Pix is blocked. */
export default function PixFields({payment,site,cents,email,onEmail,disabled}:Props){
 const block=payBlock(payment,cents,email);
 return <><EmailField label="E-mail para o pagamento" value={email} onChange={onEmail} disabled={disabled}/>
  <small>{site.recovery?'Para gerar o Pix no Mercado Pago e recuperar sua compra em outro aparelho. Sem cadastro.':'Utilizado pelo Mercado Pago para gerar a cobrança, sem cadastro na Rejogada.'} <Privacy site={site}/></small>
  {block==='suspended'?<small>Novas cobranças temporariamente desativadas.</small>:block==='amount'?<small>Limite de homologação: {money(payment.pix_max_cents)} por pedido.</small>:null}</>;
}
