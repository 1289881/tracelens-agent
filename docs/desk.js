'use strict';
(() => {
  const routes = {analysis:'经营分析', order:'订单查询', knowledge:'知识检索',
    handoff:'人工转接', tickets:'工单查询', clarify:'需要确认'};
  const display = {get_order_detail:'订单详情', get_logistics:'查询物流', get_refund_status:'退款进度',
    search_knowledge:'知识库检索',create_ticket:'创建工单',list_tickets:'查询工单'};
  const presets = [
    ['trend','分析销售变化','近 7 天净销售额趋势'],
    ['ticket','跟进订单退款','查询订单 TL1002'],
    ['db','查询物流进度','查询订单 TL1001'],
    ['info','检索售后政策','退货运费谁承担？']
  ];
  let agentWorker, busy=false, operator='', scripted=[], turns=0;
  const initPrompt=offline?'选择一段已保存的多轮对话。每次点击下方的追问可回放下一步。':
    '可以接着上一轮追问。试试先查一笔订单，再问“它的退款进度呢？”';
  const msg = text=>{
    $('#chat-status').hidden=!text;
    $('#chat-status').textContent=text||'';
  };
  const opts=local ? (local.graph?'LangGraph':'本机运行') : offline?'离线回放':'浏览器运行';
  $('#backend').textContent=opts;
  $('#hint').textContent=offline?'回放来自模拟订单的执行记录':local?.model?'模型会收到提问、分析汇总或检索到的文档片段':
    local?'对话仅在本机处理':'首次运行需加载 Python 与 SQLite';
  $('#scope').textContent=local?.custom?'当前使用自定义 CSV。由于缺少账户归属信息，已关闭订单详情与物流工具。':
    '演示账号可查 TL1001、TL1002、TL1003。物流、售后与知识条款均为模拟数据。'+
    (local?'工单在本机处理。':'网页仅模拟接单与回复，刷新页面后清空。');
  if(offline){
    $('#composer').hidden=true;
    $('#escalate').hidden=true;
    $('#sources').hidden=true;
    $('#tickets').hidden=true;
  }

  function workerRequest(body){
    return new Promise((resolve,reject)=>{
      agentWorker??=new Worker('worker.js');
      const timer=setTimeout(fail,90000);
      function fail(){
        clearTimeout(timer);
        agentWorker.terminate();
        agentWorker=null;
        reject(Error('浏览器环境加载失败。请检查网络，或下载项目在本地运行。'));
      }
      agentWorker.onerror=fail;
      agentWorker.onmessage=e=>{
        if(e.data.status==='error')return fail();
        clearTimeout(timer);
        resolve(e.data);
      };
      agentWorker.postMessage(body);
    });
  }
  let pending=Promise.resolve();
  function request(body){
    const job=pending.then(async()=>{
      let data;
      if(local){
        const response=await fetch('/desk',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify(body)});
        data=await response.json();
      }else data=await workerRequest(body);
      if(data.error)throw Error(data.error);
      return data;
    });
    pending=job.catch(()=>{});
    return job;
  }

  function welcome(){
    turns=0;
    scripted=[];
    $('#turns').innerHTML='<div class="welcome"><div class="avatar">'+icon('spark')+'</div>'+
      '<h2>从一个业务问题开始</h2><p>'+initPrompt+'</p><div class="starters">'+
      presets.map(([key,name,question],i)=>offline&&i===3||local?.custom&&[1,2].includes(i)?'':
        '<button data-case="'+i+'"><span>'+icon(key)+'</span><strong>'+name+
        '</strong><small>'+question+'</small>'+icon('next')+'</button>').join('')+'</div></div>';
    $$('.starters button').forEach(b=>b.onclick=()=>{
      const i=Number(b.dataset.case);
      if(offline)scripted=[...DEMO.replays[i]];
      ask(presets[i][2]);
    });
    $('#suggestions').innerHTML='';
    $('#slots').innerHTML='<p>对话开始后，这里会显示当前指标、时间窗口和最近查询的订单。</p>';
    $('#calls').innerHTML='<p>每轮都会显示使用的工具。点击工具可查看参数和返回值。</p>';
    msg('');
  }
  function updateSide(r){
    const memory=Object.entries(r.memory);
    $('#slots').innerHTML=memory.length?memory.map(([k,v])=>'<div class="slot"><span>'+escape(k)+
      '</span><b>'+escape(v)+'</b></div>').join(''):'<p>当前没有引用订单或分析指标。</p>';
    $('#calls').innerHTML='<div class="call-meta">'+escape(routes[r.route])+' · '+r.steps.length+' 次调用'+
      (r.elapsed==null?'':' · '+r.elapsed+' ms')+
      ((r.total_tokens??r.report?.total_tokens)?' · '+(r.total_tokens??r.report.total_tokens)+' tokens':'')+'</div>'+
      (r.resolved&&r.resolved!==r.question?'<p class="resolved">补全问题<br>'+escape(r.resolved)+'</p>':'')+
      r.steps.map((s,i)=>'<button class="call"><span>'+escape(s.title||display[s.tool]||s.tool)+
        '<small>'+escape(s.tool)+'</small></span>'+icon('next')+'</button>').join('')+
      (!r.steps.length?'<p>本轮没有执行数据操作。</p>':'');
    $$('#calls .call').forEach((btn,i)=>btn.onclick=()=>{
      const s=r.steps[i];
      dialog('<h2>'+escape(s.tool)+'</h2><h3>调用参数</h3><pre>'+json(s.args||{})+'</pre>'+
        (s.sql?'<h3>SQL 与参数</h3><pre class="sql">'+escape(s.sql)+'\n'+json(s.params)+'</pre>':'')+
        '<h3>返回结果</h3><pre>'+json(s.result||s.error)+'</pre>');
    });
  }
  function present(r){
    if(!turns)$('#turns').replaceChildren();
    turns++;
    const article=document.createElement('article');
    article.className='exchange';
    const card=r.fields?'<dl class="order-card">'+Object.entries(r.fields).map(([k,v])=>
      '<div><dt>'+escape(k)+'</dt><dd>'+escape(v)+'</dd></div>').join('')+'</dl>':'';
    const cites=r.sources?.length?'<button class="source-ref">'+icon('info')+escape(r.sources[0].source)+
      ' · '+escape(r.sources[0].section)+icon('next')+'</button>':'';
    article.innerHTML='<div class="bubble">'+escape(r.question)+'</div><div class="assistant-row"><span class="avatar">'+
      icon('spark')+'</span><div><div class="assistant-id">TraceLens <small>'+escape(routes[r.route])+'</small></div>'+
      '<p>'+escape(r.answer)+'</p>'+card+cites+
      (r.ticket&&!offline?'<button class="view-ticket">查看工单 '+icon('next')+'</button>':'')+
      (r.report?'<button class="view-report">打开完整图表 '+icon('trend')+'</button>':'')+
      '</div></div>';
    const source=article.querySelector('.source-ref');
    if(source)source.onclick=()=>dialog('<h2>引用与检索结果</h2><p>回答引用首个片段。其余结果仅供比对，分数用于排序。</p>'+
      r.sources.map((s,i)=>'<h3>'+(i+1)+' · '+escape(s.source)+' / '+escape(s.section)+'</h3>'+
        '<p>'+escape(s.text)+'</p><p class="meta">段落 '+s.chunk+' · 得分 '+s.score+'</p>').join(''));
    const ticket=article.querySelector('.view-ticket');
    if(ticket)ticket.onclick=()=>showQueue();
    const report=article.querySelector('.view-report');
    if(report)report.onclick=()=>{
      if(live)return;
      $('#question').value=r.report.question;
      $('#mode').textContent='对话分析 · '+opts;
      notice('');
      $$('#prompts button').forEach(b=>b.classList.remove('chosen'));
      location.hash='analysis';
      render(r.report);
      requestAnimationFrame(plot);
    };
    $('#turns').appendChild(article);
    $('#turns').scrollTop=$('#turns').scrollHeight;
    const follow=offline?(scripted.length?[scripted[0].question]:[]):r.follow;
    $('#suggestions').innerHTML=follow.map(q=>'<button>'+escape(q)+'</button>').join('')+
      (offline&&!follow.length?'<button>查看其他对话</button>':'');
    $$('#suggestions button').forEach(b=>b.onclick=()=>offline&&!scripted.length?welcome():ask(b.textContent));
    updateSide(r);
  }
  function lock(value){
    busy=value;
    $$('#assistant button, #assistant input').forEach(b=>b.disabled=value);
  }
  async function ask(question){
    if(busy||!question.trim())return;
    lock(true);
    msg(local?'正在执行工具…':agentWorker||offline?'正在处理…':'首次运行需加载 Python 和 SQLite，请稍候…');
    try{
      const result=offline?scripted.shift():await request({action:'ask',question});
      present(result);
      $('#ask-desk').value='';
      msg('');
    }catch(e){msg(e.message)}
    finally{lock(false)}
  }
  $('#composer').onsubmit=e=>{e.preventDefault();ask($('#ask-desk').value)};
  $('#fresh').onclick=async()=>{
    if(busy)return;
    lock(true);
    try{
      if(!offline)await request({action:'reset'});
      welcome();
      $('#ask-desk').value='';
    }catch(e){msg(e.message)}
    finally{lock(false)}
  };
  $('#escalate').onclick=()=>ask('转人工处理');
  const showError=e=>{
    const target=$('#dialog').open && $('#desk-error');
    if(target)target.textContent=e.message;
    else msg(e.message);
  };
  async function sources(action={action:'sources'}){
    try{
      msg('正在读取知识库…');
      const info=await request(action);
      msg('');
      dialog('<h2>业务知识库</h2><p>内置手册和本次导入的文档共 '+info.passages+
        ' 个片段。导入的内容仅在当前会话中检索，同名文档会更新。</p>'+
        [...info.guides,...info.files].map((name,i)=>'<div class="slot"><span>'+escape(name)+'</span>'+
          (i<info.guides.length?'<small>内置示例</small>':'<button class="remove-doc">移除</button>')+'</div>').join('')+
        '<h3>导入文档</h3><p>支持 UTF-8 编码的 .md 或 .txt，每份最多 20,000 字符，最多 5 份。请勿导入敏感信息。</p>'+
        '<input type="file" id="doc-file" accept=".txt,.md"><p id="desk-error" role="alert"></p>');
      $$('.remove-doc').forEach((b,i)=>b.onclick=()=>sources({action:'remove',name:info.files[i]}));
      $('#doc-file').onchange=async e=>{
        const file=e.target.files[0];
        if(!file)return;
        if(file.size>80000)return showError(Error('文件过大，请使用较短的文档。'));
        try{await sources({action:'upload',name:file.name,text:await file.text()})}
        catch(err){showError(err)}
      };
    }catch(e){msg('');showError(e)}
  }
  $('#sources').onclick=()=>sources();
  async function showQueue(extra={}){
    try{
      msg('正在读取工单…');
      const result=await request({action:'queue',operator,...extra});
      msg('');
      const canReply=result.staff||result.simulate;
      const list=result.tickets.map(t=>'<article class="ticket-box"><div class="row"><b>#'+
        String(t.id).padStart(4,'0')+'</b><span class="tag">'+t.status+'</span></div>'+
        '<p class="ticket-summary">'+escape(t.summary)+'</p>'+
        (t.reply?'<p class="ticket-reply">客服回复 · '+escape(t.reply)+'</p>':
          !canReply?'':t.status==='待接单'?'<button class="primary claim" data-id="'+t.id+'">接单</button>':
          '<textarea maxlength="500" aria-label="人工回复" placeholder="填写处理结果"></textarea>'+
          '<button class="primary reply" data-id="'+t.id+'">发送回复</button>')+'</article>').join('');
      dialog('<h2>工单中心</h2><div class="row queue-top"><span class="tag">'+
        (result.staff?'本机客服 · 全部会话':result.simulate?'浏览器模拟 · 仅当前会话':'我的工单')+
        '</span><button id="refresh-tickets">刷新</button></div><p>'+
        (result.simulate?'可在这里模拟接单和回复。不会联系真实客服，刷新网页后工单清空。':
         result.staff?'回复会出现在对应客户的工单中。':'客服接单后，点击刷新查看回复。')+'</p>'+
        (list||'<p class="empty-tickets">暂无工单。在对话中选择“转人工”可创建工单。</p>')+
        (result.simulate?'':result.staff?'<button id="leave-staff">退出客服视图</button>':
          '<h3>客服入口</h3><form id="staff-login"><input type="password" autocomplete="off" required placeholder="本地终端显示的客服口令"><button>进入</button></form>')+
        '<p id="desk-error" role="alert"></p>');
      $('#refresh-tickets').onclick=()=>showQueue();
      if($('#staff-login'))$('#staff-login').onsubmit=e=>{
        e.preventDefault();operator=$('#staff-login input').value;showQueue();
      };
      if($('#leave-staff'))$('#leave-staff').onclick=()=>{operator='';showQueue()};
      $$('.claim').forEach(b=>b.onclick=()=>showQueue({action:'claim',id:+b.dataset.id}));
      $$('.reply').forEach(b=>b.onclick=()=>showQueue({action:'reply',id:+b.dataset.id,reply:b.previousElementSibling.value}));
    }catch(e){if(e.message.includes('口令'))operator='';msg('');showError(e)}
  }
  $('#tickets').onclick=()=>showQueue();
  const assessment=DEMO.dialogues;
  const passed=assessment.filter(a=>a.passed).length;
  const summary=document.createElement('article');
  summary.className='card dialogue-evals';
  summary.innerHTML='<div class="panel-title">多轮对话评测<span class="pill">'+passed+' / '+assessment.length+' 通过</span></div>'+
    '<p class="note">每组从空白会话开始，依次执行问题，再检查末轮意图、工具和结果。点击场景查看具体断言。</p>'+
    '<div class="scenarios">'+assessment.map(item=>'<button>'+icon('chat')+escape(item.name)+icon('next')+'</button>').join('')+'</div>';
  $('#evaluation .heading').after(summary);
  summary.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{
    const item=assessment[i];
    dialog('<h2>'+escape(item.name)+'</h2><h3>对话顺序</h3><ol>'+
      item.questions.map(q=>'<li>'+escape(q)+'</li>').join('')+'</ol><h3>预期工具与结果</h3><p>'+
      escape(item.tool)+' · '+escape(item.expected)+'</p><h3>检查项</h3><pre>'+json(item.checks)+'</pre>');
  });
  window.addEventListener('resize',()=>{if(turns)$('#turns').scrollTop=$('#turns').scrollHeight});
  welcome();
})();
