'use strict';
const $=id=>document.getElementById(id);
const ZONE='America/Fortaleza';
const brl=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'});
const brlShort=new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL',maximumFractionDigits:0});
const number=new Intl.NumberFormat('pt-BR',{maximumFractionDigits:1});
const money=cents=>brl.format((cents??0)/100);
const gb=n=>Number.isFinite(n)&&n>=0?`${number.format(n/1e9)} GB`:'Indisponível';
const size=n=>n>=1e9?gb(n):`${number.format((n??0)/1e6)} MB`;
const fmt=v=>v?new Date(v).toLocaleString('pt-BR',{timeZone:ZONE}):'Não registrado';
const court=v=>`Quadra ${v.slice(-2)}`;
const plural=(n,one,many)=>`${number.format(n)} ${n===1?one:many}`;
const share=(part,total)=>total>0?Math.max(0,Math.min(100,100*part/total)):null;
const level=(percent,warning=80,danger=90)=>percent===null?'neutral':percent>=danger?'danger':percent>=warning?'warning':'good';
// Dates arrive as local calendar days; noon avoids any time zone shift.
const day=(v,options)=>new Date(`${v}T12:00:00`).toLocaleDateString('pt-BR',options);
const statuses={pending_payment:'Aguardando pagamento',paid:'Na fila',processing:'Processando',ready:'Disponível',failed:'Falha no processamento',expired:'Expirado'};
const tones={pending_payment:'neutral',paid:'warning',processing:'warning',ready:'good',failed:'danger',expired:'neutral'};
const deliveries={combined:'Compilado',individual:'Individual',both:'Ambos'};
const cameraLabels={recording:'Gravando',connecting:'Conectando',reconnecting:'Reconectando',stalled:'Falha na gravação',outside_window:'Fora do horário',storage_busy:'Manutenção em andamento',offline:'Gravador offline'};
const sources={unknown:'origem não identificada',simulated:'simulado',pix_sandbox:'Pix de teste',pix_live:'Pix real'};
// What is happening, and what the operator can safely do about it.
const attentionText={queued:['Reembolso na fila','O sistema solicitará o reembolso automaticamente.'],submitted:['Reembolso solicitado','Aguardando confirmação do Mercado Pago.'],review:['Reembolso exige revisão','Confira o pedido no Mercado Pago. Se não houver reembolso, faça-o por lá: a confirmação será reconhecida automaticamente.'],none:['Falha sem reembolso iniciado','Confira se houve pagamento antes de resolver com o cliente.'],unverified:['Pagamento em conciliação','Consulte a cobrança no Mercado Pago. Não crie outra cobrança.'],unbound:['Cobrança com resultado incerto','A criação não foi confirmada e o sistema segue procurando. Abra o pedido e use “Consultar pagamento”.'],
 analysis:['Pagamento em análise','O Mercado Pago ainda não concluiu. O sistema consulta sozinho.'],missing:['Cobrança não localizada','O Mercado Pago não encontrou esta cobrança. Confira na conta do Mercado Pago.'],
 disputed:['Pagamento contestado','O cliente ou o banco contestou o pagamento. Responda pela conta do Mercado Pago.'],partial:['Reembolso parcial','Parte do valor foi devolvida. Confira na conta do Mercado Pago e combine a solução com o cliente.'],
 money:['Valor recebido sem confirmação','Há dinheiro nesta cobrança, mas ela não está aprovada. Confira na conta do Mercado Pago.']};
// [text, tone]. A badge only where the payment itself needs to be told apart.
const paymentLabels={refused:['Pagamento recusado','danger'],closed:['Pix vencido ou cancelado','neutral'],not_created:['Cobrança não criada','neutral'],analysis:['Pagamento em análise','warning'],reconcile:['Pendente de conciliação','warning'],refunding:['Reembolso em andamento','warning'],refunded:['Reembolsado','good'],partial:['Reembolso parcial','warning'],disputed:['Pagamento contestado','danger'],money:['Valor recebido sem confirmação','danger']};
const refusalReasons={high_risk:'recusado pela análise de segurança',rejected_by_issuer:'recusado pelo banco do cliente',processing_error:'erro no processamento',insufficient_amount:'saldo insuficiente',amount_limit_exceeded:'limite do cliente excedido',max_attempts_exceeded:'muitas tentativas'};
const checkResults={pending:'O cliente ainda não pagou. O pedido continua aguardando.',expired:'A cobrança venceu ou foi cancelada sem pagamento. O pedido está encerrado.',refused:'O pagamento foi recusado e nada foi recebido. O pedido está encerrado.',refunded:'O valor foi devolvido integralmente ao cliente.',
 analysis:'O Mercado Pago ainda está analisando ou processando. O pedido continua protegido.',unknown:'O Mercado Pago informou uma situação sem regra automática. Nada foi alterado; confira na conta do Mercado Pago.',
 disputed:'O pagamento está contestado. Responda pela conta do Mercado Pago.',partial:'Há um reembolso parcial. Confira na conta do Mercado Pago.',money:'Há valor recebido, mas a cobrança não está aprovada. Nada foi alterado; confira na conta do Mercado Pago.',
 not_found:'Nenhuma cobrança foi localizada para este pedido. Ele continua protegido até a confirmação.',not_created:'Confirmado: a cobrança não chegou a ser criada. Nada foi cobrado e o pedido foi encerrado.',ambiguous:'A busca não permitiu identificar uma única cobrança. Nada foi alterado; confira na conta do Mercado Pago.',
 creating:'A cobrança ainda está sendo criada. Consulte novamente em instantes.',missing:'O Mercado Pago não encontrou esta cobrança. Nada foi alterado.',unverified:'A resposta não confere com este pedido. Por segurança, nada foi alterado.',
 auth:'O Mercado Pago não aceitou a credencial do site. Nada foi alterado. Verifique a credencial no servidor.',limited:'O Mercado Pago pediu uma pausa nas consultas. O sistema tentará de novo sozinho.',unavailable:'O Mercado Pago não respondeu. Nada foi alterado; o sistema tentará de novo sozinho.'};
const checkResult=d=>d.payment.answer==='approved'?(d.status==='failed'?'O pagamento continua aprovado. O reembolso ainda não aparece no Mercado Pago.':'O pagamento está aprovado.'):checkResults[d.payment.answer]||'A consulta não pôde ser concluída. Nada foi alterado.';
const providerAlerts={auth:['O Mercado Pago não está aceitando a credencial do site ou bloqueou a conta. Novos pagamentos e conciliações estão parados. Verifique a conta e a credencial no servidor.','danger'],limited:['Muitas consultas: o Mercado Pago pediu uma pausa. O sistema retomará sozinho.','warning'],unavailable:['O Mercado Pago não está respondendo. Os pedidos continuam protegidos e as consultas serão retomadas sozinhas.','warning']};
const eventLabels={admin_requeue:'Reprocessamento administrativo',refund_queued:'Reembolso enfileirado',refund_submitted:'Reembolso solicitado',refund_postponed:'Reembolso não aceito agora; nova tentativa programada',refund_confirmed:'Reembolso confirmado',refund_simulated:'Reembolso simulado',refund_review:'Reembolso exige revisão',
 admin_payment_check:'Consulta de pagamento solicitada pelo administrador',payment_refused:'Pagamento recusado, pedido encerrado',payment_expired:'Pix vencido ou cancelado, pedido encerrado',payment_returned:'Valor já devolvido, pedido encerrado',payment_not_created:'Cobrança não criada, pedido encerrado',payment_late_approved:'Pagamento aprovado depois do encerramento, pedido retomado',payment_reopened:'Movimentação depois do encerramento, pedido protegido novamente',payment_disputed:'Contestação identificada',payment_partial:'Reembolso parcial identificado',payment_money:'Valor recebido sem confirmação'};
const checkEvents={approved:'aprovado',pending:'aguardando pagamento',expired:'vencido ou cancelado',refused:'recusado',refunded:'reembolsado',analysis:'em análise',disputed:'contestado',partial:'reembolso parcial',not_found:'cobrança não localizada',not_created:'cobrança não criada',auth:'credencial não aceita',limited:'pausa pedida pelo Mercado Pago',unavailable:'sem resposta do Mercado Pago'};
const eventText=e=>eventLabels[e]||(e.startsWith('payment_check_')?`Resultado da consulta: ${checkEvents[e.slice(14)]||'sem conclusão, nada alterado'}`:'Registro do sistema');
const views={navHome:'home',navSales:'salesView',navOrders:'ordersView',navOperation:'operation',navCloud:'cloudView',navSettings:'settingsView'};
const FRESH=60000;
let generation=0, page=1, dirty=false, filters=new URLSearchParams(), active='navHome';
let overviewBusy=false, ordersBusy=false, orderRequest=0, detailRequest=0;
let overview=null, monitoring=null, monitoringAt=0, group='day', mode='live', modeChosen=false;
let sales={}, salesAt={};

function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function tag(node,text,tone='neutral'){node.textContent=text;node.className='tag '+tone;}
function closeDetail(){++detailRequest;$('detailStatus').textContent='';$('detail').hidden=true;$('detailBody').replaceChildren();}

// ---------------------------------------------------------------- charts
const SVG='http://www.w3.org/2000/svg';
function shape(name,attributes,text){const n=document.createElementNS(SVG,name);for(const [k,v] of Object.entries(attributes))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;}
function ceiling(value){const step=10**Math.floor(Math.log10(value));return [1,2,3,4,5,6,8,10].map(n=>n*step).find(n=>n>=value);}
const charts=new Map();
// Columns from one baseline; more than one series is stacked, with a legend.
function columns(id,spec){charts.set(id,spec);draw(id);}
function draw(id){
 const host=$(id),spec=charts.get(id),width=host.clientWidth;
 if(!spec||!width)return;
 const {items,series,axis,value,empty}=spec,totals=items.map(i=>i.values.reduce((a,b)=>a+b,0)),peak=Math.max(...totals);
 if(!peak){host.replaceChildren(el('p',empty,'empty'));return;}
 const height=210,bottom=26,top=8,plot=height-bottom-top,integer=spec.integer?Math.max(peak,3):peak;
 const max=ceiling(spec.integer?3*Math.ceil(integer/3):integer),left=16+7*axis.format(max).length,band=(width-left)/items.length,bar=Math.max(2,Math.min(24,band*.68));
 const y=v=>top+plot*(1-v/max);
 const svg=shape('svg',{viewBox:`0 0 ${width} ${height}`,width,height,role:'img','aria-label':spec.label});
 const lines=spec.integer&&max%3===0?3:2;
 for(let i=0;i<=lines;i++){const v=max*i/lines;svg.append(shape('line',{x1:left,x2:width,y1:y(v),y2:y(v),class:'grid'}),shape('text',{x:left-8,y:y(v)+4,class:'axis','text-anchor':'end'},axis.format(v)));}
 const every=Math.ceil(items.length*52/(width-left)),tip=el('div',undefined,'tooltip');tip.hidden=true;
 // The last label may lean left to stay inside; never print one under it.
 const lean=band<40,free=i=>i===items.length-1||left+band*(i+.5)+22<(lean?width-band/2-34:width-band/2-18);
 items.forEach((item,i)=>{
  const x=left+band*i+(band-bar)/2;let base=0;const last=item.values.findLastIndex(v=>v>0);
  item.values.forEach((v,s)=>{if(!v)return;const from=y(base),to=y(base+v)+(s===last?0:1),h=Math.max(1,from-to-(base?1:0)),r=s===last?Math.min(4,h,bar/2):0,b=to+h;
   svg.append(shape('path',{d:`M${x} ${b}V${to+r}Q${x} ${to} ${x+r} ${to}H${x+bar-r}Q${x+bar} ${to} ${x+bar} ${to+r}V${b}Z`,class:'series-'+series[s].tone}));base+=v;});
  if((items.length-1-i)%every===0&&free(i))svg.append(shape('text',{x:left+band*(i+.5),y:height-7,class:'axis','text-anchor':i===items.length-1&&lean?'end':'middle'},item.label));
  const hit=shape('rect',{x:left+band*i,y:top,width:band,height:plot,class:'hit'});
  hit.addEventListener('pointerenter',()=>{tip.replaceChildren(el('strong',item.title),...item.values.map((v,s)=>el('span',series.length>1?`${series[s].name}: ${value(v)}`:value(v))),...(item.note?[el('span',item.note)]:[]));tip.hidden=false;
   const at=left+band*(i+.5)-tip.offsetWidth/2;tip.style.left=`${Math.max(0,Math.min(width-tip.offsetWidth,at))}px`;tip.style.top=`${Math.max(0,y(totals[i])-tip.offsetHeight-8)}px`;});
  svg.append(hit);
 });
 svg.addEventListener('pointerleave',()=>{tip.hidden=true;});
 const parts=[svg,tip];
 if(series.length>1){const legend=el('ul',undefined,'legend');legend.append(...series.map(s=>{const n=el('li',s.name);n.prepend(el('i',undefined,'swatch series-'+s.tone));return n;}));parts.unshift(legend);}
 const table=el('table'),head=el('tr'),open=host.querySelector('details')?.open;head.append(el('th',spec.column),...series.map(s=>el('th',s.name)));table.append(head,...items.map(item=>{const row=el('tr');row.append(el('th',item.title),...item.values.map(v=>el('td',value(v))));return row;}));
 const details=el('details',undefined,'chart-table');details.open=!!open;details.append(el('summary','Ver em tabela'),table);parts.push(details);
 host.replaceChildren(...parts);
}
let resizing=0;
addEventListener('resize',()=>{cancelAnimationFrame(resizing);resizing=requestAnimationFrame(()=>charts.forEach((_,id)=>draw(id)));});
// One row per category: the name and number are always readable without the bar.
function bars(id,rows){const max=Math.max(1,...rows.map(r=>r.value));$(id).replaceChildren(...rows.map(r=>{const n=el('div',undefined,'bar-row'),track=el('div',undefined,'track'),fill=el('span',undefined,'fill '+(r.tone??''));fill.style.width=`${100*r.value/max}%`;track.append(fill);n.append(el('span',r.name),el('strong',r.text));if(!r.plain)n.append(track);if(r.note)n.append(el('small',r.note));return n;}));}
function meter(name,text,percent,tone,note){const n=el('div',undefined,'meter');n.append(el('span',name),el('strong',text));if(percent!==null){const track=el('div',undefined,'track'),fill=el('span',undefined,'fill '+tone);fill.style.width=`${percent}%`;track.append(fill);n.append(track);}if(note)n.append(el('small',note));return n;}

// ---------------------------------------------------------------- session
function selectView(id){active=id;for(const [nav,view] of Object.entries(views)){$(nav).setAttribute('aria-pressed',String(nav===id));$(view).hidden=nav!==id;}$(id).scrollIntoView({block:'nearest',inline:'center'});if(id==='navOrders'){loadOrders();loadSupport();}else closeDetail();if(overview)void loadView();charts.forEach((_,chart)=>draw(chart));}
function clear(){
 ++generation;++orderRequest;overviewBusy=false;ordersBusy=false;dirty=false;page=1;filters=new URLSearchParams();
 overview=null;monitoring=null;monitoringAt=0;sales={};salesAt={};modeChosen=false;charts.clear();
 for(const id of ['filters','settingsForm'])$(id).reset();$('password').value='';
 $('dashboard').hidden=true;$('logout').hidden=true;$('login').hidden=false;closeDetail();
 // Nothing from the previous session stays in the page.
 for(const n of document.querySelectorAll('#dashboard .value,#dashboard dd[id]'))n.textContent='—';
 $('netFees').textContent='Não disponível';
 for(const id of ['courts','orders','attention','alerts','homeStatus','homeChart','salesChart','courtSales','paymentStates','services','host','cloudMeters','deliveryChart','cacheChart','transfers','allowance','support'])$(id).replaceChildren();
 for(const id of ['updated','window','monitorNotice','total','pending','expired','diskText','diskWarning','maintenance','backup','orderCount','settingsNotice','page','environment','attentionSummary','todayPrevious','weekPrevious','monthPrevious','todayOrdersMonth','monthTicketNote','salesRange','encoder','encoderDetail','cloudState','usageSince','allowanceNote','supportNotice'])$(id).textContent='';
 for(const id of ['supportCount','cameraSummary','attentionCount','diskPercent','cloudTag'])tag($(id),'—');
 $('disk').value=0;$('refresh').disabled=false;$('orders').setAttribute('aria-busy','false');$('prev').disabled=true;$('next').disabled=true;selectView('navHome');
}
async function api(path,options={}){
 const g=generation;let res;
 try{res=await fetch('/api/admin/'+path,{cache:'no-store',credentials:'same-origin',...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});}catch{throw new Error('Não foi possível conectar ao painel. Tente novamente.');}
 if(g!==generation)throw new Error('Consulta cancelada.');
 const data=await res.json();
 if(g!==generation)throw new Error('Consulta cancelada.');
 if(!res.ok){if(res.status===401&&path!=='login'){clear();$('notice').textContent='Sessão expirada. Entre novamente.';}throw new Error(typeof data.detail==='string'?data.detail:'Não foi possível concluir a operação.');}
 return data;
}

// ---------------------------------------------------------------- alerts
function renderEnvironment(value){$('environment').textContent=value==='production'?'Pix real registrado neste banco. Valores de teste aparecem separados dos reais.':value==='test'?'Ambiente de teste · Nenhum valor representa pagamento real.':'Ambiente de pagamento não identificado.';}
function renderAttention(a){
 const items=a?.items??[];
 $('attentionSummary').textContent=!a?'Pendências indisponíveis.':!a.total?'':`${plural(a.total,'pendência','pendências')} de pagamento, ${number.format(a.action_required)} exigindo ação.`+(a.total>items.length?` Exibindo ${items.length}.`:'');
 $('attention').replaceChildren(...items.map(item=>{
  const n=el('article',undefined,'order'),top=el('div',undefined,'order-top'),[title,help]=attentionText[item.outcome]??attentionText[item.state]??['Situação não identificada','Confira o pedido.'];
  top.append(el('strong',court(item.court)),el('strong',money(item.price_cents)));
  const button=el('button','Ver pedido');button.type='button';button.addEventListener('click',()=>{selectView('navOrders');showDetail(item.id);});
  n.append(top,el('p',title,'tag '+(item.action_required?'danger':'warning')),el('p',`${sources[item.payment_source]??sources.unknown} · desde ${fmt(item.since)}${item.checked_at?` · consultado em ${fmt(item.checked_at)}`:''}`),el('p',help,'muted'),button);return n;}));
}
// Same rule as `df`: space reserved by the system is not free for recordings.
const diskPercent=d=>share(d.disk.used_bytes,d.disk.used_bytes+d.disk.free_bytes);
const memoryPercent=h=>h?.memory_total_bytes?100-share(h.memory_available_bytes,h.memory_total_bytes):null;
const cloud=d=>d.media?.r2;
// Only conditions the operator can act on. An idle recorder outside hours is expected.
function operationalAlerts(d){
 const list=[],inWindow=d.defaults.within_recording_window,disk=diskPercent(d),memory=memoryPercent(d.host),s=d.services,encoder=d.media?.encoder,r2=cloud(d),now=new Date(d.as_of);
 const older=(value,hours)=>value&&now-new Date(value)>hours*3600e3;
 for(const c of d.cameras){const recent=c.status==='recording'&&c.recent_segment;if(inWindow&&!recent&&!['connecting','storage_busy'].includes(c.status))list.push([court(c.court),c.status==='recording'?'Gravando, mas sem segmento recente.':`${cameraLabels[c.status]||cameraLabels.offline}. Verifique a câmera, a rede e o gravador.`,'danger']);}
 if(s?.site.responding===false)list.push(['Site',`Sem comunicação desde ${fmt(s.site.last_contact_at)}. Verifique o serviço da API.`,'danger']);
 const provider=providerAlerts[d.payment_provider?.kind];if(provider)list.push(['Mercado Pago',`${provider[0]} Desde ${fmt(d.payment_provider.since)}.`,provider[1]]);
 if(d.support?.open){const late=older(d.support.oldest_at,72);list.push(['Atendimento',`${plural(d.support.open,'solicitação sem resposta','solicitações sem resposta')}. A mais antiga é de ${fmt(d.support.oldest_at)}; o prazo de resposta é de 5 dias. Veja em Pedidos.`,late?'danger':'warning']);}
 if(s?.maintenance.responding===false)list.push(['Manutenção',`Serviço sem comunicação desde ${fmt(s.maintenance.last_contact_at)}.`,'warning']);
 else if(s?.maintenance.status==='failed')list.push(['Manutenção','A última tentativa falhou e será repetida. Consulte o registro do serviço.','danger']);
 if(disk>=80)list.push(['Armazenamento',`Disco com ${number.format(disk)}% de ocupação. Gravações novas podem ser interrompidas se encher.`,disk>=90?'danger':'warning']);
 if(older(d.backup?.last_created_at,48))list.push(['Backup',`O último é de ${fmt(d.backup.last_created_at)}. O esperado é um por dia.`,'warning']);
 if(d.host?.temperature_c>=85)list.push(['Temperatura',`Processador a ${number.format(d.host.temperature_c)} °C. Verifique a ventilação.`,d.host.temperature_c>=95?'danger':'warning']);
 if(memory>=90)list.push(['Memória',`${number.format(memory)}% em uso no servidor.`,'warning']);
 if(encoder&&encoder.mode!=='cpu'){if(!encoder.device_present)list.push(['Aceleração por hardware','Dispositivo de vídeo não encontrado no servidor.','warning']);else if(encoder.last_result==='failed'||encoder.last_result==='fallback')list.push(['Aceleração por hardware',encoder.last_result==='failed'?'A última codificação falhou no hardware.':'A última codificação precisou usar o processador.','warning']);}
 if(r2){
  for(const [name,used,limit] of [['prévias',r2.preview_bytes,r2.preview_limit_bytes],['pedidos',r2.order_bytes,r2.order_limit_bytes]]){const p=share(used,limit);if(r2.synced&&p>=90)list.push(['Nuvem R2',`Espaço de ${name} com ${number.format(p)}% do limite. Ao encher, os vídeos continuam saindo do servidor local.`,'warning']);}
  if(!r2.synced&&r2.errors)list.push(['Nuvem R2','Sem resposta do R2. Os vídeos estão saindo do servidor local.','warning']);
 }
 return list.sort((a,b)=>(a[2]!=='danger')-(b[2]!=='danger'));
}
function renderAlerts(d){
 const list=operationalAlerts(d),total=list.length+(d.attention?.total??0),urgent=list.some(x=>x[2]==='danger')||!!d.attention?.action_required;
 $('alerts').replaceChildren(...list.map(([title,text,tone])=>{const n=el('p',undefined,'alert '+tone);n.append(el('strong',title),el('span',text));return n;}));
 if(!total&&d.attention)$('alerts').append(el('p','Nada pendente em quadras, pagamentos, serviços e armazenamento.','muted'));
 tag($('attentionCount'),total?plural(total,'item','itens'):d.attention?'Tudo certo':'Indisponível',!total?(d.attention?'good':'neutral'):urgent?'danger':'warning');
}

// ---------------------------------------------------------------- sales
const ticket=t=>t.paid?money(t.gross_cents/t.paid):'—';
function setMode(value){mode=value;for(const b of document.querySelectorAll('[data-mode]'))b.setAttribute('aria-pressed',String(b.dataset.mode===mode));renderHomeSales();renderSales();}
function revenueChart(id,data){
 const long={day:s=>day(s.start,{weekday:'short',day:'2-digit',month:'2-digit'}),week:s=>`Semana de ${day(s.start,{day:'2-digit',month:'2-digit'})}`,month:s=>day(s.start,{month:'long',year:'numeric'})}[data.group];
 const short=data.group==='month'?s=>day(s.start,{month:'short'}).replace('.',''):s=>day(s.start,{day:'2-digit',month:'2-digit'});
 columns(id,{label:`Faturamento bruto por ${{day:'dia',week:'semana',month:'mês'}[data.group]}`,column:'Período',empty:mode==='live'?'Nenhuma venda com Pix real neste período.':'Nenhuma venda de teste neste período.',
  series:[{name:'Faturamento bruto',tone:'main'}],axis:{format:v=>brlShort.format(v/100)},value:money,
  items:data[mode].series.map(s=>({label:short(s),title:long(s),values:[s.gross_cents],note:plural(s.paid,'pedido pago','pedidos pagos')}))});
}
function renderHomeSales(){
 const data=sales.day;if(!data)return;const s=data[mode].summary;
 for(const [name,id,before] of [['day','today','Ontem'],['week','week','Anterior'],['month','month','Anterior']]){$(id+'Revenue').textContent=money(s[name].current.gross_cents);$(id+'Previous').textContent=`${before}: ${money(s[name].previous.gross_cents)}`;}
 $('todayOrders').textContent=number.format(s.day.current.paid);$('todayOrdersMonth').textContent=`${number.format(s.month.current.paid)} no mês`;
 $('monthTicket').textContent=ticket(s.month.current);$('monthTicketNote').textContent=s.month.previous.paid?`Anterior: ${ticket(s.month.previous)}`:'';
 revenueChart('homeChart',data);
}
function renderSales(){
 const data=sales[group];if(!data)return;const d=data[mode],r=d.range,p=d.payments,u=data.uncharged;
 $('salesRange').textContent=`${day(data.start)} a ${day(data.end)}`;
 $('rangeGross').textContent=money(r.gross_cents);$('rangePaid').textContent=number.format(r.paid);$('rangeTicket').textContent=ticket(r);
 revenueChart('salesChart',data);
 bars('courtSales',Object.entries(d.courts).map(([id,t])=>({name:court(id),value:t.gross_cents,text:money(t.gross_cents),note:t.paid?`${plural(t.paid,'pedido','pedidos')} · ticket ${ticket(t)}`:'Nenhum pedido pago'})));
 const without=n=>n?`${number.format(n)} sem Pix gerado`:'';
 bars('paymentStates',[{name:'Aprovados',value:p.approved,text:number.format(p.approved)},{name:'Pendentes',value:p.pending+u.pending,text:number.format(p.pending+u.pending),tone:'soft',note:without(u.pending)},{name:'Em conferência',value:p.review,text:number.format(p.review),tone:'soft',note:p.review?'Cobrança com resultado incerto':''},{name:'Expirados sem pagamento',value:p.expired+u.expired,text:number.format(p.expired+u.expired),tone:'soft',note:without(u.expired)},{name:'Recusados',value:0,text:'Sem registro próprio',plain:true}]);
 $('netGross').textContent=money(r.gross_cents);$('netRefunded').textContent=`${money(r.refunded_cents)} (${number.format(r.refunded)})`;$('netPending').textContent=`${money(r.refund_pending_cents)} (${number.format(r.refund_pending)})`;$('netAfter').textContent=money(r.gross_cents-r.refunded_cents);
}
// Aggregates change slowly: at most one query per minute, only for the open view.
async function loadSales(which,force){
 if(!force&&Date.now()-(salesAt[which]??0)<FRESH)return;
 const g=generation;salesAt[which]=Date.now();
 try{const data=await api('sales?group='+which);if(g!==generation)return;sales[which]=data;renderHomeSales();renderSales();}
 catch{if(g===generation){salesAt[which]=0;if(!sales[which])$('monitorNotice').textContent='Vendas temporariamente indisponíveis. Toque em Atualizar.';}}
}
async function loadMonitoring(force){
 if(!force&&Date.now()-monitoringAt<FRESH)return;
 const g=generation;monitoringAt=Date.now();
 try{const data=await api('monitoring');if(g!==generation)return;monitoring=data;renderCameras(overview);renderUsage();}catch{if(g===generation)monitoringAt=0;}
}
function loadView(force=false){
 if(active==='navHome')return loadSales('day',force);
 if(active==='navSales')return loadSales(group,force);
 if(active==='navOperation'||active==='navCloud')return loadMonitoring(force);
}

// ---------------------------------------------------------------- operation
function cameraState(c,inWindow){
 const state=c.status||'offline',recent=state==='recording'&&c.recent_segment;
 return {recent,tone:recent?'good':state==='outside_window'||(!inWindow&&state==='offline')?'neutral':state==='offline'||state==='stalled'?'danger':'warning',
  label:state==='recording'&&!recent?'Gravando, sem segmento recente':!inWindow&&state==='offline'?'Fora do horário, gravador desligado':cameraLabels[state]||cameraLabels.offline};
}
function renderCameras(d){
 const inWindow=d.defaults.within_recording_window,cameras=d.cameras,recording=cameras.filter(c=>cameraState(c,inWindow).recent).length,a=monitoring?.availability;
 tag($('cameraSummary'),`${recording}/${cameras.length} com segmento recente`,!inWindow?'neutral':recording===cameras.length?'good':recording===0?'danger':'warning');
 $('courts').replaceChildren(...cameras.map(c=>{
  const n=el('article',undefined,'court'),{label,tone}=cameraState(c,inWindow);
  n.append(el('strong',court(c.court)),el('p',label,'tag '+tone),el('p','Último segmento: '+fmt(c.last_segment_at),'muted'));
  if(a){const t=a.courts[c.court],p=share(t.window_seconds,a.expected_seconds);if(p!==null)n.append(meter('Gravado neste horário',`${number.format(p)}%`,p,p>=95?'good':'warning',`${number.format(t.recent_seconds/3600)} h guardadas das últimas 48 h`));}
  n.append(el('p',c.damaged_sessions?`${plural(c.damaged_sessions,'sessão danificada isolada','sessões danificadas isoladas')}. As demais continuam disponíveis.`:'Nenhuma sessão danificada',c.damaged_sessions?'damaged':'muted'));
  return n;}));
}
const maintenanceStates={outside_window:'Aguardando o horário',already_done:'Concluída hoje',applied:'Concluída agora',busy:'Aguardando operações em andamento',failed:'Falhou, nova tentativa em andamento'};
function renderServices(d){
 const s=d.services;if(!s)return;const inWindow=d.defaults.within_recording_window;
 $('services').replaceChildren(...[['Site e pagamentos',s.site],['Gravador',s.recorder],['Manutenção',s.maintenance]].map(([name,state])=>{
  const n=el('div',undefined,'service'),idle=name==='Gravador'&&!inWindow&&!state.responding,label=el('p');
  tag(label,state.responding===null?'Sem registro':state.responding?'Respondendo':idle?'Fora do horário':'Sem comunicação',state.responding?'good':state.responding===null||idle?'neutral':'danger');
  n.append(el('strong',name),label,el('small',state.last_contact_at?`Última comunicação: ${fmt(state.last_contact_at)}`:'Ainda não informou seu estado.'));
  if(state.status)n.append(el('small',maintenanceStates[state.status]??state.status));return n;}));
}
function renderHost(d){
 const h=d.host,memory=memoryPercent(h),cpu=h?.cpu_percent??null,temperature=h?.temperature_c??null,encoder=d.media?.encoder;
 $('host').replaceChildren(
  meter('Processador',cpu===null?'Medindo…':`${number.format(cpu)}%`,cpu,'good','Média desde a atualização anterior'),
  meter('Memória',memory===null?'Indisponível':`${number.format(memory)}%`,memory,level(memory),memory===null?'':`${gb(h.memory_available_bytes)} livres de ${gb(h.memory_total_bytes)}`),
  meter('Temperatura',temperature===null?'Sem sensor disponível':`${number.format(temperature)} °C`,temperature===null?null:Math.min(100,temperature),level(temperature,85,95),''));
 if(!encoder){$('encoder').textContent='Sem dados: o site não está informando.';$('encoderDetail').textContent='';return;}
 const done=encoder.hardware+encoder.software+encoder.fallback;
 $('encoder').textContent=encoder.mode==='cpu'?'Desativada. A codificação usa o processador.':!encoder.device_present?'Configurada, mas o dispositivo não foi encontrado.':encoder.last_result===null?'Ativada. Nenhum vídeo codificado desde o início do site.':encoder.last_result==='hardware'?'Ativada e funcionando.':'Ativada, mas a última codificação não usou o hardware.';
 $('encoderDetail').textContent=done||encoder.failed?`Desde o início do site: ${number.format(encoder.hardware)} no hardware, ${number.format(encoder.software+encoder.fallback)} no processador, ${plural(encoder.failed,'falha','falhas')}.`:'';
}
function renderStrip(d){
 const inWindow=d.defaults.within_recording_window,disk=diskPercent(d),r2=cloud(d),queue=(d.counts.paid??0)+(d.counts.processing??0);
 const cell=(name,text,tone)=>{const n=el('div');n.append(el('span',name),el('p',text,'tag '+tone));return n;};
 $('homeStatus').replaceChildren(...d.cameras.map(c=>{const s=cameraState(c,inWindow);return cell(court(c.court),s.label.replace(', gravador desligado',''),s.tone);}),
  cell('Vídeos em preparo',queue?number.format(queue):'Nenhum','neutral'),
  cell('Disco',disk===null?'Indisponível':`${number.format(disk)}% usado`,disk===null?'neutral':level(disk)),
  cell('Nuvem R2',!d.media?'Sem dados':!r2?'Desativada':r2.synced?`${number.format(share(r2.preview_bytes+r2.order_bytes,r2.preview_limit_bytes+r2.order_limit_bytes))}% usado`:'Sem inventário',!r2?'neutral':r2.synced?'good':'warning'));
}

// ---------------------------------------------------------------- cloud
function renderCloud(d){
 const r2=cloud(d);
 if(!r2){tag($('cloudTag'),d.media?'Desativada':'Sem dados');$('cloudState').textContent=d.media?'Os vídeos saem somente do servidor local.':'O site não está informando seu estado agora.';$('cloudMeters').replaceChildren();return;}
 tag($('cloudTag'),r2.synced?'Conectada':'Sem inventário',r2.synced?'good':'warning');
 $('cloudState').textContent=r2.synced_at?`Inventário conferido: ${fmt(r2.synced_at*1000)}`:'Inventário ainda não conferido.';
 const row=(name,used,limit,count,note)=>{const p=share(used,limit);return meter(name,r2.synced_at?`${gb(used)} de ${gb(limit)}`:`Limite de ${gb(limit)}`,r2.synced_at?p:null,level(p),r2.synced_at?`${plural(count,'arquivo','arquivos')}${note}`:'Ocupação ainda desconhecida');};
 $('cloudMeters').replaceChildren(row('Prévias, cache móvel de 24 horas',r2.preview_bytes,r2.preview_limit_bytes,r2.preview_objects,r2.next_expiry?` · próximo vencimento ${fmt(r2.next_expiry*1000)}`:''),row('Vídeos comprados',r2.order_bytes,r2.order_limit_bytes,r2.order_objects,` · envio limitado a ${number.format(r2.upload_mbps)} Mbps`));
}
function renderUsage(){
 const u=monitoring?.usage;if(!u)return;const m=u.month;
 const items=values=>u.series.map(s=>({label:day(s.day,{day:'2-digit',month:'2-digit'}),title:day(s.day,{weekday:'short',day:'2-digit',month:'2-digit'}),values:values(s),note:s.recorded?'':'Sem registro neste dia'}));
 const base={integer:true,column:'Dia',axis:{format:v=>number.format(v)},value:v=>number.format(v),empty:'Ainda não há registros nos últimos 14 dias.'};
 columns('deliveryChart',{...base,label:'Prévias entregues por dia, R2 e servidor local',series:[{name:'Nuvem R2',tone:'main'},{name:'Servidor local',tone:'second'}],items:items(s=>[s.r2_preview_responses,s.local_preview_responses])});
 columns('cacheChart',{...base,label:'Prévias reaproveitadas e codificadas por dia',series:[{name:'Já pronta',tone:'main'},{name:'Codificada na hora',tone:'second'}],items:items(s=>[s.preview_hits,s.preview_misses])});
 const rate=(part,total)=>total?`${number.format(100*part/total)}% de ${number.format(total)}`:'Sem registros';
 const list=[['Prévias já prontas',rate(m.preview_hits,m.preview_hits+m.preview_misses)],['Prévias entregues pelo R2',rate(m.r2_preview_responses,m.r2_preview_responses+m.local_preview_responses)],['Downloads entregues pelo R2',rate(m.r2_download_responses,m.r2_download_responses+m.local_download_responses)],['Retornos ao servidor após falha do R2',number.format(m.r2_preview_fallbacks+m.r2_download_fallbacks)],['Prévias enviadas pelo servidor local',size(m.local_preview_bytes)],['Downloads enviados pelo servidor local',size(m.local_download_bytes)],['Enviado do servidor para o R2',size(m.r2_upload_bytes)],['Erros de comunicação com o R2',number.format(m.r2_errors)]];
 $('transfers').replaceChildren(...list.flatMap(([name,value])=>[el('dt',name),el('dd',value)]));
 $('usageSince').textContent=u.since?`Contadores do próprio site desde ${day(u.since)}. O volume baixado diretamente do R2 só aparece no painel da Cloudflare.`:'Os contadores começam a ser registrados com o uso do site.';
 const a=u.allowance;
 if(!a){$('allowance').replaceChildren();$('allowanceNote').textContent='Dados insuficientes: nenhuma medição de ocupação do R2 neste mês.';return;}
 const row=(name,used,limit,unit,note)=>{const p=share(used,limit);return meter(name,`${p>0&&p<.1?'menos de 0,1':number.format(p)}%`,p,level(p),`${number.format(used)} de ${number.format(limit)} ${unit}${note}`);};
 $('allowance').replaceChildren(row('Armazenamento',a.storage_gb_month,a.limits.storage_gb_month,'GB-mês',''),row('Gravações e listagens (classe A)',a.class_a,a.limits.class_a,'operações',''),row('Leituras (classe B), no mínimo',a.class_b_minimum,a.limits.class_b,'operações',''));
 $('allowanceNote').textContent=`Calculado com ${a.days_measured} de ${plural(a.days_elapsed,'dia','dias')} do mês. Cada vídeo aberto pode gerar mais de uma leitura, e outros usos da mesma conta Cloudflare não estão incluídos. O valor oficial está no painel da Cloudflare.`;
}
function renderMedia(media){const p=media?.groups?.preview,d=media?.groups?.download;const available=!!(p&&d);$('mediaState').textContent=available?`Teto de ${number.format(p.limit_mbps)} Mbps para prévias e downloads somados, mais o que o R2 não estiver usando.`:'Métricas indisponíveis ou desatualizadas.';const rate=g=>`${number.format(g.mbps)} Mbps`;$('mediaPreview').textContent=available?rate(p):'—';$('mediaDownload').textContent=available?rate(d):'—';$('mediaActive').textContent=available?`${p.active} / ${d.active}`:'—';$('mediaBytes').textContent=available?size(p.bytes+d.bytes):'—';$('mediaInterrupted').textContent=available?number.format(p.interrupted+d.interrupted):'—';}

function render(d){
 overview=d;if(!modeChosen&&mode!==(d.payment_environment==='production'?'live':'test'))setMode(d.payment_environment==='production'?'live':'test');
 renderMedia(d.media);renderEnvironment(d.payment_environment);renderAttention(d.attention);renderAlerts(d);renderStrip(d);renderCameras(d);renderServices(d);renderHost(d);renderCloud(d);
 $('updated').textContent=`Atualizado às ${new Date(d.as_of).toLocaleTimeString('pt-BR',{timeZone:ZONE})}`;$('monitorNotice').textContent='';
 $('total').textContent=number.format(Object.values(d.counts).reduce((a,b)=>a+b,0));
 for(const [id,status] of Object.entries({pending:'pending_payment',queued:'paid',processing:'processing',ready:'ready',failed:'failed',expired:'expired'}))$(id).textContent=number.format(d.counts[status]??0);
 $('window').textContent=`${d.defaults.today_start??d.defaults.start}–${d.defaults.end} · ${d.defaults.within_recording_window?'Dentro do horário de gravação':'Fora do horário de gravação'}`;
 const {free_bytes:f,total_bytes:t}=d.disk,percent=diskPercent(d);
 $('diskText').textContent=Number.isFinite(f)&&Number.isFinite(t)?`${gb(f)} livres de ${gb(t)}`:'Dados do disco indisponíveis';$('disk').value=percent??0;
 tag($('diskPercent'),percent===null?'—':`${number.format(percent)}% usado`,percent>=90?'danger':percent>=80?'warning':'neutral');
 $('diskWarning').textContent=percent>=90?'Atenção: volume com ocupação crítica (90% ou mais).':percent>=80?'Atenção: volume acima de 80%.':'';
 $('maintenance').textContent=`Última manutenção concluída: ${d.last_maintenance?d.last_maintenance.split('-').reverse().join('/'):'Não registrada'}`;
 const b=d.backup;$('backup').textContent=!b?.available?'Backup: armazenamento indisponível':b.count?`Último backup: ${fmt(b.last_created_at)} · ${plural(b.count,'cópia registrada','cópias registradas')}`:'Nenhum backup registrado.';
 if(!dirty){$('start').value=d.defaults.start;$('weekendStart').value=d.defaults.weekend_start??d.defaults.start;$('end').value=d.defaults.end;$('maintenanceTime').value=d.defaults.maintenance;}
}

// ---------------------------------------------------------------- orders
// A delivered order also ends as expired, once its two-hour download closes.
const statusText=o=>o.status==='expired'&&o.download_expires_at?'Entregue, prazo encerrado':statuses[o.status]||'Status desconhecido';
// A failed or closed payment replaces nothing: the order status stays beside it.
function badges(o,label){const n=el('div',undefined,'tags'),payment=paymentLabels[label];n.append(el('p',statusText(o),'tag '+(tones[o.status]||'neutral')));if(payment)n.append(el('p',payment[0],'tag '+payment[1]));return n;}
function orderNode(o){const n=el('article',undefined,'order'),top=el('div',undefined,'order-top');top.append(el('strong',court(o.court)),el('strong',money(o.price_cents)));const button=el('button','Ver detalhes');button.type='button';button.addEventListener('click',()=>showDetail(o.id));n.append(top,badges(o,o.payment_label),el('p',`${o.mode==='full_hour'?'Hora completa':'Replay'} · ${deliveries[o.delivery]||o.delivery} · ${number.format(o.duration_seconds)} s`),el('p',fmt(o.created_at)));if(o.status==='ready'&&o.download_expires_at)n.append(el('p','Disponível até '+fmt(o.download_expires_at),'until'));n.append(button);return n;}
async function loadOrders(target=page){if($('dashboard').hidden)return;const req=++orderRequest,g=generation;ordersBusy=true;$('orders').setAttribute('aria-busy','true');$('prev').disabled=true;$('next').disabled=true;$('orderCount').textContent='Consultando pedidos…';try{const q=new URLSearchParams(filters);q.set('page',String(target));const data=await api('orders?'+q);if(req!==orderRequest||g!==generation)return;const max=Math.max(1,Math.ceil(data.total/data.page_size));if(target>max){return loadOrders(max);}page=target;$('orderCount').textContent=`${plural(data.total,'pedido','pedidos')} · ${money(data.live_paid_cents)} em Pix real · ${money(data.simulated_paid_cents)} em teste/legado (bruto)`;$('orders').replaceChildren(...data.orders.map(orderNode));if(!data.orders.length)$('orders').append(el('p','Nenhum pedido encontrado para estes filtros.','empty'));$('page').textContent=`${page} / ${max}`;$('prev').disabled=page<=1;$('next').disabled=page>=max;}catch(e){if(req===orderRequest&&g===generation){$('orderCount').textContent=e.message;$('orders').replaceChildren();$('page').textContent='';const retry=el('button','Tentar novamente');retry.type='button';retry.addEventListener('click',()=>loadOrders(target));$('orders').append(retry);}}finally{if(req===orderRequest&&g===generation){ordersBusy=false;$('orders').setAttribute('aria-busy','false');}}}
// The panel only registers the request. The site, which holds the credential, consults
// the provider within seconds; meanwhile the details are read again.
// ---------------------------------------------------------------- customer service
const requestKinds={duvida:'Dúvida',reclamacao:'Problema ou reclamação',cancelamento:'Cancelamento ou desistência',privacidade:'Dados pessoais e imagem'};
let supportPage=1;
function requestNode(r){
 const n=el('article',undefined,'request'),head=el('div',undefined,'order-top');
 head.append(el('strong',requestKinds[r.kind]||'Solicitação'),el('span',r.answered_at?'Respondida':'Aguardando resposta','tag '+(r.answered_at?'good':'warning')));
 n.append(head,el('p',`${fmt(r.created_at)} · protocolo ${r.protocol}`,'muted'),el('p',r.message,'request-text'));
 if(r.order_id){const open=el('button',`Ver pedido ${r.order_id.slice(0,8)}`,'link');open.type='button';open.addEventListener('click',()=>showDetail(r.order_id));n.append(open);}
 if(r.answered_at){n.append(el('p',`Resposta de ${fmt(r.answered_at)}`,'muted'),el('p',r.answer,'request-text'));return n;}
 const form=el('form'),label=el('label','Resposta ao cliente'),text=el('textarea'),send=el('button','Enviar resposta');
 text.required=true;text.maxLength=3000;text.rows=3;send.type='submit';label.append(text);form.append(label,send);
 form.addEventListener('submit',async e=>{e.preventDefault();if(!text.value.trim()||!window.confirm('Enviar esta resposta? O cliente a lê no site e ela não pode ser alterada.'))return;const g=generation;send.disabled=true;
  try{await api(`support/${r.id}/answer`,{method:'POST',body:JSON.stringify({answer:text.value})});await loadSupport();$('supportNotice').textContent='Resposta enviada.';void refresh({silent:true});}catch(error){if(g===generation){$('supportNotice').textContent=error.message;send.disabled=false;}}});
 n.append(form);return n;
}
async function loadSupport(next=false){
 const g=generation;if(!next)supportPage=1;
 try{const d=await api(`support?page=${supportPage}`);if(g!==generation)return;const open=d.items.filter(i=>!i.answered_at).length;
  if(!next){$('support').replaceChildren();$('supportNotice').textContent=d.total?'':'Nenhuma solicitação.';const waiting=overview?.support?.open??open;tag($('supportCount'),open?plural(Math.max(open,waiting),'sem resposta','sem resposta'):'Em dia',open?'warning':'good');}
  $('support').append(...d.items.map(requestNode));$('supportMore').hidden=supportPage>=d.pages;
 }catch(e){if(g===generation)$('supportNotice').textContent=e.message;}
}
$('supportMore').addEventListener('click',()=>{supportPage++;void loadSupport(true);});

function paymentNode(d,id,since){
 const p=d.payment,n=el('div',undefined,'payment'),refusal=p.label==='refused'?refusalReasons[p.reason]:null;
 if(p.label&&paymentLabels[p.label]&&refusal)n.append(el('p',`Motivo informado: ${refusal}.`));
 if(p.checked_at)n.append(el('p',`Última consulta ao Mercado Pago: ${fmt(p.checked_at)}`));
 if(p.can_check||p.waiting){
  const button=el('button',p.waiting?'Consultando…':'Consultar pagamento','primary');button.type='button';button.disabled=p.waiting;
  button.addEventListener('click',async()=>{const req=detailRequest,g=generation;button.disabled=true;button.textContent='Consultando…';$('detailStatus').textContent='Consultando o Mercado Pago…';
   try{await api('orders/'+encodeURIComponent(id)+'/check-payment',{method:'POST'});if(req===detailRequest&&g===generation)await showDetail(id,Date.now());}
   catch(e){if(req===detailRequest&&g===generation){$('detailStatus').textContent=e.message;button.disabled=false;button.textContent='Consultar pagamento';}}});
  n.append(button,el('p','Consulta a situação real no Mercado Pago. Não gera cobrança nem reembolso.','muted'));
 }
 if(p.waiting){const req=detailRequest,g=generation,start=since||Date.now();
  $('detailStatus').textContent=Date.now()-start>20000?'O site ainda não respondeu. Confira em Operação se ele está funcionando.':'Consultando o Mercado Pago…';
  setTimeout(()=>{if(req===detailRequest&&g===generation)void showDetail(id,start);},2500);}
 else if(since){$('detailStatus').textContent=p.answer?checkResult(d):'O site não respondeu à consulta. Nada foi alterado.';void refresh({silent:true,includeOrders:true});}
 else if(p.answer)n.append(el('p',`Resultado da última consulta manual, em ${fmt(p.answered_at)}: ${checkResult(d)}`));
 return n;
}
async function showDetail(id,since=0){const req=++detailRequest,g=generation;const body=$('detailBody');if(!since){$('detailStatus').textContent='';body.replaceChildren(el('p','Carregando detalhes…'));}$('detail').hidden=false;try{const d=await api('orders/'+encodeURIComponent(id));if(req!==detailRequest||g!==generation)return;body.replaceChildren(el('p',`Pedido: ${d.id}`),badges(d,d.payment.label),el('p',court(d.court)),el('p',`Criado: ${fmt(d.created_at)}`),el('p',`${money(d.price_cents)} · ${deliveries[d.delivery]||d.delivery} · ${number.format(d.duration_seconds)} s`));const refundLabels={none:'Não iniciado',queued:'Aguardando reembolso',submitted:'Solicitado ou em verificação',confirmed:'Confirmado pelo provedor',simulated:'Reembolso simulado',review:'Revisão manual'};body.append(el('p',`Origem do pagamento: ${{unknown:d.pix_admin?'Pix sem pagamento confirmado':'Legado / não identificado',simulated:'Simulado',pix_sandbox:'Pix de teste',pix_live:'Pix real'}[d.payment_source]||'Não identificada'}`),el('p',`Falhas de exportação: ${d.export_failures}`),el('p',`Reembolso: ${refundLabels[d.refund_state]||'Indisponível'}`));if(d.refund_at)body.append(el('p',`Registrado: ${fmt(d.refund_at)}`));if(d.pix_admin){body.append(el('p',`Pix ${d.pix_admin.environment==='production'?'real':'de teste'}: ${d.pix_admin.provider_id||'cobrança ainda não vinculada'}`));}if(d.acceptance)body.append(el('p',`Termos aceitos: ${fmt(d.acceptance.accepted_at)} · versão ${d.acceptance.terms_version} · código ${d.acceptance.terms}`));if(d.payment_hold)body.append(el('p','Pagamento em aberto: originais preservados.'));body.append(paymentNode(d,id,since));for(const event of d.events||[])body.append(el('p',`${fmt(event.created_at)} · ${eventText(event.event)}`,'muted'));if(d.can_requeue){const retry=el('button','Reprocessar pedido (uma tentativa administrativa)');retry.type='button';retry.addEventListener('click',async()=>{if(!window.confirm('Recolocar este pedido legado na fila, sem gerar nova cobrança?'))return;retry.disabled=true;try{await api('orders/'+encodeURIComponent(id)+'/requeue',{method:'POST'});if(req===detailRequest&&g===generation){await showDetail(id);await refresh({includeOrders:true});}}catch(e){if(req===detailRequest&&g===generation){body.append(el('p',e.message));retry.disabled=false;}}});body.append(retry);}if(d.download_expires_at)body.append(el('p',`Prazo de download: ${fmt(d.download_expires_at)}`));for(const r of d.ranges||[])body.append(el('p',`${fmt(r.start)} – ${fmt(r.end)}`));if(!since)$('detail').scrollIntoView({block:'nearest'});}catch(e){if(req===detailRequest&&g===generation)body.replaceChildren(el('p',e.message));}}
async function refresh({silent=false,includeOrders=false}={}){
 if(overviewBusy)return;const g=generation;overviewBusy=true;$('refresh').disabled=true;
 try{
  const d=await api('overview');if(g!==generation)return;
  // Shown first: charts are drawn at the real width of the visible page.
  $('login').hidden=true;$('dashboard').hidden=false;$('logout').hidden=false;render(d);void loadView(!silent);
  if(!silent)$('notice').textContent='';if(includeOrders&&active==='navOrders'&&!ordersBusy)await Promise.all([loadOrders(),loadSupport()]);
 }catch(e){
  if(g!==generation)return;
  if(!$('dashboard').hidden){$('monitorNotice').textContent='Monitoramento temporariamente indisponível. Os dados exibidos são da última atualização.';tag($('cameraSummary'),'Dados desatualizados','warning');tag($('attentionCount'),'Dados desatualizados','warning');if(!silent)$('notice').textContent=e.message;}
  else if(!silent)$('notice').textContent=e.message;
 }finally{if(g===generation){overviewBusy=false;$('refresh').disabled=false;}}
}

$('loginForm').addEventListener('submit',async e=>{e.preventDefault();const btn=e.currentTarget.querySelector('button');btn.disabled=true;try{await api('login',{method:'POST',body:JSON.stringify({password:$('password').value})});$('password').value='';await refresh();}catch(e){$('notice').textContent=e.message;$('password').value='';}finally{btn.disabled=false;}});
$('logout').addEventListener('click',async()=>{try{await api('logout',{method:'POST'});clear();$('notice').textContent='Sessão encerrada.';}catch(e){$('notice').textContent=e.message;}});
$('refresh').addEventListener('click',()=>refresh({includeOrders:true}));
for(const id of Object.keys(views))$(id).addEventListener('click',()=>selectView(id));
for(const b of document.querySelectorAll('[data-view]'))b.addEventListener('click',()=>selectView(b.dataset.view));
for(const b of document.querySelectorAll('[data-mode]'))b.addEventListener('click',()=>{modeChosen=true;setMode(b.dataset.mode);});
for(const b of document.querySelectorAll('[data-group]'))b.addEventListener('click',()=>{group=b.dataset.group;for(const x of document.querySelectorAll('[data-group]'))x.setAttribute('aria-pressed',String(x===b));renderSales();void loadSales(group);});
$('settingsForm').addEventListener('input',()=>{dirty=true;});
$('settingsForm').addEventListener('submit',async e=>{e.preventDefault();const g=generation,btn=e.currentTarget.querySelector('button');btn.disabled=true;try{await api('settings',{method:'PUT',body:JSON.stringify({start:$('start').value,weekend_start:$('weekendStart').value,end:$('end').value,maintenance:$('maintenanceTime').value})});if(g!==generation)return;dirty=false;$('settingsNotice').textContent='Horários salvos. Serviços programados atualizam automaticamente.';await refresh();}catch(e){if(g===generation)$('settingsNotice').textContent=e.message;}finally{btn.disabled=false;}});
function applyFilters(){filters=new URLSearchParams();for(const [key,id] of [['start','from'],['end','to'],['court','filterCourt'],['status','filterStatus'],['payment','filterPayment'],['refund','filterRefund']])if($(id).value)filters.set(key,$(id).value);closeDetail();loadOrders(1);}
$('filters').addEventListener('submit',e=>{e.preventDefault();applyFilters();});
for(const b of document.querySelectorAll('[data-days]'))b.addEventListener('click',()=>{const today=new Date(new Date(overview.as_of).toLocaleDateString('en-CA',{timeZone:ZONE})+'T12:00:00Z');$('to').value=today.toISOString().slice(0,10);today.setUTCDate(today.getUTCDate()-Number(b.dataset.days)+1);$('from').value=today.toISOString().slice(0,10);applyFilters();});
$('resetFilters').addEventListener('click',()=>{$('filters').reset();applyFilters();});
for(const [id,delta] of [['prev',-1],['next',1]])$(id).addEventListener('click',()=>{if(!ordersBusy){closeDetail();loadOrders(page+delta);}});
$('closeDetail').addEventListener('click',closeDetail);
// Keep the existing HttpOnly session; never store admin credentials in JS storage.
refresh({silent:true});
setInterval(()=>{if(!$('dashboard').hidden&&!document.hidden)refresh({silent:true});},15000);
