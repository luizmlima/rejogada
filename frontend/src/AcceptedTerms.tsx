export type Acceptance={terms:string;terms_version:string;privacy:string;privacy_version:string;accepted_at:string};
const moment=(value:string)=>new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',dateStyle:'short',timeStyle:'short'}).format(new Date(value));
/** The very text accepted in this purchase, to read or keep, even after a newer version. */
export default function AcceptedTerms({acceptance:a}:{acceptance:Acceptance}){
 return <div className="acceptedTerms"><p>Termos aceitos em {moment(a.accepted_at)}, versão {a.terms_version}.</p>
  <a href={`/termos/${a.terms}`} target="_blank">Ler termos</a><a href={`/termos/${a.terms}?salvar=1`} download>Salvar termos</a><a href={`/privacidade/${a.privacy}`} target="_blank">Ler privacidade</a></div>;
}
