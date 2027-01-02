/** Customer service happens in the direct messages of the official profile. */
export default function Support({href}:{href:string|null}){
 return href?<p className="support">Precisa de ajuda? <a href={href} target="_blank" rel="noopener noreferrer">Fale conosco pelo Instagram.</a></p>:null;
}
