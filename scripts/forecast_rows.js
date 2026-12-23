// Run only the pure indicator, rule and forecast functions from the trusted app source.
const fs = require("node:fs");
const source = fs.readFileSync("app/SmartInvest.template.html", "utf8");
const section = (a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const ke={}, Ee=String;
const {Nu,mh,on,siPanel,siProbability}=new Function("ke","Ee",
  "const "+section("Nu=(closes,period)", "var ke=lazyStockData")+
  section("function on(e,t,a=10", "// End forecast kernel")+
  ";return {Nu,mh,on,siPanel,siProbability}")(ke,Ee);
module.exports={siPanel,siProbability};

if(require.main===module){
  const [p,original]=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
  const symbols=Object.keys(p.s).sort(), features=siPanel(p,original,symbols);
  const rows=[];
  let names;
  for(const s of symbols){
    const series=bars=>{
      const closes=bars.map(b=>b[3]);
      return {closes,sma20:Nu(closes,20),rsi:mh(closes)};
    };
    const now=series(p.s[s]), before=original[s] && series(original[s][1]);
    for(let t=251;t+10<p.d.length;t++){
      const x=features(s,t);
      if(!x || !p.s[s][t+10][4]) continue;
      names??=Object.keys(x);
      ke[s]=before && p.d[t]<original[s][0]?before:now;
      rows.push([t,s,+(now.closes[t+10]>now.closes[t]),on(s,t).pBull,...Object.values(x)]);
    }
  }
  fs.writeFileSync(process.argv[3],JSON.stringify([names,rows]));
}
