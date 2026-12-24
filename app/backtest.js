// Daily, long-only strategy lab. The build inlines this file inside the app closure.
const BacktestLab = makeBacktestLab();
function makeBacktestLab(){
const rules = {
  SMA:["Simple moving average","Buy while the fast average is above the slow one. Exit when it falls to or below it.",["Fast",10],["Slow",30]],
  EMA:["Exponential moving average","Like SMA, with more weight on recent closes. Buy above the slow average and exit when the fast line loses its lead.",["Fast",12],["Slow",26]],
  RSI:["Relative strength index","Buy when Wilder RSI is at or below the lower threshold. Exit at or above the upper threshold. A weak stock can stay oversold.",["Period",14],["Buy ≤",30],["Sell ≥",65]],
  MACD:["Moving average convergence divergence","Buy when fast EMA minus slow EMA exceeds its signal EMA. Exit when it no longer does.",["Fast",12],["Slow",26],["Signal",9]],
  Bands:["Bollinger Bands","Buy below the lower band. Exit at the moving average. Band width uses the population standard deviation of closes.",["Period",20],["Std dev",2]],
  VWAP:["Rolling VWAP · daily proxy","Buy above the volume-weighted typical price (high + low + close divided by three) and exit at or below it. Daily bars cannot reproduce intraday VWAP.",["Period",20]],
  ATR:["Average true range","Buy above the EMA plus a multiple of Wilder ATR. Exit below the EMA. True range includes overnight gaps.",["Period",14],["ATR multiple",1.5]],
  Breakout:["Support & resistance","Buy a close above the prior window’s highest high. Exit below the prior lowest low. False breakouts can trigger quick losses.",["High days",20],["Low days",10]],
  Candle:["Engulfing candles","Buy when a green body covers the previous red body. Exit on the reverse pattern. Minimum body size is measured against the open.",["Min body %",0]]
};
const defaults = Object.fromEntries(Object.entries(rules).map(([k,v])=>[k,v.slice(2).map(x=>x[1])]));
const initial={capital:100000,size:100,stop:8,target:16,fee:0.12,slip:0.05,volume:0,inflation:5};
const examples={
  SMA:[[5,20],[20,50]],EMA:[[5,13],[20,50]],RSI:[[7,25,75],[21,40,60]],
  MACD:[[6,13,5],[19,39,9]],Bands:[[10,1.5],[30,2.5]],VWAP:[[5],[50]],
  ATR:[[7,1],[21,2]],Breakout:[[10,5],[55,20]],Candle:[[.5],[1]]
};
// min, max, step, optional quick slider ceiling
const limits={
  capital:[1,1e10,1],size:[1,100,1,100],stop:[0,99,.1,25],target:[0,1000,.1,50],
  fee:[0,10,.001],slip:[0,10,.001],volume:[0,1e12,1],inflation:[0,50,.1]
};
function bounds(k,i){
  if(k==="Candle")return [0,100,.1,5];
  if(k==="RSI"&&i>0)return [0,100,1,100];
  if(["Bands","ATR"].includes(k)&&i===1)return [.1,10,.1,5];
  return [1,500,1,i===1?200:100];
}
function validate(d,bars){
  function check(label,v,[lo,hi,step]){
    if(!Number.isFinite(v)||v<lo||v>hi)return label+" must be between "+lo+" and "+hi+".";
    if(Math.abs(v/step-Math.round(v/step))>1e-6)return label+" uses steps of "+step+".";
  }
  for(const [k,p] of Object.entries(d.params)){
    for(const [i,v] of p.entries()){
      const message=check(k+" "+rules[k][2+i][0],v,bounds(k,i));
      if(message)return message;
    }
    if(["SMA","EMA","MACD"].includes(k)&&p[0]>=p[1])return k+" fast must be below slow.";
    if(k==="RSI"&&p[1]>=p[2])return "RSI buy must be below sell.";
  }
  for(const [k,range] of Object.entries(limits)){
    const message=check(k,d[k],range);
    if(message)return message;
  }
  if(!d.from||!d.to||d.from<bars[0].date||d.to>bars.at(-1).date||
     bars.filter(b=>b.date>=d.from&&b.date<=d.to).length<2)return "Select at least two available trading days.";
}
const sum=a=>a.reduce((s,x)=>s+x,0), mean=a=>sum(a)/a.length;
const sd=a=>{const m=mean(a);return Math.sqrt(mean(a.map(x=>(x-m)**2)))};
const pct=x=>x==null?"—":(100*x).toFixed(2)+"%";
const rupees=new Intl.NumberFormat("en-IN");
const money=x=>"₹"+rupees.format(Math.round(x));
const years=(a,b)=>(Date.parse(b)-Date.parse(a))/31557600000;
function smooth(values,n,alpha=2/(n+1)){
  let value,total=0,count=0;
  return values.map(x=>{
    if(x==null)return null;
    if(++count<=n){total+=x;if(count<n)return null;return value=total/n}
    return value+=alpha*(x-value);
  });
}
function signals(bars,key,[a,b,d]){
  const c=bars.map(x=>x.c),delta=c.map((x,i)=>i?x-c[i-1]:null);
  const rolling=(n,fn)=>c.map((_,i)=>i+1<n?null:fn(c.slice(i+1-n,i+1)));
  let fast,slow;
  if(["SMA","EMA","MACD"].includes(key)){
    const average=n=>key==="SMA"?rolling(n,mean):smooth(c,n);
    fast=average(a);slow=average(b);
    if(key==="MACD"){
      fast=fast.map((x,i)=>slow[i]==null?null:x-slow[i]);slow=smooth(fast,d);
    }
  }
  if(key==="RSI"){
    fast=smooth(delta.map(x=>x==null?null:Math.max(0,x)),a,1/a);
    slow=smooth(delta.map(x=>x==null?null:Math.max(0,-x)),a,1/a);
  }
  if(key==="Bands"){fast=rolling(a,mean);slow=rolling(a,sd)}
  if(key==="ATR"){
    fast=smooth(c,a);
    slow=smooth(bars.map(({h,l},i)=>Math.max(h,c[i-1]??h)-Math.min(l,c[i-1]??l)),a,1/a);
  }
  return bars.map(({o,c:price},i)=>{
    const prev=bars[i-1],x=fast?.[i],y=slow?.[i];
    if(slow && y==null)return null;
    let buy,sell,detail;
    const pair=(label,p,q)=>label+" "+p.toFixed(2)+" / "+q.toFixed(2);
    switch(key){
      case "RSI":{
        const r=x+y?100*x/(x+y):50;
        buy=r<=b;sell=r>=d;detail="RSI "+r.toFixed(2);break;
      }
      case "VWAP":{
        if(i+1<a)return null;
        const window=bars.slice(i+1-a,i+1),v=sum(window.map(t=>t.v*(t.h+t.l+t.c)/3))/sum(window.map(t=>t.v));
        buy=price>v;sell=!buy;detail=pair("Close / VWAP",price,v);break;
      }
      case "Breakout":{
        if(i<Math.max(a,b))return null;
        const hi=Math.max(...bars.slice(i-a,i).map(t=>t.h)),lo=Math.min(...bars.slice(i-b,i).map(t=>t.l));
        buy=price>hi;sell=price<lo;detail=pair("High / low",hi,lo);break;
      }
      case "Candle":
        if(!prev)return null;
        if(Math.abs(price-o)/o*100<a)return {buy:false,sell:false,detail:"Body below minimum"};
        buy=price>o&&prev.c<prev.o&&o<=prev.c&&price>=prev.o;
        sell=price<o&&prev.c>prev.o&&o>=prev.c&&price<=prev.o;
        detail=pair("Open / close",o,price);break;
      case "ATR":buy=price>x+b*y;sell=price<x;detail=pair("EMA / ATR",x,y);break;
      case "Bands":buy=price<x-b*y;sell=price>=x;detail=pair("Lower / mid",x-b*y,x);break;
      default:buy=x>y;sell=!buy;detail=pair(key==="MACD"?"MACD / signal":"Fast / slow",x,y);
    }
    return {buy,sell,detail};
  });
}
function simulate(bars,start,key,params,cfg,series){
  const hold=key==="Hold",sig=series??(hold?[]:signals(bars,key,params));
  const {capital,size,stop,target,volume}=cfg,fee=cfg.fee/100,slip=cfg.slip/100;
  let cash=capital,pos,peak=cash,costs=0,days=0,blocked=0,ready=hold;
  const trades=[],curve=[];
  for(let i=start;i<bars.length;i++){
    const bar=bars[i],prior=bars[i-1],signal=sig[i-1];
    if(signal)ready=true;
    function sell(price,reason){
      const fill=price*(1-slip),net=pos.qty*fill*(1-fee);
      costs+=pos.qty*price-net;cash+=net;
      trades.push({...pos,end:bar.date,exit:fill,reason,pnl:net-pos.cost});
      pos=null;
    }
    if(pos&&signal?.sell)sell(bar.o,"Rule exit");
    else if(!pos && (hold?i===start:signal?.buy)){
      const entry=bar.o*(1+slip),unit=entry*(1+fee),qty=Math.floor(cash*(hold?1:size/100)/unit);
      if(!qty||(!hold&&prior.v<volume))blocked++;
      else{
        const cost=qty*unit;
        cash-=cost;costs+=cost-qty*bar.o;
        pos={qty,cost,entry,date:bar.date,signal:prior?.date,detail:signal?.detail};
      }
    }
    if(pos){
      days++;
      const floor=pos.entry*(1-stop/100),cap=pos.entry*(1+target/100);
      if(!hold&&stop&&bar.o<=floor)sell(bar.o,"Gap stop");
      else if(!hold&&target&&bar.o>=cap)sell(bar.o,"Gap target");
      else if(!hold&&stop&&bar.l<=floor)sell(floor,"Stop");
      else if(!hold&&target&&bar.h>=cap)sell(cap,"Target");
      else if(i===bars.length-1)sell(bar.c,"Period end");
    }
    const value=cash+(pos?pos.qty*bar.c:0);
    peak=Math.max(peak,value);
    curve.push({date:bar.date,value,dd:value/peak-1,close:bar.c,detail:sig[i]?.detail});
  }
  const returns=curve.map((p,i)=>p.value/(curve[i-1]?.value??capital)-1),vol=sd(returns);
  const duration=years(curve[0].date,curve.at(-1).date);
  const jump=bars.find((bar,i)=>i>0&&i>=start&&Math.abs(bar.c/bars[i-1].c-1)>.3);
  return {key,curve,trades,cash,costs,blocked,ready,jump,ret:cash/capital-1,dd:Math.min(...curve.map(p=>p.dd)),
    win:trades.length?trades.filter(t=>t.pnl>0).length/trades.length:null,
    exposure:days/curve.length,vol:vol*Math.sqrt(252),sharpe:vol?mean(returns)/vol*Math.sqrt(252):null,
    cagr:duration>=1?(cash/capital)**(1/duration)-1:null,
    real:cash/(1+cfg.inflation/100)**duration};
}
// Cache one signal series and result per rule. Only changed curves cross the worker boundary.
function createEngine(bars){
  const cache=new Map();
  return cfg=>{
    const {params,...settings}=cfg, sample=bars.filter(b=>b.date<=cfg.to);
    const start=sample.findIndex(b=>b.date>=cfg.from),changed={};
    for(const k of [...Object.keys(rules),"Hold"]){
      const signature=JSON.stringify([params[k],k==="Hold"?
        [cfg.capital,cfg.fee,cfg.slip,cfg.from,cfg.to,cfg.inflation]:settings]);
      const prev=cache.get(k);
      if(prev?.signature===signature)continue;
      const signalKey=JSON.stringify(params[k]);
      const series=prev && prev.signalKey===signalKey?prev.series:k==="Hold"?[]:signals(bars,k,params[k]);
      cache.set(k,{signature,signalKey,series});
      changed[k]=simulate(sample,start,k,params[k],cfg,series);
    }
    return changed;
  };
}
function useSimulation(bars,draft,warning){
  const [snapshot,publish]=l.useState(null),queue=l.useRef(null);
  l.useEffect(()=>{
    let worker,engine,active,pending,frame,disposed=false;
    // At most one operation in flight. Intermediate slider positions can be skipped.
    function finish(changed){
      if(disposed)return;
      const cfg=active;
      active=null;
      publish(prev=>({cfg,results:{...prev?.results,...changed}}));
      if(pending)dispatch();
    }
    function dispatch(){
      active=pending;
      pending=null;
      if(worker)worker.postMessage({cfg:active});
      else frame=requestAnimationFrame(()=>finish(engine(active)));
    }
    function fallback(){
      worker?.terminate();
      worker=null;
      engine=createEngine(bars);
      if(active)frame=requestAnimationFrame(()=>finish(engine(active)));
    }
    try{
      const source="const lab=("+makeBacktestLab.toString()+")();let compute;onmessage=({data})=>{if(data.bars)compute=lab.createEngine(data.bars);else postMessage(compute(data.cfg))}";
      const url=URL.createObjectURL(new Blob([source],{type:"text/javascript"}));
      try{worker=new Worker(url)}finally{URL.revokeObjectURL(url)}
      worker.onmessage=e=>finish(e.data);
      worker.onerror=fallback;
      worker.postMessage({bars});
    }catch{fallback()}
    queue.current=cfg=>{
      pending=cfg;
      if(!active&&pending)dispatch();
    };
    return ()=>{disposed=true;worker?.terminate();cancelAnimationFrame(frame)};
  },[bars]);
  l.useEffect(()=>{queue.current(warning?null:draft)},[draft,warning]);
  return snapshot;
}
const css=`
.bt{--muted:#b0a8c4;--line:#ffffff18;--accent:#c1a1ff;color:#f9f7ff;font-size:14px;line-height:1.5;margin:20px 0 70px;display:grid;grid-template-columns:290px minmax(0,1fr);gap:18px;align-items:start}
.bt section,.bt aside{background:linear-gradient(130deg,#21193299,#100d1be6);border:1px solid var(--line);padding:20px;border-radius:22px;min-width:0}
.bt main{display:grid;gap:16px;min-width:0;grid-template-columns:100%}
.bt h3{font-size:18px;font-weight:700;letter-spacing:-.4px}
.bt .row,.bt nav{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.bt .fields,.bt .metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(74px,1fr));gap:10px;margin:12px 0}
.bt .metrics{grid-template-columns:repeat(4,1fr);margin:0;gap:12px}
.bt .metrics section{padding:15px}
.bt strong{display:block;font-size:clamp(18px,1.6vw,25px);font-weight:650;letter-spacing:-.7px;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.bt small,.bt p,.bt label{font-size:12px;color:var(--muted);display:block}
.bt p{margin:9px 0;line-height:1.65}
.bt input,.bt select,.bt button{border:1px solid var(--line);background:#ffffff06;color:inherit;border-radius:10px;font-size:13px;padding:8px 10px;cursor:pointer;font-weight:550}
.bt input,.bt select{width:100%;min-width:0;display:block;margin-top:5px;color:white;color-scheme:dark;padding:8px 6px}
.bt option{background:#171226}
.bt button:hover,.bt button[aria-pressed=true],.bt tr.selected{background:#9466fa26;color:#d9c4ff;border-color:#ab82fc66}
.bt button.primary{background:#8250e8;color:white;width:100%;margin-top:14px;padding:12px}
.bt .green{color:#59e3bd}.bt .red{color:#ff91ac}.bt .accent{color:var(--accent)}
.bt nav{justify-content:flex-start;gap:5px;margin:12px 0}
.bt summary{cursor:pointer;font-weight:600;padding:11px 0}
.bt details{border-top:1px solid var(--line);margin-top:9px}
.bt .scroll{overflow:auto;max-height:440px}
.bt table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
.bt th,.bt td{text-align:right;white-space:nowrap;border-bottom:1px solid var(--line);padding:11px 9px}
.bt th{font-size:11px;color:var(--muted);background:#1b1628;position:sticky;top:0;z-index:1}
.bt td:first-child,.bt th:first-child{text-align:left}
.bt svg{width:100%;height:245px;touch-action:pan-y;cursor:crosshair}
.bt .kicker{color:var(--accent);letter-spacing:1.5px;text-transform:uppercase;font-size:11px;font-weight:700}
.bt .tune{display:grid;grid-template-columns:1fr 80px;align-items:center;gap:0 12px;margin:8px 0}
.bt .tune input[type=number]{text-align:center;padding:5px;margin:0;background:#af81ff15;color:#e0caff}
.bt input[type=range]{grid-column:1/-1;appearance:auto;accent-color:#b088ff;height:22px;padding:0;margin:2px 0;border:none;background:none}
.bt .quick{display:flex;gap:5px;flex-wrap:wrap;margin:10px 0}
.bt .quick button{font-size:12px;padding:6px 8px;flex:1;white-space:nowrap}
.bt .watch{position:sticky;top:86px;z-index:3;background:#211933;padding:12px;border:1px solid #bb97ff50;border-radius:15px;margin:-6px -6px 14px;box-shadow:0 8px 20px #0003}
.bt .watch button{background:#8250e8;color:white}
.bt button:disabled{opacity:.55;cursor:default}
.bt .pin{background:#ffc9770b;border:1px solid #ffc97742;padding:12px 16px;border-radius:15px}
.bt .gold{color:#ffd189}
.bt{font-variant-numeric:tabular-nums;gap:22px;margin-top:0;grid-template-columns:304px minmax(0,1fr)}
.bt aside,.bt section{border-radius:26px;background:linear-gradient(145deg,#221832b0,#0d0a15d9);border-color:#ffffff1c}
.bt .metrics section{border-radius:20px;padding:16px 18px;background:linear-gradient(145deg,#ffffff0c,#ffffff04)}
.bt .metrics section:first-child{border-color:#ba8aff40;background:linear-gradient(135deg,#8547ee30,#bc66ff08)}
.bt strong{margin:3px 0;font-weight:700}
.bt button,.bt .quick button{border-radius:99px;transition:background-color .14s,border-color .14s,transform .14s}
.bt button:active{transform:scale(.97)}
.bt .watch{background:linear-gradient(115deg,#342052,#1a1029);border-color:#b78aff40;border-radius:19px;margin-bottom:20px;padding:12px 16px}
.bt .watch b{font-size:19px}
.bt .watch button,.bt button.primary,.bt nav button[aria-pressed=true]{background:linear-gradient(115deg,#7837f0,#bd48ec);color:white;border-color:transparent}
.bt nav[aria-label=Strategy]{gap:6px}
.bt nav[aria-label=Strategy] button{padding:9px 4px}
.bt .quick,.bt .plot nav{background:#ffffff06;border:1px solid #ffffff0f;border-radius:22px;padding:3px;gap:2px}
.bt .quick button,.bt .plot nav button{background:none;border-color:transparent;color:var(--muted)}
.bt .quick button[aria-pressed=true],.bt .quick button:hover{background:#ac80ff2b;color:white}
.bt .plot nav{margin:0}.bt .plot nav button[aria-pressed=true]{color:white;background:#8341cf}
.bt .tune input[type=number]{border-radius:12px}
.bt input[type=range]{appearance:none;height:26px;cursor:grab;background:linear-gradient(90deg,#894bff,#d289ff) no-repeat left center / var(--level) 4px,linear-gradient(#ffffff21,#ffffff21) no-repeat center / 100% 4px}
.bt input[type=range]:active{cursor:grabbing}
.bt input[type=range]::-webkit-slider-thumb{appearance:none;width:15px;height:15px;border-radius:50%;background:#fff;border:3px solid #ac74ff;box-shadow:0 0 0 4px #a85bff20}
.bt input[type=range]::-moz-range-thumb{width:10px;height:10px;border-radius:50%;background:white;border:3px solid #ac74ff}
.bt .legend{font-size:12px;margin-top:14px;justify-content:flex-start;gap:8px 18px}
.bt .legend span:before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:currentColor;margin-right:6px}
.bt output{font-weight:650}
.bt time{margin-left:auto;color:var(--muted)}
.bt .axis{display:flex;flex-direction:column;justify-content:space-between;align-items:flex-end;padding:2px 0}
.bt .surface{position:relative;min-width:0;flex:1;height:250px}
.bt canvas{display:block;width:100%;height:100%;touch-action:pan-y;cursor:crosshair}
.bt .cursor{position:absolute;top:0;left:0;height:100%;width:1px;background:#d4bfff57;pointer-events:none;will-change:transform}
.bt .cursor i{display:block;width:10px;height:10px;margin:-5px 0 0 -5px;border-radius:50%;background:white;border:2px solid #a367ff;box-shadow:0 0 0 5px #ad75ff30}
.bt .reading{color:var(--muted);font-size:12px;margin-top:14px;padding-top:12px;border-top:1px solid var(--line);min-height:49px}
.bt .plot{background:radial-gradient(ellipse at 5% 0%,#7030bd19,transparent 70%),#100d19cf}
.bt button:focus-visible,.bt input:focus-visible,.bt canvas:focus-visible{outline:2px solid #d7b6ff;outline-offset:3px}
@media(max-width:800px){.bt .surface{height:205px}.bt .metrics section{padding:12px}.bt .legend{gap:5px 10px}.bt .reading{min-height:68px}}

.bt nav[aria-label=Strategy]{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));position:relative;isolation:isolate}
.bt nav[aria-label=Strategy]::before{content:"";position:absolute;inset:0 auto auto 0;width:calc((100% - 12px)/3);height:calc((100% - 12px)/3);border-radius:99px;background:linear-gradient(115deg,#7837f0,#bd48ec);transform:translate3d(calc(var(--col)*(100% + 6px)),calc(var(--row)*(100% + 6px)),0);transition:transform 155ms cubic-bezier(.2,.8,.2,1);z-index:-1}
.bt nav[aria-label=Strategy] button[aria-pressed=true]{background:transparent}
.bt .ruleBox,.bt .metrics,.bt .plot,.bt .scroll{contain:layout paint}
.bt .ruleBox{padding:4px;margin:-4px}
.bt .plot canvas{transform:translateZ(0)}
.bt .scroll{overflow-anchor:none}
.bt .ruleBox .quick button,.bt .scroll button{transition:none}
.bt .ruleBox>b{display:block;font-size:13px;min-height:39px}
.bt .ruleBox>p:last-child{min-height:100px;margin:0}
.bt .parameters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 14px;min-height:142px;align-content:center}
.bt .parameters .tune{grid-column:1/-1;margin:4px 0}
.bt .parameters .tune:nth-child(2):not(:last-child),.bt .parameters .tune:nth-child(3){grid-column:auto;grid-template-columns:1fr 56px;gap:0 4px}
.bt .ruleBox .quick button{padding-inline:3px}
.bt .axis{min-width:72px}
.bt .legend span{white-space:nowrap}
@media(prefers-reduced-motion:reduce){.bt button,.bt nav[aria-label=Strategy]::before{transition:none}.bt .ruleBox{animation:none}}
@media(max-width:1080px){.bt .metrics{grid-template-columns:repeat(2,1fr)}}
@media(max-width:800px){.bt{grid-template-columns:100%}.bt section,.bt aside{padding:14px}.bt .metrics section{padding:11px}.bt svg{height:200px}}
`;
function chartData(run,hold,pinned,field){
  const rows=[run,hold,...(pinned?[pinned]:[])],colors=["#be98ff","#51dfbd","#ffd189"];
  const n=run.curve.length;
  let min=Infinity,max=-Infinity;
  for(const row of rows)for(const point of row.curve){
    min=Math.min(min,point[field]);max=Math.max(max,point[field]);
  }
  if(min===max){max+=field==="dd" ? .01 : 1;min-=field==="dd" ? .01 : 1}
    const events=new Map();
    for(const t of run.trades){
      events.set(t.date,"Entry ₹"+t.entry.toFixed(2));
      events.set(t.end,(events.get(t.end)||"")+" · "+t.reason+" ₹"+t.exit.toFixed(2));
    }
  return {min,max,events,rows,colors,n};
}
function raster(data,field,width,height,ratio){
  const {min,max,events,rows,colors,n}=data,run=rows[0];
  const canvas=document.createElement("canvas"),ctx=canvas.getContext("2d");
  const x=i=>width*i/(n-1),y=v=>10+(height-20)*(max-v)/(max-min);
      canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);
      ctx.scale(ratio,ratio);
      ctx.lineJoin="round";
      ctx.strokeStyle="#ffffff14";
      for(let k=0;k<5;k++){
        const py=10+(height-20)*k/4;
        ctx.beginPath();ctx.moveTo(0,py);ctx.lineTo(width,py);ctx.stroke();
      }
      const paths=rows.map(r=>{
        const path=new Path2D();
        r.curve.forEach((p,i)=>path.lineTo(x(i),y(p[field])));
        return path;
      });
      const fill=new Path2D(paths[0]);
      fill.lineTo(width,height);fill.lineTo(0,height);fill.closePath();
      const grad=ctx.createLinearGradient(0,0,0,height);
      grad.addColorStop(0,"#ac68ff65");grad.addColorStop(1,"#813cff03");
      ctx.fillStyle=grad;ctx.fill(fill);
      for(let j=paths.length-1;j>=0;j--){
        ctx.setLineDash(j===0?[]:j===1?[5,4]:[2,4]);
        ctx.lineWidth=j?1.5:2;ctx.strokeStyle=colors[j];ctx.stroke(paths[j]);
      }
      if(events.size<120)run.curve.forEach((p,i)=>{
        if(!events.has(p.date))return;
        ctx.beginPath();ctx.arc(x(i),y(p[field]),3,0,Math.PI*2);
        ctx.fillStyle=events.get(p.date).startsWith("Entry")?colors[1]:"#ff91ac";ctx.fill();
      });
  return canvas;
}
function Chart({run,hold,pinned,results}){
  const h=l.default.createElement,[mode,setMode]=l.useState("Equity");
  const root=l.useRef(null),field=mode==="Equity"?"value":"dd",fmt=field==="dd"?pct:money;
  const size=l.useRef(null);
  // A change in the benchmark, pinned result or chart mode invalidates every overlay.
  const cache=l.useMemo(()=>new WeakMap(),[hold,pinned,field]);
  const get=r=>{
    if(!cache.has(r))cache.set(r,chartData(r,hold,pinned,field));
    return cache.get(r);
  };
  const data=get(run),{rows,colors,min,max,n,events}=data;
  function imageFor(item,dim){
    if(item.dim!==dim){
      item.image=raster(item,field,dim.width,dim.height,dim.ratio);
      item.dim=dim;
    }
    return item.image;
  }
  // Warm the other strategies only when idle, one per callback.
  l.useEffect(()=>{
    if(!window.requestIdleCallback)return;
    const remaining=Object.values(results).filter(r=>r!==hold&&r!==run);
    let id;
    function warm(deadline){
      const dim=size.current;
      if(!dim||dim.width*dim.height*dim.ratio**2>1400000)return;
      if(deadline.timeRemaining()>5)imageFor(get(remaining.shift()),dim);
      if(remaining.length)id=requestIdleCallback(warm);
    }
    const timer=setTimeout(()=>{id=requestIdleCallback(warm)},100);
    return ()=>{clearTimeout(timer);if(id)cancelIdleCallback(id)};
  },[results,cache]);
  l.useLayoutEffect(()=>{
    const panel=root.current,canvas=panel.querySelector("canvas"),ctx=canvas.getContext("2d");
    const cursor=panel.querySelector(".cursor"),legend=panel.querySelectorAll("output");
    const date=panel.querySelector("time"),readout=panel.querySelector(".reading");
    let width,height,frame,index=-1;
    const x=i=>width*i/(n-1),y=v=>10+(height-20)*(max-v)/(max-min);
    function inspect(i){
      if(index===i)return;
      index=i;
      const p=run.curve[i];
      cursor.style.transform="translate3d("+x(i)+"px,0,0)";
      cursor.firstChild.style.transform="translate3d(0,"+y(p[field])+"px,0)";
      rows.forEach((r,j)=>legend[j].textContent=fmt(r.curve[i][field]));
      date.textContent=p.date;
      readout.textContent="Close ₹"+p.close.toFixed(2)+" · "+(p.detail||"Warming up")+(events.get(p.date)?" · "+events.get(p.date):"");
    }
    function draw(rect){
      const ratio=Math.min(window.devicePixelRatio||1,2);
      if(rect.width===width&&rect.height===height&&ratio===size.current?.ratio)return;
      width=rect.width;height=rect.height;
      if(!width||!height)return;
      if(size.current?.width!==width||size.current.height!==height||size.current.ratio!==ratio)
        size.current={width,height,ratio};
      const bitmap=imageFor(data,size.current);
      if(canvas.width!==bitmap.width)canvas.width=bitmap.width;
      if(canvas.height!==bitmap.height)canvas.height=bitmap.height;
      ctx.clearRect(0,0,canvas.width,canvas.height);
      ctx.drawImage(bitmap,0,0);
      index=-1;inspect(n-1);
    }
    let next;
    let left;
    function move(e){
      if(left==null)left=canvas.getBoundingClientRect().left;
      next=e.type==="pointerleave"?n-1:Math.max(0,Math.min(n-1,Math.round((e.clientX-left)/width*(n-1))));
      if(e.type==="pointerleave")left=null;
      if(!frame)frame=requestAnimationFrame(()=>{frame=0;inspect(next)});
    }
    function step(e){
      if(!["ArrowLeft","ArrowRight"].includes(e.key))return;
      e.preventDefault();inspect(Math.min(n-1,Math.max(0,index+(e.key==="ArrowLeft"?-1:1))));
    }
    draw(size.current||canvas.getBoundingClientRect());
    const observer=new ResizeObserver(([entry])=>{left=null;draw(entry.contentRect)});observer.observe(canvas);
    canvas.addEventListener("pointermove",move);canvas.addEventListener("pointerleave",move);
    canvas.addEventListener("keydown",step);
    return ()=>{
      observer.disconnect();cancelAnimationFrame(frame);
      canvas.removeEventListener("pointermove",move);canvas.removeEventListener("pointerleave",move);
      canvas.removeEventListener("keydown",step);
    };
  },[run,hold,pinned,field]);
  return h("section",{ref:root,className:"plot"},
    h("div",{className:"row"},h("h3",null,mode==="Equity"?"Portfolio value":"Decline from peak"),h("nav",null,["Equity","Drawdown"].map(m=>h("button",{key:m,"aria-pressed":mode===m,onClick:()=>setMode(m)},m)))),
    h("div",{className:"row legend"},...rows.map((r,j)=>h("span",{key:j,style:{color:colors[j]}},j===0?run.key:j===1?"Buy & hold":"Pinned"," ",h("output",{"aria-live":"off"}))),h("time")),
    h("div",{style:{display:"flex",gap:12,marginTop:14}},h("div",{className:"axis"},[max,(min+max)/2,min].map((v,j)=>h("small",{key:j},fmt(v)))),
      h("div",{className:"surface"},h("canvas",{tabIndex:0,role:"img","aria-label":mode+" compared with buy and hold. Use arrow keys to inspect dates."}),h("div",{className:"cursor"},h("i")))),
    h("div",{className:"row"},h("small",null,run.curve[0].date),h("small",null,n," sessions"),h("small",null,run.curve.at(-1).date)),
    h("div",{className:"reading"}));
}
function ledger(r,start=0,end=r.trades.length){
  return r.trades.slice(start,end).map(t=>[t.signal,t.detail,t.date,t.entry.toFixed(2),t.qty,t.end,t.exit.toFixed(2),t.reason,t.pnl.toFixed(2)]);
}
const headers=["Signal","Reading","Bought","Entry ₹","Shares","Sold","Exit ₹","Reason","Net ₹"];
function download(r,sym){
  const csv=[headers,...ledger(r)].map(row=>row.map(v=>'"'+v+'"').join(",")).join("\r\n");
  const el=document.createElement("a");el.href=URL.createObjectURL(new Blob(["\ufeff",csv],{type:"text/csv"}));
  el.download=sym+"-"+r.key+"-"+r.curve.at(-1).date+".csv";el.click();setTimeout(()=>URL.revokeObjectURL(el.href),1000);
}
function Lab({sym,idx}){
  const h=l.default.createElement;
  const bars=l.useMemo(()=>_[sym].slice(Y[sym].first||0,idx+1).filter(b=>b.v>0&&b.c>0&&b.o>0),[sym,idx]);
  if(bars.length<2)return stockMessage("At least two traded sessions are needed. Advance the replay or choose another stock.");
  return h(Workspace,{key:sym+idx,sym,bars});
}
// Keep frequent range input local. Commit immediately on release or a short pause.
function Tuner({id,title,value,min,max,step,quick,commit,owner}){
  const h=l.default.createElement,[live,setLive]=l.useState(null),timer=l.useRef(0);
  const current=live??value,ceiling=Math.min(max,Math.max(quick||min,value));
  const finish=()=>{
    clearTimeout(timer.current);
    if(live!=null){setLive(null);commit(live)}
  };
  l.useLayoutEffect(()=>()=>clearTimeout(timer.current),[]);
  l.useLayoutEffect(()=>{clearTimeout(timer.current);setLive(null)},[value,owner]);
  const slide=e=>{
    const v=+e.target.value;
    setLive(v);
    clearTimeout(timer.current);
    timer.current=setTimeout(()=>{setLive(null);commit(v)},48);
  };
  return h("div",{className:quick?"tune":""},
    h("label",{htmlFor:id},title),
    h("input",{id,type:"number",min,max,step,required:true,value:current,onChange:e=>commit(e.target.value===""?"":+e.target.value)}),
    quick&&h("input",{"aria-label":title+" slider",type:"range",min,max:ceiling,step,
      style:{"--level":Math.max(0,Math.min(100,100*(current-min)/(ceiling-min)))+"%"},
      value:current===""?min:current,onChange:slide,onPointerUp:finish,onPointerCancel:finish,onKeyUp:finish,onBlur:finish}));
}
function TradePages({run,table}){
  const h=l.default.createElement,[page,setPage]=l.useState(0);
  const count=12,last=Math.ceil(run.trades.length/count)-1,current=Math.min(last,page);
  return h("div",null,
    last>0&&h("div",{className:"row"},h("button",{disabled:!current,onClick:()=>setPage(current-1)},"Previous"),
      h("small",null,current*count+1,"–",Math.min((current+1)*count,run.trades.length)," of ",run.trades.length),
      h("button",{disabled:current===last,onClick:()=>setPage(current+1)},"Next")),
    h("div",{key:current},table(headers,ledger(run,current*count,(current+1)*count))));
}
function Workspace({sym,bars}){
  const h=l.default.createElement,last=bars.at(-1).date;
  const [key,choose]=l.useState("SMA"),[tab,setTab]=l.useState("Compare");
  const base={...initial,params:defaults,from:bars.at(-Math.min(252,bars.length)).date,to:last};
  const [draft,edit]=l.useState(base);
  const [pin,setPin]=l.useState(null);
  const patch=obj=>edit({...draft,...obj});
  const warning=validate(draft,bars);
  const snapshot=useSimulation(bars,draft,warning);
  const Plot=l.useMemo(()=>l.memo(Chart),[]);
  const MemoTuner=l.useMemo(()=>l.memo(Tuner,(a,b)=>a.owner===b.owner&&a.value===b.value),[]);
  const rulePanel=l.useRef(null);
  l.useLayoutEffect(()=>{
    if(!rulePanel.current||matchMedia("(prefers-reduced-motion: reduce)").matches)return;
    const animation=rulePanel.current.animate([{opacity:.72,transform:"translateY(3px)"},{opacity:1,transform:"none"}],{duration:135,easing:"ease-out"});
    return ()=>animation.cancel();
  },[key]);
  if(!snapshot)return h("div",{className:"bt"},h("style",null,css),h("section",{role:"status"},"Loading "+sym+" strategies…"));
  const {cfg,results}=snapshot,dirty=cfg!==draft;
  const select=k=>{
    // Discard only an incomplete rule when leaving its editor.
    if(k!==key&&warning?.startsWith(key+" "))patch({params:{...draft.params,[key]:cfg.params[key]}});
    choose(k);
  };
  const setPeriods=p=>patch({params:{...draft.params,[key]:p}});
  const run=results[key],hold=results.Hold,edge=run.ret-hold.ret,rule=rules[key];
  const sameWindow=pin&&pin.run.curve[0].date===run.curve[0].date&&pin.run.curve.at(-1).date===run.curve.at(-1).date;
  const overlay=sameWindow&&pin.cfg.capital===cfg.capital;
  const diff=v=>(v>0?"+":"")+(v*100).toFixed(2)+" pp";
  const restore=()=>{choose(pin.run.key);edit(pin.cfg);};
  const button=(text,onClick,active,id=text)=>h("button",{key:id,type:"button",onClick,"aria-pressed":active},text);
  const row=(...children)=>h("div",{className:"row"},...children);
  const fields=(...children)=>h("div",{className:"fields"},...children);
  const input=(name,title,i=null)=>{
    const [min,max,step,quick]=i==null?limits[name]:bounds(key,i);
    const value=i==null?draft[name]:draft.params[key][i];
    // Use the latest draft even if a memoized slider kept its original callback.
    const commit=v=>edit(prev=>i==null?{...prev,[name]:v}:
      {...prev,params:{...prev.params,[key]:prev.params[key].map((x,j)=>i===j?v:x)}});
    return h(MemoTuner,{owner:i==null?null:key,key:name,id:"bt-"+name,title,value,min,max,step,quick,commit});
  };
  const date=(name,title)=>h("label",null,title,h("input",{type:"date",value:draft[name],required:true,min:bars[0].date,max:last,onChange:e=>patch({[name]:e.target.value})}));
  const metric=(title,value,sub,cls)=>h("section",null,h("small",null,title),h("strong",{className:cls},value),h("small",null,sub));
  const table=(cols,rows)=>h("div",{className:"scroll"},h("table",null,h("thead",null,h("tr",null,cols.map(c=>h("th",{key:c},c)))),h("tbody",null,rows.map((r,i)=>h("tr",{key:i,className:tab==="Compare"&&Object.keys(results)[i]===key?"selected":""},r.map((v,j)=>h("td",{key:j},v)))))));
  const note=(title,text)=>h("details",{key:title},h("summary",null,title),h("p",null,text));
  const factor=(v)=>v>=0?"green":"red";
  const stock=Y[sym],date0=run.curve[0].date;
  return h("div",{className:"bt"},h("style",null,css),
    h("aside",null,
      h("div",{className:"watch"},row(h("div",null,h("small",null,warning?"Last valid return":dirty?"Updating…":"● Live result"),h("b",{className:factor(run.ret)},pct(run.ret))),
        h("button",{type:"button",disabled:dirty||!run.ready,onClick:()=>{setPin({run,cfg});trackFeature("backtest_run")}},pin?"Replace pin":"Pin result")),
        warning&&h("p",{role:"alert",className:"red"},warning),
        pin&&h("small",{className:"gold"},sameWindow?diff(run.ret-pin.run.ret)+" vs pinned "+pin.run.key:"Different dates · comparison paused")),
      row(h("span",{className:"kicker"},"Strategy"),button("Reset",()=>{choose("SMA");edit(base);setTab("Compare")})),
      h("nav",{"aria-label":"Strategy",style:{"--col":Object.keys(rules).indexOf(key)%3,"--row":Math.floor(Object.keys(rules).indexOf(key)/3)}},Object.keys(rules).map(k=>button(k,()=>select(k),key===k))),
      h("div",{className:"ruleBox",ref:rulePanel},h("b",{className:"accent"},rule[0]),
      h("p",null,"Drag or type a number. Results update automatically."),
      h("div",{className:"quick"},[examples[key][0],defaults[key],examples[key][1]].map((p,j)=>button(p.join(" / "),()=>setPeriods(p),p.join()===draft.params[key].join(),j))),
      h("div",{className:"parameters"},...rule.slice(2).map(([name],i)=>input("param-"+i,name,i))),
      h("p",null,rule[1])),
      h("span",{className:"kicker"},"Test period"),
      h("div",{className:"quick"},...[63,126,252,bars.length].map((n,i)=>button(["3M","6M","1Y","All"][i],()=>patch({from:bars.at(-Math.min(n,bars.length)).date,to:last}),draft.from===bars.at(-Math.min(n,bars.length)).date&&draft.to===last))),
      h("details",null,h("summary",null,"Custom dates"),date("from","From"),date("to","Through")),
      h("details",{open:true},h("summary",null,"Capital & risk"),
        input("capital","Capital ₹"),
        h("div",{className:"quick"},[25000,100000,500000].map(v=>button(money(v),()=>patch({capital:v}),draft.capital===v))),
        input("size","Position %"),input("stop","Stop-loss %"),input("target","Target %"),
        h("small",null,"Set either exit to 0 to disable it."),
        h("p",{className:"accent"},cfg.stop?"Planned first trade risk ≈ "+money(cfg.capital*cfg.size*cfg.stop/100)+(cfg.target?" · Reward / risk "+(cfg.target/cfg.stop).toFixed(2)+"×":""):"Stop-loss off")),
      h("details",null,h("summary",null,"Costs & filters"),fields(input("fee","Fee %"),input("slip","Slippage %")),
        input("volume","Min. prior volume (shares)"),input("inflation","Annual inflation %"),h("p",null,"Fees and slippage apply to each side. These are editable assumptions.")),
      h("button",{type:"button",className:"primary",onClick:e=>e.currentTarget.closest(".bt").querySelector("main").scrollIntoView({block:"start"})},"View results ↓")),
    h("main",{style:{scrollMarginTop:100}},
      row(h("h3",null,key," ",cfg.params[key].join(" / ")," · ",sym),h("small",null,date0," — ",run.curve.at(-1).date)),
      warning&&h("small",{className:"red"},"Showing last valid settings. ",warning),
      pin&&h("div",{className:"pin"},
        row(h("b",{className:"gold"},"Pinned · ",pin.run.key," ",pin.cfg.params[pin.run.key].join(" / ")," · ",pct(pin.run.ret)),
          row(button("Restore",restore),button("Unpin",()=>setPin(null)))),
        h("small",null,money(pin.cfg.capital)," · ",pin.cfg.size,"% invested · ",pin.cfg.stop,"% stop · ",pin.cfg.target,"% target · ",pin.run.curve[0].date," — ",pin.run.curve.at(-1).date),
        sameWindow?h("p",null,"Change in return ",diff(run.ret-pin.run.ret)," · Change in drawdown depth ",diff(pin.run.dd-run.dd),!overlay?" · Match capital to overlay the chart.":""):h("p",null,"Match dates to compare these runs.")),
      run.jump&&h("p",{className:"red"},"Price moved over 30% on ",run.jump.date,". Check corporate actions and price adjustments before interpreting this period."),
      !run.ready&&h("b",{className:"red"},"Insufficient warm-up history. Shorten the periods or advance replay."),
      h("div",{className:"metrics"},
        metric("Net return",pct(run.ret),money(run.cash-cfg.capital)+" P&L",factor(run.ret)),
        metric("Ending value",money(run.cash),"From "+money(cfg.capital)),
        metric("Max drawdown",pct(run.dd),"Hold "+pct(hold.dd),"red"),
        metric("Win rate",pct(run.win),run.trades.length+" closed trades")),
      h(Plot,{run,hold,results,pinned:overlay?pin.run:null}),
      h("section",null,
        h("h3",null,!run.trades.length?"No completed trades":(edge>=0?"Ahead of":"Behind")+" buy & hold by "+Math.abs(edge*100).toFixed(2)+" pp"),
        h("p",null,run.trades.length?"Invested on "+pct(run.exposure)+" of sessions. Estimated fees and slippage total "+money(run.costs)+". ":"No fills in this window. Check the rule, capital and volume filter. ",
          run.blocked?run.blocked+" entries blocked by capital or volume. ":"",hold.trades.length?"Hold returned "+pct(hold.ret)+".":"Hold could not afford one share."),
        h("nav",null,...["Compare","Trades","Risk & return","Learn"].map(k=>button(k,()=>setTab(k),tab===k))),
        tab==="Compare"&&h("div",null,h("p",null,"Select a rule to inspect it. All strategies use the same risk settings. Hold invests all available cash without stops."),
          table(["Strategy","Periods / levels","Return","Worst fall","Trades","Win rate"],Object.values(results).map(r=>[
            r===hold?"Buy & hold":button(r.key,()=>select(r.key),r.key===key),cfg.params[r.key]?.join(" / ")||"—",
            r.ready?h("b",{className:factor(r.ret)},pct(r.ret)):"Warming up",pct(r.dd),r.trades.length,pct(r.win)]))),
        tab==="Trades"&&(run.trades.length?h("div",null,row(h("p",null,"Entries use the prior close signal. Prices include slippage. Net P&L includes fees."),button("Export CSV",()=>download(run,sym))),h(TradePages,{key,run,table})):h("p",null,"No trades to display.")),
        tab==="Risk & return"&&h("div",null,table(["Metric",key,"Buy & hold"],[
          ["Absolute return","ret",pct],["CAGR","cagr",pct],["Annual volatility","vol",pct],["Sharpe ratio","sharpe",v=>v==null?"—":v.toFixed(2)],["Maximum drawdown","dd",pct],["Time invested","exposure",pct],["Trading costs","costs",money],["Inflation-adjusted value","real",money]
        ].map(([name,k,fmt])=>[name,fmt(run[k]),fmt(hold[k])])),
        h("p",null,"CAGR appears after one year. With only opening and closing cash flows, annualized XIRR and CAGR coincide under the same day count. Volatility and Sharpe use daily equity returns, 252 sessions and a zero risk-free rate. The return gap is not risk-adjusted alpha.")),
        tab==="Learn"&&h("div",null,
          note("01 · Goals, inflation & compounding","Set a starting amount and horizon. Compare ending wealth with inflation-adjusted wealth in Risk & return. Gains are reinvested according to position size. Try halving it to see how much capital was at risk."),
          note("02 · Stocks & markets",sym+" represents equity in "+stock.name+" ("+stock.sector+"). These are secondary-market trades on NSE history. The benchmark owns this one company. Compare companies across sectors before drawing market-wide conclusions."),
          note("03 · Instruments & passive investing","Buy & hold makes a single purchase and sells at the end. A monthly SIP would add cash on multiple dates. This test excludes SIP contributions, bonds, funds and derivatives. A single stock can move very differently from a diversified ETF."),
          note("04 · Orders & liquidity","Compare the same strategy at two slippage settings. Daily opens stand in for market orders. A gap can bypass a stop. Prior volume filters thin sessions but cannot establish available depth or guarantee a fill."),
          note("05 · Company fundamentals","Use Research to compare P/E, ROE, leverage and cash flow against peers. Check the filing date before connecting a price move to earnings. Today’s ratios would leak future information into earlier signals, so they are excluded."),
          note("06 · Technical analysis","Compare SMA and EMA after a reversal. Use the chart readings and Trades to check the previous day’s signal. Try a wider breakout window or higher volume floor to investigate false breakouts. ATR measures range, not direction."),
          note("07 · Corporate actions & events","Investigate sharp jumps around ex-dates, earnings, splits, bonuses and demergers. The simulation inherits source price adjustments. It does not separately credit dividends, rights or other distributions. An unadjusted jump can distort signals and stops."),
          note("08 · Position sizing & risk", "At your settings, a full position stopped at the planned price would lose about "+(cfg.stop?money(cfg.capital*cfg.size*cfg.stop/100):"an undefined amount (stop disabled)")+" before rounding, gaps and costs. "+(cfg.stop&&cfg.target?"Target / stop is "+(cfg.target/cfg.stop).toFixed(2)+" to 1. ":"")+"Check the drawdown chart for cumulative losses."),
          note("09 · Portfolio evaluation","Compare return with drawdown and exposure. Cash reduces exposure but holding a single company leaves concentration risk. A diversified portfolio requires multiple holdings, correlations and rebalancing. Test the rule on a later, untouched period to check for overfitting.")),
        note("Execution assumptions & data limits","Signals use completed daily bars, including earlier history for warm-up. Once ready, the first eligible state can enter at the next traded open. Zero-volume rows are skipped. Fixed stops and targets use entry fill, including on entry day. Opening exits take priority, then stops win ambiguous bars. Remaining shares sell at the final close. Whole shares only, no interest, taxes beyond the fee input, leverage or partial fills. Presets approximate months using 21 sessions. Historical simulations cannot predict future returns."))));
}
return {Lab,signals,simulate,defaults,initial,validate,createEngine};
}
