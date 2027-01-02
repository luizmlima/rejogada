import EmailField from './EmailField';
import type {Site} from './site.mjs';
import {payBlock,type PaymentConfig} from './checkout.mjs';

type Props={payment:PaymentConfig;site:Site;cents:number;email:string;agreed:boolean;onEmail:(value:string)=>void;onAgree:(value:boolean)=>void;disabled?:boolean};
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
/** One address for the charge and for finding the purchase, the acceptance, and why a real Pix is blocked. */
export default function PixFields({payment,site,cents,email,agreed,onEmail,onAgree,disabled}:Props){
 const block=payBlock(payment,cents,email,agreed);
 return <>{!payment.pix_sandbox&&<><EmailField label="E-mail para o pagamento" value={email} onChange={onEmail} disabled={disabled}/>
  <small>{site.recovery?'Para gerar o Pix no Mercado Pago e recuperar sua compra em outro aparelho. Sem cadastro.':'Utilizado pelo Mercado Pago para gerar a cobrança, sem cadastro na Rejogada.'}</small></>}
  {payment.documents&&<label className="terms"><input type="checkbox" checked={agreed} disabled={disabled} onChange={e=>onAgree(e.target.checked)}/>
   {/* In another tab, so that the purchase stays as it is. */}
   <span>Aceito os <a href="/termos" target="_blank">Termos de Uso e Compra</a> e li a <a href="/privacidade" target="_blank">Política de Privacidade</a>.</span></label>}
  {block==='suspended'?<small>Novas cobranças temporariamente desativadas.</small>:block==='amount'?<small>Limite de homologação: {money(payment.pix_max_cents)} por pedido.</small>:null}</>;
}
