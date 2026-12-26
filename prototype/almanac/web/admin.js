// The pages for the whole server: overview, runs, people, and the money part of the settings. They need only `home` and `people`,
// which answer at once; the rest of the page loads behind them.
let H0,crowd,plan,quote,limitTyped;
const PERIODS={recent:'New photos',old:'Older photos',own:'Other dates'},STEP={score:['Score photos','photos scored'],label:['Label occasions','contact sheets labelled'],write:['Write titles and captions','texts written']};
const when=s=>s?new Date(s).toLocaleString(undefined,{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'}):'–',span=(a,b)=>b?(a<'1980'?`before ${year(b)}`:`${year(a)} to ${year(b,-1)}`):`${year(a)} until now`;
const year=(d,back=0)=>d.endsWith('-01-01')?String(+d.slice(0,4)+back):new Date(d+'T12:00').toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'});
const nice=k=>({openai:'OpenAI',fireworks:'Fireworks'})[k]||k,list=l=>new Intl.ListFormat('en',{type:'conjunction'}).format(l),model=m=>m.replaceAll('-',' ');
const bar=(n,of,label)=>{const b=el('progress',{max:of||1,value:n,ariaLabel:label});return b};
const act=async body=>{const r=await post('run',body);if(r){H0=r;limitTyped=undefined;show()}return r};
const table=(heads,rows,left=1)=>el('div',{className:'scroll'},el('table',{},el('thead',{},el('tr',{},...heads.map((t,i)=>el('th',{scope:'col',className:i<left?'l':''},t)))),el('tbody',{},...rows.map(r=>el('tr',{},...r.map((c,i)=>el('td',{className:i<left?'l':''},c)))))));
async function refresh(){const r=await fetch('home');if(!r.ok)throw 0;H0=await r.json()}

function services(){const s=H0.services,out=[],miss=H0.needed.filter(p=>!(s.worker.providers||[]).includes(p));
  const line=(ok,name,text)=>out.push(el('li',{},el('b',{className:ok?'good':'bad'},ok?'Running':'Not running'),' ',name,el('small',{},text)));
  line(s.runner.ok,'Runner','Sorts libraries and plans what a run sends.'+(s.runner.ok?'':' Until it is started a run does not move. Start it with: almanac watch'));
  line(s.worker.ok,'Worker',s.worker.ok&&!miss.length?`Sends to ${list(s.worker.providers.map(nice))}. Only this process holds the keys.`:s.worker.ok?`It has no key for ${list(miss.map(nice))}, so that part of a run would wait.`:'Sends to the models and makes albums. Without it nothing is sent. Start it with: almanac work');
  return el('ul',{className:'state'},...out)}
const down=()=>!H0.services.runner.ok||!H0.services.worker.ok;

function money(){const left=Math.max(0,H0.budget-H0.spent);return el('div',{},el('p',{},el('b',{className:'big'},usd(H0.spent)),` spent of ${usd(H0.budget)}. ${usd(left)} left.`),bar(H0.spent,H0.budget,'Spent of the budget'),p(`${usd(H0.month)} in the last 30 days. Nothing is sent once the budget is reached.`,'muted'))}

const NAMES={sorting:'Sorting',ready:'Waiting for your yes',sending:'Running',paused:'Paused',done:'Finished',stopped:'Stopped'};
function priced(q){const some=q.rows.some(r=>r.later<r.usd);return el('div',{},table(['What','How many','Now',...(some?['By tomorrow']:[])],[...q.rows.map(r=>[el('span',{className:'wrap'},r.what,el('small',{},`${model(r.by)}, ${r.of}`)),num(r.n),usd(r.usd),...(some?[usd(r.later)]:[])]),[el('b',{},'Together'),'',el('b',{},usd(q.usd)),...(some?[el('b',{},usd(q.later))]:[])]]))}
function run(r){const box=el('section',{className:'run'}),add=(...x)=>box.append(...x.filter(Boolean)),head=el('h2',{},NAMES[r.state],el('span',{className:'muted'},` · ${span(r.since,r.until)} · ${plural(r.people.length,'person').replace('persons','people')}`+(r.by?'':' · started by itself')));box.append(head);
  const stop=el('button',{type:'button',onclick:()=>{if(r.state==='ready'||r.state==='sorting'||confirm('Stop this run? What is done stays. The rest is not sent, and you can start a new run for it later.'))act({do:'stop',id:r.id})}},r.state==='ready'||r.state==='sorting'?'Cancel':'Stop');
  if(r.state==='sorting'){add(bar(r.sorted||0,r.to_sort||1,'Libraries sorted'),p(r.to_sort?`${num(r.sorted||0)} of ${plural(r.to_sort,'library').replace('librarys','libraries')} done${r.sorting?`. Now: ${r.sorting}`:''}. A large library takes some minutes.`:'Looking for what has changed…'),p('Free. Nothing leaves the server. Afterwards you see the exact price, and nothing is sent before you say so.','muted'),el('div',{className:'row'},stop));return box}
  if(r.state==='ready'){const q=r.price,left=H0.budget-H0.spent;if(!q.rows.length){add(p('There is nothing left to do for these people and this period.'),el('div',{className:'row'},stop));return box}
    const count=k=>q.rows.filter(x=>x.step===k&&x.of===(k==='score'?'photos':'contact sheets')).reduce((a,x)=>a+x.n,0),what=[count('score')&&`${num(count('score'))} single photos`,count('label')&&`${num(count('label'))} contact sheets`].filter(Boolean);
    const lim=el('input',{type:'number',id:'limit',min:.1,step:.1,value:limitTyped??Math.min(Math.ceil(q.usd*12)/10,Math.floor(left*100)/100).toFixed(2),oninput:e=>{limitTyped=e.target.value}});
    add(priced(q),p(`${plural(q.trips,'trip')}. ${what.length?`${list(what)} go, as small copies, to ${list(q.to.map(nice))}`:`Texts and small copies go to ${list(q.to.map(nice))}`}, with date, place and what was measured.${H0.names&&r.steps.some(s=>s.step==='write')?' The writers also get the first names of people Immich recognised, unless somebody chose otherwise.':''} Photos held back as private, screenshots and documents are never sent.`),
      p(r.look?'Each contact sheet waits until you have looked at it under Quick look.':'Contact sheets go without anybody looking at them first.',r.look?'muted':'warn'),
      q.usd>left?p(`This costs more than the ${usd(left)} left in the budget. The run would pause there. You can raise the budget in the settings.`,'warn'):null,down()?p('The runner or the worker is not running, so nothing will move until they are started. See the overview.','warn'):null,
      el('div',{className:'row'},el('label',{htmlFor:'limit'},'Never spend more than $'),lim,el('button',{type:'button',className:'go',onclick:()=>act({do:'go',id:r.id,limit:+lim.value,to:q.to})},'Start sending'),stop));return box}
  for(const s of r.steps){const n=s.done+s.failed;add(el('div',{className:'step'},el('div',{className:'row'},el('b',{},STEP[s.step][0]),el('span',{className:'muted'},!s.laid?'Not started yet':s.of?`${num(n)} of ${num(s.of)}${s.minutes?`, about ${plural(Math.max(1,s.minutes),'minute')} left`:''}`:'Nothing to do'),el('span',{className:'end'},s.usd?usd(s.usd):'')),bar(s.laid?(s.of?n:1):0,s.of||1,STEP[s.step][0]),
      s.failed?el('p',{className:'warn'},`${num(s.failed)} failed. `,el('button',{type:'button',onclick:()=>act({do:'retry',id:r.id})},'Try them again')):null))}
  if(r.to_look)add(el('div',{className:'row'},el('span',{className:'warn'},`${plural(r.to_look,'contact sheet')} wait until somebody has looked.`),el('button',{type:'button',onclick:()=>go('look')},'Quick look'),el('button',{type:'button',onclick:()=>act({do:'go on',id:r.id})},'Go on without them')));
  add(p(`${usd(r.spent)} spent of at most ${usd(r.limit)}.`));
  if(r.state==='paused'){const lim=el('input',{type:'number',id:'more',min:.1,step:.1,value:limitTyped??(r.limit*(r.problem?.includes('limit')?1.5:1)).toFixed(2),oninput:e=>{limitTyped=e.target.value}});
    add(r.problem?p(`Paused because ${r.problem}.${r.error&&!r.problem.includes('limit')?` Last problem: ${r.error}.`:''}`,'warn'):p('Paused by you. Nothing is sent.'),el('div',{className:'row'},el('label',{htmlFor:'more'},'Never spend more than $'),lim,el('button',{type:'button',className:'go',onclick:()=>act({do:'resume',id:r.id,limit:+lim.value})},'Go on'),stop))}
  else if(r.state==='sending'){if(r.error)add(p('Waiting: '+r.error+'.','muted'));if(down())add(p('The runner or the worker is not running, so nothing moves. See the overview.','warn'));
    add(el('div',{className:'row'},el('button',{type:'button',onclick:()=>act({do:'pause',id:r.id})},'Pause'),stop))}
  return box}

const open_=()=>H0.runs.find(r=>['sorting','ready','sending','paused'].includes(r.state));
function home(){const r=open_(),out=[el('h1',{},'Overview')],todo=[];
  if(r)out.push(run(r));
  else out.push(el('section',{className:'run'},el('h2',{},'No run is open'),p(H0.runs.length?'Everything you asked for is finished. New photos wait for the next run'+(H0.auto?', which starts by itself.':'.'):'A run sorts libraries, scores photos, labels occasions and writes titles. You see the price before anything is sent.'),el('div',{className:'row'},el('button',{type:'button',className:'go',onclick:()=>go('runs')},'Plan a run'))));
  if(S){const sheets=S.sets.filter(s=>!s.allowed).length,trips=S.trips.filter(t=>t.status==='proposed'&&!S.trips.some(x=>x.id===t.parent)&&!S.trips.some(x=>x.id===t.beside)&&!t.album).length,ask=unasked(S.profile).length;
    if(trips)todo.push([`${plural(trips,'trip')} to decide on`,'trips','Trips']);if(sheets)todo.push([`${plural(sheets,'contact sheet')} nobody has looked at`,'look','Quick look']);if(ask)todo.push([`${plural(ask,'question')} about you`,'you','About you'])}
  out.push(el('div',{className:'two'},el('section',{},el('h2',{},'Waiting for you'),S?todo.length?el('ul',{className:'state'},...todo.map(([t,to,b])=>el('li',{className:'row'},el('span',{},t),el('button',{type:'button',className:'end',onclick:()=>go(to)},b)))):p('Nothing.'):p('Loading…','muted')),el('section',{},el('h2',{},'Money'),money())),el('h2',{},'Behind this page'),services());
  return out}

function fresh(){const floor=H0.recent;return{period:'recent',since:floor,until:'',people:new Set(crowd.filter(c=>c.cloud&&inside(c,floor,'')).map(c=>c.id)),steps:new Set(['score','label','write']),look:H0.look_first,way:'now'}}
const inside=(c,a,b)=>Object.entries(c.years).reduce((n,[y,k])=>n+(+y>=+a.slice(0,4)&&(!b||+y<+b.slice(0,4)||+y===+b.slice(0,4)&&!b.endsWith('-01-01'))?k:0),0);
const asked=()=>({since:plan.since,until:plan.until||null,people:[...plan.people],steps:[...plan.steps],look:plan.look,way:plan.way});
let quoting;
function ask(){clearTimeout(quoting);const box=()=>document.getElementById('quote');if(!plan.people.size||!plan.steps.size||!plan.since){quote=null;box()?.replaceChildren(p(plan.people.size?'Choose at least one step.':'Choose at least one person.','warn'));return}
  box()?.replaceChildren(p('Working out the price…','muted'));const now=JSON.stringify(asked());quoting=setTimeout(async()=>{const r=await post('price',JSON.parse(now));if(!r||!plan||JSON.stringify(asked())!==now)return;quote={for:now,...r};box()?.replaceChildren(...estimate())},350)}
function estimate(){if(!quote)return[];const q=quote;return[q.rows.length?priced(q):p('There is nothing left to do for these people and this period.'),q.rows.length?p(q.unsorted?`A first estimate: ${q.unsorted===q.images?`these ${num(q.images)} images`:`${num(q.unsorted)} of these ${num(q.images)} images`} are in libraries that are not sorted yet. Sorting is free, and then you see the exact price.`:`${num(q.images)} images, ${plural(q.trips,'trip')}. Sorting looks for photos that are alike first, so the exact price is a little lower.`,'muted'):null].filter(Boolean)}
function runs(){const out=[el('h1',{},'Runs')],r=open_();
  if(r)out.push(run(r));
  else if(!crowd){people_();out.push(p('Loading…'))}
  else{plan??=fresh();const redo=()=>{show()},when_=k=>{plan.period=k;if(k==='recent')[plan.since,plan.until]=[H0.recent,''];if(k==='old')[plan.since,plan.until]=['1970-01-01',H0.recent];plan.people=new Set(crowd.filter(c=>c.cloud&&inside(c,plan.since,plan.until)).map(c=>c.id));quote=null;redo()};
    const y=year(H0.recent),chip=(on,t,f)=>{const b=el('button',{type:'button',onclick:f},t);b.setAttribute('aria-pressed',on);return b},day=(k,l)=>el('label',{},l+' ',el('input',{type:'date',id:k,value:plan[k],onchange:e=>{plan[k]=e.target.value;quote=null;ask()}}));
    const tick=(on,title,about,set,off)=>el('label',{className:'pick'},el('input',{type:'checkbox',checked:on,disabled:!!off,onchange:e=>set(e.target.checked)}),el('span',{},title,el('small',{},off||about)));
    const radio=(k,v,title,about,off)=>el('label',{className:'pick'},el('input',{type:'radio',name:k,checked:plan[k]===v,disabled:!!off,onchange:()=>{plan[k]=v;ask()}}),el('span',{},title,el('small',{},about)));
    const put=(set,k)=>v=>{v?set.add(k):set.delete(k);ask()},others=[...plan.people].filter(i=>i!==H0.user&&!(crowd.find(c=>c.id===H0.user)?.partners||[]).includes(i)).length;
    out.push(el('div',{className:'plan'},el('div',{},
      el('h2',{},'Which photos?'),el('div',{className:'chips'},chip(plan.period==='recent',`${y} until now`,()=>when_('recent')),chip(plan.period==='old',`Before ${y}`,()=>when_('old')),chip(plan.period==='own',PERIODS.own,()=>when_('own'))),plan.period==='own'?el('div',{className:'row',style:'margin-top:8px'},day('since','From'),day('until','up to')):null,p('A trip belongs to the day it began.','muted'),
      el('h2',{},'Whose?'),...crowd.filter(c=>c.images).map(c=>{const n=inside(c,plan.since,plan.until);return tick(plan.people.has(c.id),c.name,`${plural(n,'image')} in this period`+(c.sorted&&c.since<=plan.since?', sorted':', not sorted yet'),put(plan.people,c.id),!c.cloud?'Said no to the cloud':!n?'No images in this period':'')})),
    el('div',{},el('h2',{},'What should happen?'),tick(plan.steps.has('score'),'Score photos','Quality and feeling of the best frame of each view. It decides what goes into an album.',put(plan.steps,'score'),H0.scoring?'':'Switched off in the settings'),tick(plan.steps.has('label'),'Label occasions','What was done and seen, from one contact sheet for each occasion.',put(plan.steps,'label')),tick(plan.steps.has('write'),'Write titles and captions','Needs labels. The best writer works on special trips only.',put(plan.steps,'write')),
      el('h2',{},'Who looks first?'),radio('look',false,'Nobody','Contact sheets go at once. What the privacy filter holds back never goes, but it can miss something.'),radio('look',true,'I look at each contact sheet','You can only look at photos you can open in Immich.'+(others?` ${plural(others,'person').replace('persons','people')} chosen here do not share theirs with you, so their sheets would wait for ever.`:'')),
      el('h2',{},'How long may it take?'),radio('way','now','Now','The answers come within seconds.'),radio('way','later','By tomorrow','Cheaper where a provider offers it. Not built yet: the price is shown for comparison.',true),
      el('h2',{},'What it costs'),el('div',{id:'quote'},...estimate()),el('div',{className:'row',style:'margin-top:14px'},el('button',{type:'button',className:'go',onclick:async()=>{if(await act({do:'new',scope:asked()})){plan=quote=null}}},'Sort and show the exact price')),p('Free. Nothing is sent yet.','muted'))));
    if(!quote||quote.for!==JSON.stringify(asked()))setTimeout(ask)}
  const old=H0.runs.filter(x=>x!==r);if(old.length)out.push(el('h2',{},'Earlier runs'),table(['Started','Period','People','How it ended','Done','Failed','Spent'],old.map(x=>[when(x.asked_at),span(x.since,x.until),String(x.people.length),NAMES[x.state]+(x.problem?`: ${x.problem}`:''),num(x.steps.reduce((a,s)=>a+s.done,0)),num(x.steps.reduce((a,s)=>a+s.failed,0)),usd(x.spent)]),4));
  return out}

async function people_(){const r=await fetch('people').then(r=>r.ok?r.json():null).catch(()=>null);if(r){crowd=r;if(tab==='people'||tab==='runs')show()}}
function people(){const out=[el('h1',{},'People')];if(!crowd){people_();return[...out,p('Loading…')]}
  out.push(p('How far each library is. You see numbers here, never pictures of others.','muted'),table(['Name','Images','Sorted','Kept','Trips','Scored','Labelled','Cloud'],crowd.map(c=>[c.name,num(c.images),c.sorted?`since ${year(c.since||H0.recent)}`:'not yet',num(c.kept),num(c.trips),num(c.scored),num(c.labelled),c.cloud?(c.said?'yes':'yes, by default'):(c.said?'no':'no, by default')])),
    p('Kept: what is left once received pictures, papers, private ones and repeated frames are out. Labelled: occasions.','muted'));return out}

function spending(){const a=H0.auto,E={budget:H0.budget,auto:a?{...a}:null},body=el('div'),n=(id,v,set)=>el('input',{type:'number',id,min:0,step:1,value:v,oninput:e=>set(+e.target.value)});
  const draw=()=>body.replaceChildren(...[el('div',{className:'row',style:'margin:10px 0'},el('label',{htmlFor:'budget'},el('b',{},'Budget for everything together: $')),n('budget',E.budget,v=>{E.budget=v}),el('span',{className:'muted'},`${usd(H0.spent)} is spent already`)),
    el('label',{className:'pick'},el('input',{type:'checkbox',checked:!!E.auto,onchange:e=>{E.auto=e.target.checked?{usd:5,to:H0.to,unseen:!H0.look_first,since:H0.recent}:null;draw()}}),el('span',{},'Work on new photos by itself',el('small',{},'Off: only runs you start cost anything. On: new trips are scored, labelled and described as they come.'))),
    E.auto?el('div',{className:'row',style:'margin:4px 0 4px 26px'},el('label',{htmlFor:'monthly'},'At most a month: $'),n('monthly',E.auto.usd,v=>{E.auto.usd=v})):null,
    E.auto?el('label',{className:'pick',style:'margin-left:26px'},el('input',{type:'checkbox',checked:E.auto.unseen,onchange:e=>{E.auto.unseen=e.target.checked}}),el('span',{},'Contact sheets go without anybody looking first',el('small',{},`To ${list(H0.to.map(nice))}. Otherwise each one waits under Quick look.`))):null,
    el('p',{},el('button',{type:'button',className:'go',onclick:async()=>{if(E.auto)E.auto.to=H0.to;const r=await post('spending',E);if(r){H0=r;say('Saved.');show()}}},'Save'))].filter(Boolean));draw();return[el('h2',{},'Money, and work by itself'),body]}
