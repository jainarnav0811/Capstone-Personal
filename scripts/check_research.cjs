// Compile scripts without executing the website. Run the pure research helpers separately.
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const read = path => fs.readFileSync(path, "utf8");
const root = "data/company-research/";
const data = path => JSON.parse(read(root + path + ".json"));
const template = "app/SmartInvest.template.html";
for (const file of [template, ...process.argv.slice(2).filter(x=>x!=="--nse-check")]) {
  const html = read(file);
  const tags = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)];
  assert(tags.length, file);
  for (const [, attrs, body] of tags) {
    if (/application\/json/i.test(attrs)) JSON.parse(body);
    else new vm.Script(body, {filename:file});
  }
  console.log("Parsed",file);
}
const html = read(template);
const code = html.slice(html.indexOf("function companyFacts("), html.indexOf("function initialMarketTicker("));
const answer = vm.runInNewContext(code + "\nprofileAnswer", {Ec:/should I buy/i});
const coverage = data("coverage");
const universe = JSON.parse(read("data/universe.json"));
assert.deepEqual(Object.keys(coverage).sort(),Object.keys(universe).sort());
assert.equal(new Set(Object.values(coverage).map(x=>x.isin)).size,50);
for(const [sym,entry] of Object.entries(coverage)) {
  const p = data("profiles/"+sym);
  assert.equal(p.symbol,sym);
  assert.match(entry.isin,/^IN[A-Z0-9]{9}[0-9]$/);
  if(p.isin) assert.equal(p.isin,entry.isin);
  assert.equal(fs.existsSync(root+"reports/"+sym+".json"),entry.report);
  if(entry.report){
    const report=data("reports/"+sym);
    assert.equal(report.symbol,sym);
    Object.assign(p,report);
  }
  const ctx={sym,companyProfile:p};
  for(const q of ["products","business risks","competitors","segments","CEO","company profile","financial statements","shareholding","recent developments","strengths"]){
    const result=answer(q,ctx);
    assert(result.includes(p.company_name),sym+" "+q);
    assert(!/undefined|\[object Object\]/.test(result));
  }
  assert(answer("products",ctx).includes(p.products_and_services[0].examples));
  assert.equal(answer("Should I buy?",ctx),null);
  assert(answer("products",{...ctx,sym:"OTHER"}).includes("Not available"));
  assert(answer("products",{...ctx,replay:true}).includes("Not available"));
}
console.log("Company checks passed");

// Run against the publish directory only after the NSE export step.
if(process.argv.includes("--nse-check")) {
  const folder="site/data/company-research/";
  const index=JSON.parse(read(folder+"nse-index.json"));
  const stocks=JSON.parse(read("site/heatmap.json")).stocks;
  assert.deepEqual(Object.keys(index).sort(),stocks.map(row=>row[0]).sort());
  const join=vm.runInNewContext(html.slice(html.indexOf("function joinResearch("),html.indexOf("async function loadCompanyResearch("))+"\njoinResearch");
  for(const [sym,id] of Object.entries(index)){
    const listing=JSON.parse(read(folder+"nse/"+sym+".json"));
    assert.equal(listing.symbol,sym);
    assert.equal(listing.isin,id);
    const profile=coverage[sym]?data("profiles/"+sym):null;
    const report=coverage[sym]?.report?data("reports/"+sym):null;
    const companyProfile=join(sym,profile,report,listing);
    const ctx={sym,companyProfile};
    assert(answer("ISIN",ctx).includes(id));
    assert.equal(join("WRONG",null,null,listing),null);
    for(const question of ["products","business risks","shareholding","market performance","sector comparison","exchange filings","company profile"]){
      const line=answer(question,ctx);
      assert(line.includes(companyProfile.company_name),sym);
      assert(!/undefined|\[object Object\]|NaN/.test(line),sym+" "+question);
    }
  }
  console.log("Checked NSE responses for",Object.keys(index).length,"securities");
}
