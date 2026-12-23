// Compile scripts without executing the website. Run the pure research helpers separately.
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const read = path => fs.readFileSync(path, "utf8");
const root = "data/company-research/";
const data = path => JSON.parse(read(root + path + ".json"));
const template = "app/SmartInvest.template.html";
for (const file of [template, ...process.argv.slice(2)]) {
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
