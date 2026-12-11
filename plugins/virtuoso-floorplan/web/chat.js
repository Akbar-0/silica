"use strict";
globalThis.FloorplanChat = function ({snapshot, applyAnswer, canApply, renderStatus}) {
  const storageKey="virtuoso-floorplan:pending:"+FLOORPLAN_DATA.revision;
  let pending=null, timer=null, status="";
  try {pending=JSON.parse(sessionStorage.getItem(storageKey));} catch { /* session only */ }
  function persist() {
    try {
      if(pending)sessionStorage.setItem(storageKey,JSON.stringify(pending));
      else sessionStorage.removeItem(storageKey);
    } catch { /* Still usable until this tab is closed. */ }
  }
  function show(text) {status=text;renderStatus();}
  function finish(text) {
    clearTimeout(timer);pending=null;persist();show(text);
  }
  function later(ms=700) {clearTimeout(timer);timer=setTimeout(poll,ms);}
  async function api(path,body) {
    const options={cache:"no-store",signal:AbortSignal.timeout(6000)};
    if(body!==undefined) {
      options.method="POST";options.headers={"Content-Type":"application/json","X-Floorplan":"1"};
      options.body=JSON.stringify(body);
    }
    const res=await fetch("/api/"+path,options);
    if(!res.ok)throw Object.assign(Error("请求失败 · "+res.status),{status:res.status});
    return res.json();
  }
  async function poll() {
    const job=pending;
    if(!job)return;
    try {
      // A repeated POST with the same id is safe, including after a lost reply.
      const res=job.sent?await api("requests/"+job.id):await api("requests",{id:job.id,snapshot:job.snapshot});
      if(pending!==job)return;
      job.sent=true;persist();
      if(job.cancel) {
        await api("requests/"+job.id+"/cancel",{});
        if(pending===job)finish("请求已取消");
        return;
      }
      if(res.status==="ready") {
        if(!canApply()){later();return;}
        const result=applyAnswer(job.snapshot,res.answer);
        finish(result);return;
      }
      if(res.status==="cancelled"){finish("请求已取消");return;}
      show(res.status==="thinking"?"GPT 正在思考…":"已排队 · 等待当前聊天接收");later();
    } catch(e) {
      if(pending!==job)return;
      if(e.status===404 && job.sent){finish("服务中已找不到此请求，可重新提交");return;}
      if([400,403,413].includes(e.status)){finish(e.message);return;}
      show("协作服务连接中 · 正在重试");later(2200);
    }
  }
  return {
    get pending(){return Boolean(pending);},
    get status(){return status;},
    start(){if(pending){show("正在恢复排布请求…");later(0);}},
    submit(){
      if(pending)return;
      if(!["127.0.0.1","localhost"].includes(location.hostname) || location.protocol!=="http:"){
        show("协作版需要本机服务，请使用 serve 输出的本机地址。");return;
      }
      pending={id:crypto.randomUUID(),snapshot:snapshot(),sent:false,cancel:false};
      persist();show("正在提交当前布局…");later(0);
    },
    cancel(){
      if(!pending)return;
      pending.cancel=true;persist();show("正在取消请求…");
      // An in-flight poll will see the flag; a scheduled poll runs shortly.
    }
  };
};
