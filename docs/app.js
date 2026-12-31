'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const paths = {
  chat:'M4 4h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4v-4a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2M7 9h10M7 13h6',
  ticket:'M3 5h18v5a2 2 0 0 0 0 4v5H3v-5a2 2 0 0 0 0-4zM15 6v2m0 3v2m0 3v2',
  plus:'M4 12h16M12 4v16',
  headphones:'M3 15v-3a9 9 0 1 1 18 0v4M3 12h4v7H5q-2 0-2-2zM21 12h-4v7h2q2 0 2-2zM19 19l-3 3h-4',
  panels:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  checklist:'M8 5H4v16h16V5h-4M8 3h8v4H8zM8 14l3 3 5-6',
  code:'M8 6l-6 6 6 6m8-12 6 6-6 6M14 4l-4 16',
  external:'M6 18 18 6M7 6h11v11',
  spark:'M10 3q0 9-8 10 8 1 8 9 1-8 9-9-8-1-9-10M19 1v7m-3.5-3.5h7',
  arrow:'M4 12h16m-6-6 6 6-6 6',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 5 2c-2 1-2 2-2 3m0 3h.01',
  close:'M5 5l14 14M5 19 19 5',
  db:'M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0m0 0v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v6h16v-6',
  trace:'M3 3h6v6H3zM15 15h6v6h-6zM6 9v6q0 3 3 3h6M9 6h6q3 0 3 3v2',
  compare:'M4 8h16l-4-4M20 16H4l4 4',
  breakdown:'M4 20v-8m8 8V4m8 16V9',
  drill_down:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6M7 10h6m-3-3v6',
  trend:'M3 3v17h18M6 14l5-5 4 3 6-7',
  finish:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6zM8 12l3 3 5-6',
  next:'M9 5l7 7-7 7',
  info:'M4 4h6l2 2 2-2h6v16h-6l-2 2-2-2H4zM12 6v16',
};
const icon = key => '<svg aria-hidden="true" viewBox="0 0 24 24" class="icon"><path d="'+paths[key]+'"/></svg>';
for (const i of $$('[data-icon]')) i.innerHTML=icon(i.dataset.icon);
const escape = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const json = obj => escape(JSON.stringify(obj,null,2));
const local = window.LOCAL;
const offline = location.protocol==='file:';
const db = local || DEMO;
const format = (v,metric,sign=false) => (sign && v ? (v>0?'+':'−'):'') + (metric==='orders'
  ? Math.abs(v).toLocaleString('en-US') : '¥'+(Math.abs(v)/100).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}));
const pct = n => n==null?'无基数':(n>0?'+':'')+n.toFixed(2)+'%';
const tone = n => n<0?'down':n>0?'up':'';
const date = d => d.slice(5).replace('-', '/');
const labels = ['销售额归因','退款异常','订单量拆解','支付趋势'];
const choices = DEMO.reports.map(r=>r.question);
let current, data, worker, live=false;
$('#dataset').innerHTML=icon('db')+'<b>'+(db.custom?'本地订单':'模拟订单')+'</b>'+db.count.toLocaleString('en-US')+' 行 <span class="sep"></span>'+db.start+' 至 '+db.end;
$('#prompts').innerHTML=labels.map((q,i)=>'<button title="'+escape(choices[i])+'">'+q+'</button>').join('');
$$('#prompts button').forEach((b,i)=>b.onclick=()=>{$('#question').value=choices[i];analyze(false)});
if(offline){
  $('#question').readOnly=true;
  $('#submit').innerHTML='在线提问 '+icon('external');
  $('#submit').classList.add('online');
  $('h1').textContent+=' · 离线回放';
}
$('#query').onsubmit=e=>{
  e.preventDefault();
  if(offline)window.open('https://1289881.github.io/tracelens-agent/','_blank','noopener');
  else analyze(true);
};
$('#close').onclick=()=>$('#dialog').close();
$('#dialog').onclick=e=>{if(e.target===$('#dialog'))$('#dialog').close()};
function dialog(html){
  $('#details').innerHTML=html;
  $('#dialog').showModal();
  $('#dialog').scrollTop=0;
}
$('#help').onclick=()=>dialog('<h2>提问指南</h2><p>每次分析一个全店指标，支持净销售额、支付金额、订单量、退款金额。可按渠道或品类拆分，询问原因时继续下钻。</p>'+
  '<h3>时间范围</h3><p>支持最近 7、14 或 28 天，与紧邻的前一等长周期比较。默认从数据末日往前数 7 天。暂不支持自定义筛选、预测和明细查询。</p>'+
  '<h3>可以这样问</h3><p>近 14 天按渠道拆解退款金额<br>近 7 天订单量的每日趋势如何？</p>'+
  '<h3>运行模式</h3><p>'+(offline?'离线回放内置四个案例和评测报告。自定义提问请使用网页或本地 Python 服务。':local?(local.model?'已启用模型规划，问题和工具聚合结果会发送至已配置的服务。':'当前使用离线规则规划。'):
  '示例按钮回放已保存的执行记录。点击“开始分析”会在浏览器中运行 Python 和 SQLite，首次运行需联网加载 Pyodide。网页使用规则规划，模型调用请在本地启用。')+'</p>');
function navigate(){
  const test=location.hash==='#eval';
  const talk=location.hash==='#assistant';
  $('#assistant').hidden=!talk;
  $('#workspace').hidden=test||talk;
  $('#evaluation').hidden=!test;
  $('#talk').classList.toggle('on',talk);
  $('#home').classList.toggle('on',!test&&!talk);
  $('footer').hidden=talk;
  $('#test').classList.toggle('on',test);
  if(!test && data) plot();
}
onhashchange=navigate;

function browserRun(question){
  return new Promise((resolve,reject)=>{
    worker ??= new Worker('worker.js');
    const timer=setTimeout(fail,90000);
    function fail(){
      clearTimeout(timer);
      worker.terminate();worker=null;
      reject(Error('未能加载浏览器运行环境，请检查网络连接。你仍可点击上方示例，或下载项目在本地运行。'));
    }
    worker.onerror=fail;
    worker.onmessage=e=>{
      if(e.data.status==='error') return fail();
      clearTimeout(timer);
      resolve(e.data);
    };
    worker.postMessage(question);
  });
}
function notice(text){
  $('#message').hidden=!text;
  $('#message').textContent=text||'';
}
async function analyze(force){
  if(live)return;
  const q=$('#question').value.trim();
  if(!q)return notice('请输入问题。');
  live=true;
  const controls=$$('#query button, #query input, #prompts button');
  controls.forEach(b=>b.disabled=true);
  $('#report').replaceChildren(); data=null;
  $('#mode').textContent='';
  $$('#prompts button').forEach((b,i)=>b.classList.toggle('chosen',choices[i]===q));
  try{
    let report;
    if(local){
      notice(local.model?'正在调用模型和分析工具…':'正在执行本地查询…');
      const response=await fetch('/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})});
      if(!response.ok)throw Error('无法完成分析，请检查问题长度和本地服务。');
      report=await response.json();
    }else if(!force && choices.includes(q)){
      report=DEMO.reports[choices.indexOf(q)];
    }else{
      if(location.protocol==='file:')throw Error('请通过 GitHub Pages 或本地启动脚本运行自定义问题。预设案例仍可直接查看。');
      notice(worker?'正在浏览器内运行分析…':'首次运行需加载 Python 与 SQLite，请稍候…');
      report=await browserRun(q);
    }
    $('#mode').textContent=local?(local.model?'模型规划 · 本机服务':'规则规划 · 本机服务'):force?'规则规划 · 浏览器运行':'规则规划 · 示例回放';
    if(report.status!=='ok'){
      notice(report.message);
      if(report.trace.length)showTraceOnly(report);
      return;
    }
    notice('');
    render(report);
  }catch(err){notice(err.message)}
  finally{live=false;controls.forEach(b=>b.disabled=false)}
}
function showTraceOnly(report){
  const button=document.createElement('button');
  button.textContent='查看停止前的执行记录';
  button.style.marginTop='14px';
  button.onclick=()=>dialog('<h2>执行记录</h2><pre>'+json(report.trace)+'</pre>');
  $('#report').appendChild(button);
}
function openStep(id){
  const s=current.trace.find(t=>t.id===id);
  dialog('<h2>'+s.id+' · '+s.title+'</h2><p><code>'+escape(s.tool)+'('+escape(JSON.stringify(s.args))+')</code></p>'+
    '<h3>执行 SQL</h3><pre class="sql">'+escape(s.sql)+'</pre>'+
    '<h3>参数绑定</h3><pre>'+json(s.params)+'</pre>'+
    '<h3>返回结果</h3><p>金额字段单位为分，订单量单位为单，pct 单位为 %。</p><pre>'+json(s.result)+'</pre>');
}
function traceItem(s){
  if(s.error)return '<div class="step"><span class="tab-icon">'+icon('help')+'</span><span><strong>已拒绝调用</strong><small>'+escape(s.error)+'</small></span></div>';
  const r=s.result;
  let detail='';
  switch(s.tool){
    case 'compare':detail=r.label+' · 近 '+r.days+' 天与前 '+r.days+' 天';break;
    case 'breakdown':detail='按'+r.label+'拆分 · '+r.rows.length+' 个分组';break;
    case 'drill_down':detail=s.args.segment+' → '+r.lead;break;
    case 'trend':detail='两期共 '+r.current.length*2+' 个数据点';break;
    case 'finish':detail=Object.keys(r).length+' 项校验全部通过';break;
  }
  return '<button class="step" data-step="'+s.id+'"><span class="tab-icon">'+icon(s.tool)+'</span><span><strong>'+s.title+'<span class="idx">'+s.id+'</span></strong><small>'+escape(detail)+'</small></span>'+icon('next')+'</button>';
}
function download(){
  const blob=new Blob([JSON.stringify(current,null,2)],{type:'application/json'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);a.download='tracelens-'+data.compare.metric+'-'+data.compare.days+'d.json';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
function render(report){
  current=report;
  data=Object.fromEntries(report.trace.filter(s=>s.id).map(s=>[s.tool,s.result]));
  const c=data.compare, m=c.metric;
  const facts=report.facts.map(f=>escape(f.text)+' '+f.refs.map(id=>'<button class="ref" data-step="'+id+'">'+id+'</button>').join('')).join(' ');
  const metrics=[['本期'+c.label,format(c.current,m)],['前期'+c.label,format(c.previous,m)],['环比变化',pct(c.pct),tone(c.delta)]];
  const defs={net:'净销售额 = 支付金额 − 退款金额。',gross:'支付金额为扣除退款前的订单支付总额。',refund:'退款金额按原订单日期归属，包含部分退款。',orders:'每笔订单计一次，含发生退款的订单。'};
  const t=data.trend;
  $('#report').innerHTML=
    '<div class="grid"><div class="stack"><article class="card answer">'+
    '<div class="panel-title"><span>'+icon('spark')+'分析结论</span><button class="minor" id="export">'+icon('download')+'导出 JSON</button></div>'+
    '<h2>'+escape(report.title)+'</h2><div class="facts">'+facts+'</div>'+
    '<div class="metrics">'+metrics.map(([l,v,k])=>'<div><span>'+l+'</span><b class="'+(k||'')+'">'+v+'</b></div>').join('')+'</div></article>'+
    '<article class="card"><div class="panel-title"><span>'+icon('trend')+c.label+'趋势</span>'+
    '<div class="legend"><span><b></b>'+date(c.cut)+' – '+date(c.end)+'</span><span><b></b>'+date(c.start)+' – '+date(t.previous.at(-1).date)+'</span></div></div>'+
    '<div class="plot"></div></article>'+(data.breakdown?'<article class="card" id="impact"></article>':'')+'</div>'+
    '<aside class="side"><article class="card trace"><div class="trace-head"><span>'+icon('trace')+'工具调用轨迹</span><span class="pill">已核验</span></div>'+
    '<p class="summary">'+report.trace.filter(s=>s.id).length+' 次成功调用 · 点击查看 SQL 与结果</p>'+
    '<div class="steps">'+report.trace.map(traceItem).join('')+'</div><div class="trace-foot"><span>'+(report.mode==='model'?'模型规划':'规则规划')+' · 只读查询</span><button id="verify">查看校验项 '+icon('next')+'</button></div></article>'+
    '<article class="card guide"><h3>'+icon('info')+'分析口径</h3><p>'+defs[m]+'按订单日期汇总，比较相邻两个 '+c.days+' 天周期。</p><p>分组贡献反映变动分布。判断原因还需要投放、流量或库存等数据。</p><a class="chat-link" href="#assistant">进入多轮对话 '+icon('arrow')+'</a></article></aside></div>';
  $('#export').onclick=download;
  $('#verify').onclick=()=>dialog('<h2>核验结果</h2>'+Object.keys(data.finish).map(k=>'<p><span class="pill">通过</span>　'+escape(k)+'</p>').join(''));
  $$('[data-step]').forEach(b=>b.onclick=()=>openStep(b.dataset.step));
  if(data.breakdown)impact(false);
  plot();
}
function impact(drill){
  const c=data.compare, group=drill?data.drill_down:data.breakdown;
  const max=Math.max(1,...group.rows.map(r=>Math.abs(r.delta)));
  $('#impact').innerHTML='<div class="panel-title"><span>'+icon('breakdown')+group.label+'变动贡献</span>'+
    (data.drill_down?'<div class="tabs"><button class="'+(!drill?'active':'')+'">全部'+data.breakdown.label+'</button><button class="'+(drill?'active':'')+'">下钻 · '+escape(data.breakdown.lead)+'</button></div>':'')+
    '</div><div class="table-wrap"><table><thead><tr><th>'+group.label+'</th><th>本期</th><th>前期</th><th>变动额</th><th>变动方向</th></tr></thead><tbody>'+
    group.rows.map(r=>'<tr><td>'+escape(r.name)+'</td><td>'+format(r.current,c.metric)+'</td><td>'+format(r.previous,c.metric)+'</td><td class="'+tone(r.delta)+'">'+format(r.delta,c.metric,true)+'</td><td class="barcell"><span class="impact"><b class="'+tone(r.delta)+'" style="width:'+Math.abs(r.delta)/max*50+'%"></b></span></td></tr>').join('')+
    '</tbody></table></div><p class="note">按变动绝对值降序排列。正负变动相抵时，单组贡献可能超过 100%。</p>';
  $$('.tabs button').forEach((b,i)=>b.onclick=()=>impact(i===1));
}
function plot(){
  const box=$('.plot');
  if(!data || !box || !box.clientWidth)return;
  const w=box.clientWidth, h=w<460?186:222;
  const {previous:a,current:b}=data.trend;
  const orders=data.compare.metric==='orders',unit=orders?1:100;
  const values=[...a,...b].map(p=>p.value/unit);
  const raw=Math.max(...values,1)/4, mag=10**Math.floor(Math.log10(raw));
  const step=[1,1.25,1.5,2,2.5,3,4,5,6,8,10].map(v=>v*mag).find(v=>v>=raw);
  const cap=step*4, lo=cap>=100000000?100000000:cap>=10000?10000:1;
  const label=v=>(orders?'':'¥')+Number((v/lo).toFixed(3))+(!v?'':lo===10000?'万':lo===100000000?'亿':'');
  const l=Math.max(...[0,1,2,3,4].map(v=>label(step*v).length))*7+16;
  const top=12,bottom=h-29,right=w-19;
  const x=i=>l+(right-l)*i/(b.length-1);
  const y=v=>bottom-v/cap*(bottom-top);
  const line=seq=>seq.map((p,i)=>(i?'L':'M')+x(i)+' '+y(p.value/unit)).join(' ');
  const marks=Math.ceil((b.length-1)/(w<450?3:7));
  let svg='<svg role="img" aria-label="本期与前期每日对比" viewBox="0 0 '+w+' '+h+'"><defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#416aff" stop-opacity=".18"/><stop offset="1" stop-color="#416aff" stop-opacity=".015"/></linearGradient></defs>';
  for(let i=0;i<=4;i++){
    const v=i*step;
    svg+='<path d="M'+l+' '+y(v)+'H'+right+'" stroke="#e2e8f3" stroke-dasharray="4 4"/><text x="'+(l-10)+'" y="'+(y(v)+4)+'" text-anchor="end">'+label(v)+'</text>';
  }
  svg+='<path d="'+line(b)+'L'+right+' '+bottom+'H'+l+'Z" fill="url(#fill)"/>';
  for(const [seq,col] of [[a,'#9baecb'],[b,'#3059ed']]){
    svg+='<path d="'+line(seq)+'" fill="none" stroke="'+col+'" stroke-linejoin="round" stroke-width="'+(seq===a?'2.2" stroke-dasharray="6 5':'2.8')+'"/>';
    if(seq.length<=14)svg+=seq.map((p,i)=>'<circle cx="'+x(i)+'" cy="'+y(p.value/unit)+'" r="3.6" stroke="'+col+'" stroke-width="2" fill="white"/>').join('');
  }
  b.forEach((p,i)=>{
    if((i%marks===0 && b.length-1-i>=marks)||i===b.length-1)svg+='<text x="'+x(i)+'" y="'+(h-5)+'" text-anchor="middle">'+date(p.date)+'</text>';
  });
  box.innerHTML=svg+'</svg><div class="tooltip" hidden></div>';
  const tip=$('.tooltip');
  box.onpointermove=e=>{
    const i=Math.min(b.length-1,Math.max(0,Math.round((e.clientX-box.getBoundingClientRect().left-l)/(right-l)*(b.length-1))));
    tip.hidden=false;
    tip.innerHTML=[b[i],a[i]].map(p=>date(p.date)+'　'+format(p.value,data.compare.metric)).join('<br>');
    tip.style.left=Math.max(0,Math.min(x(i)-65,w-tip.offsetWidth))+'px';
  };
  box.onpointerleave=()=>tip.hidden=true;
}
window.addEventListener('resize',plot);
function evaluations(){
  const rows=DEMO.results, ok=rows.filter(r=>r.passed).length, clarify=rows.filter(r=>r.status==='clarify').length;
  $('#evaluation').innerHTML='<div class="heading"><h1>回归评测报告</h1><span class="tag">规则规划 · 模拟订单</span></div>'+
    '<article class="card"><div class="metrics"><div><span>用例通过</span><b>'+ok+' / '+rows.length+'</b></div><div><span>完成分析</span><b>'+(rows.length-clarify)+' 题</b></div><div><span>要求澄清</span><b>'+clarify+' 题</b></div></div>'+
    '<p class="eval-info">离线规则与固定样本的回归结果，仅用于检查代码变更。未评测真实大模型。点击问题查看断言或用命令 python -m evals.run 复现。</p>'+
    '<div class="table-wrap"><table><thead><tr><th>ID</th><th>测试问题</th><th>行为</th><th>断言</th><th>结果</th></tr></thead><tbody>'+
    rows.map(r=>'<tr><td>'+String(r.id).padStart(2,'0')+'</td><td><button>'+escape(r.question)+'</button></td><td>'+(r.status==='ok'?'分析':'澄清')+'</td><td>'+Object.keys(r.checks).length+'</td><td class="'+(r.passed?'up':'down')+'">'+(r.passed?'通过':'未通过')+'</td></tr>').join('')+
    '</tbody></table></div></article>';
  $$('#evaluation td button').forEach((btn,i)=>btn.onclick=()=>{
    const r=rows[i];
    dialog('<h2>用例 '+r.id+' · '+escape(r.question)+'</h2><h3>断言</h3><pre>'+json(r.checks)+'</pre><h3>预期值</h3><pre>'+json(r.expected)+'</pre><p>金额单位为分，订单量单位为单。</p>');
  });
}
evaluations();
navigate();
$('#question').value=choices[0];
if(local?.model){
  notice('已启用模型规划。提交问题或点击示例后，将向已配置的模型服务发送问题和工具聚合结果。');
}else analyze(false);
