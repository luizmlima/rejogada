// The address is never confirmed by a message before the payment, so a slip in a common
// provider's name is pointed out. It is only a suggestion: nothing is changed or blocked.
const COMMON=['gmail.com','hotmail.com','outlook.com','yahoo.com.br','yahoo.com','icloud.com','live.com','uol.com.br','bol.com.br','terra.com.br'];
// Real ones that look like a slip of another.
const REAL=new Set([...COMMON,'ymail.com','mail.com','gmx.com','gmx.net','me.com','msn.com','aol.com','ig.com.br','globo.com','globomail.com','hotmail.com.br','outlook.com.br','live.com.pt','hotmail.co.uk','email.com','proton.me']);
const WRONG=new Map([['gmail.com.br','gmail.com'],['gmail','gmail.com'],['hotmail','hotmail.com'],['outlook','outlook.com'],['icloud','icloud.com'],['icloud.com.br','icloud.com']]);
/** Letters changed, missing, extra or swapped. @param {string} a @param {string} b */
function distance(a,b){
 const d=Array.from({length:a.length+1},(_,i)=>Array.from({length:b.length+1},(_,j)=>i?j?0:i:j));
 for(let i=1;i<=a.length;i++)for(let j=1;j<=b.length;j++){
  d[i][j]=Math.min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+(a[i-1]===b[j-1]?0:1));
  if(i>1&&j>1&&a[i-1]===b[j-2]&&a[i-2]===b[j-1])d[i][j]=Math.min(d[i][j],d[i-2][j-2]+1);
 }
 return d[a.length][b.length];
}
/** The address probably meant, or an empty string. @param {string} email */
export function emailHint(email){
 const [user,domain,...rest]=email.trim().split('@'),typed=domain?.toLowerCase();
 if(!user||!typed||rest.length||/\s/.test(typed)||typed.length>30||REAL.has(typed))return '';
 const meant=WRONG.get(typed)??COMMON.map(name=>({name,d:distance(typed,name)})).filter(x=>x.d<=(x.name.length>8&&x.name[0]===typed[0]?2:1)).sort((a,b)=>a.d-b.d)[0]?.name;
 return meant?`${user}@${meant}`:'';
}
