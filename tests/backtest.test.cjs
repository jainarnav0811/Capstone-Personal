const test=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs");
const {simulate,signals,initial,defaults}=new Function(fs.readFileSync("app/backtest.js","utf8")+"\nreturn BacktestLab")();
const bars=[10,12,14,16,12,10,11].map((c,i)=>({date:"2026-01-0"+(i+1),o:c,h:c+1,l:c-1,c,v:100}));
const cfg={...initial,capital:1400,fee:0,slip:0,stop:0,target:0};
const run=(rows=bars,extra={})=>simulate(rows,0,"SMA",[1,2],{...cfg,...extra});
test("next open, whole shares and realized P&L",()=>{
 const r=run();
 assert.equal(r.trades[0].entry,14);
 assert.equal(r.trades[0].qty,100);
 assert.equal(r.trades[0].exit,10);
 assert.equal(r.cash,1000);
 assert.equal(run(bars,{size:50}).cash,1200);
 assert.equal(run(bars,{volume:101}).trades.length,0);
 assert.equal(run(bars,{capital:1}).cash,1);
});
test("gap and ambiguous stops",()=>{
 const rows=structuredClone(bars);
 rows[3].o=9;rows[3].l=8;
 assert.equal(run(rows,{stop:10}).trades[0].exit,9);
 rows[2].l=10;rows[2].h=20;
 assert.equal(run(rows,{stop:10,target:10}).trades[0].reason,"Stop");
});
test("fees and slippage reconcile, hold uses start open and end close",()=>{
 const r=simulate(bars,2,"Hold",[],initial);
 const t=r.trades[0];
 assert.equal(t.reason,"Period end");
 assert.ok(Math.abs(r.cash-initial.capital-t.pnl)<1e-8);
 assert.ok(Math.abs(t.pnl+r.costs-t.qty*(11-14))<1e-8);
});
test("all rules warm up, never read future bars and balance net profit",()=>{
 const series=Array.from({length:140},(_,i)=>({...bars[i%7],date:new Date(Date.UTC(2025,0,i+1)).toISOString().slice(0,10)}));
 for(const [k,p] of Object.entries(defaults)){
   const s=signals(series,k,p);
   assert.deepEqual(s.slice(0,80),signals(series.slice(0,80),k,p));
   assert.ok(s.at(-1).detail&&!s.at(-1).detail.includes("NaN"));
   const r=simulate(series,40,k,p,initial);
   assert.ok(Math.abs(r.cash-initial.capital-r.trades.reduce((n,t)=>n+t.pnl,0))<1e-6);
 }
 assert.equal(run(bars.slice(0,2)).ready,false);
});
test("rolling VWAP weights typical price, breakout excludes current high and RSI handles no losses",()=>{
 assert.equal(signals(bars,"VWAP",[2])[1].buy,true);
 assert.equal(signals(bars,"Breakout",[2,2])[2].buy,true);
 assert.equal(signals(bars,"RSI",[2,30,70])[2].sell,true);
});

test("editable settings reject incomplete, invalid and reversed values",()=>{
 const {validate}=new Function(fs.readFileSync("app/backtest.js","utf8")+"\nreturn BacktestLab")();
 const input={...initial,params:defaults,from:bars[0].date,to:bars.at(-1).date};
 assert.equal(validate(input,bars),undefined);
 for(const change of [{capital:""},{stop:-1},{fee:11},{size:101},{target:0.01},{from:input.to},{to:""}])
   assert.ok(validate({...input,...change},bars));
 for(const [k,p] of Object.entries({RSI:[14,70,30],EMA:[30,20],MACD:[12,26,0],SMA:[5.1,20],Bands:[20,0]}))
   assert.ok(validate({...input,params:{...defaults,[k]:p}},bars));
});
test("candle size changes the engulfing trigger",()=>{
 const candles=[{o:100,c:99},{o:99,c:101}];
 assert.equal(signals(candles,"Candle",[1])[1].buy,true);
 assert.equal(signals(candles,"Candle",[3])[1].buy,false);
});
test("incremental worker results match independent runs after edits and date changes",()=>{
 const {createEngine}=new Function(fs.readFileSync("app/backtest.js","utf8")+"\nreturn BacktestLab")();
 const compute=createEngine(bars);
 const cfg={...initial,params:defaults,from:bars[0].date,to:bars.at(-1).date};
 const results=compute(cfg);
 assert.equal(Object.keys(results).length,10);
 assert.deepEqual(compute(cfg),{});
 cfg.params={...defaults,SMA:[1,2]};
 const changed=compute(cfg);
 assert.deepEqual(Object.keys(changed),["SMA"]);
 Object.assign(results,changed);
 for(const update of [{size:35},{to:bars[4].date},{from:bars[1].date},{to:bars.at(-1).date,capital:30000,stop:2}]){
   Object.assign(cfg,update);
   Object.assign(results,compute(cfg));
   const sample=bars.filter(b=>b.date<=cfg.to);
   for(const [k,r] of Object.entries(results)){
     assert.deepEqual(r,simulate(sample,sample.findIndex(b=>b.date>=cfg.from),k,cfg.params[k],cfg));
   }
 }
});
