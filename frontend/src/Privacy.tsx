import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import {Icon} from './icons';
import type {Site} from './site.mjs';

/** What is kept, for how long and who else sees it. Must say only what the system does. */
export default function Privacy({site}:{site:Site}){
 const [open,setOpen]=useState(false),dialog=useRef<HTMLDialogElement>(null),opener=useRef<HTMLButtonElement>(null);
 const close=()=>setOpen(false);
 useEffect(()=>{if(!open)return;const el=dialog.current!,back=opener.current;el.showModal();return()=>{el.close();back?.focus();};},[open]);
 return <><button type="button" className="quiet privacyLink" ref={opener} onClick={()=>setOpen(true)}>Privacidade</button>
  {/* Outside the purchase column, whose styles and animation are not its own. */}
  {open&&createPortal(<dialog ref={dialog} className="tutorial privacy" aria-labelledby="privacy-title" onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===dialog.current)close();}}>
   <div className="stage tutorialBody"><div className="tutorialHead"><h2 id="privacy-title">Privacidade</h2><button type="button" className="iconButton" aria-label="Fechar privacidade" onClick={close}><Icon name="close"/></button></div>
    <div className="privacyText">
     {site.controller&&<><h3>Responsável</h3><p>{site.controller}</p></>}
     <h3>Gravações</h3><p>As quadras são filmadas. As gravações ficam 48 horas no site e são apagadas em 7 dias. O vídeo comprado fica disponível por 2 horas.</p>
     <h3>Seu e-mail</h3><p>Vai para o Mercado Pago gerar o Pix. Aqui guardamos só um resumo codificado, que não mostra o endereço e é apagado depois que a compra vence, em até 30 dias.{site.recovery&&' Se você pedir um código, o endereço passa também pelo nosso serviço de envio de e-mails, que pode ficar fora do Brasil.'} Não enviamos propaganda.</p>
     <h3>Sua compra</h3><p>Data, trecho, valor e situação ficam registrados para controle financeiro.</p>
     <h3>Este aparelho</h3><p>O navegador guarda suas compras e preferências. O site não usa anúncios nem rastreamento.</p>
     <h3>Seus direitos</h3><p>Você pode pedir acesso, correção ou exclusão dos seus dados{site.instagram?<> <a href={site.instagram} target="_blank" rel="noopener noreferrer">pelo Instagram</a></>:' à administração da arena'}.</p>
    </div></div></dialog>,document.body)}</>;
}
