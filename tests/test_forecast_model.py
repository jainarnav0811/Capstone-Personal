"""Static artifact and browser contract tests. No Python training dependencies required."""
from datetime import date
import json
from pathlib import Path
import subprocess
import unittest


class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path("data/forecast-model.json")
        cls.model = json.loads(cls.path.read_text())

    def test_embargo_and_selection(self):
        model = self.model
        dates = sorted({b["date"] for v in json.loads(Path("data/prices.json").read_text()).values()
                        for b in v if b["v"]})
        folds = model["folds"]
        for end, start, _ in folds + [[model["trainedThrough"], model["start"], None]]:
            self.assertGreaterEqual(dates.index(start) - dates.index(end), 11)
        self.assertGreaterEqual(dates.index(model["start"]) - dates.index(folds[-1][2]), 11)
        cv = model["cv"]
        self.assertEqual(model["selected"], max(("logistic", "boost", "blend"),
                                               key=lambda k: cv[k]["correct"]))

    def test_resolved_totals(self):
        m = self.model
        self.assertTrue(set(m["stocks"]).issubset(m["symbols"]))
        self.assertLess(self.path.stat().st_size, 80000)
        score = m["holdout"][m["selected"]]
        strong = score["0.6"]
        totals = [score["n"], score["correct"], strong["n"], strong["correct"]]
        for rows in (m["years"].values(), m["stocks"].values(), [r[1:] for r in m["sessions"]]):
            self.assertEqual(list(map(sum, zip(*rows))), totals)
        self.assertGreater(date.fromisoformat(m["sessions"][0][0]), date.fromisoformat(m["start"]))
        self.assertEqual(m["sessions"][-1][0], m["matured"])
        for group in (m["cv"], m["holdout"]):
            for metrics in group.values():
                n = metrics["n"]
                for k in ("0.55", "0.6", "0.65", "0.7"):
                    bucket = metrics[k]
                    self.assertLessEqual(bucket["n"], n)
                    n = bucket["n"]
                    self.assertEqual(bucket["coverage"], n / metrics["n"])
                    self.assertEqual(bucket["accuracy"], bucket["correct"]/n if n else None)

    def test_replay_and_static_fallback(self):
        subprocess.run(["node", "-e", """
          const assert=require("node:assert/strict");
          const src=require("fs").readFileSync("app/SmartInvest.template.html","utf8");
          const model=require("./data/forecast-model.json");
          const {siPanel,siProbability}=require("./scripts/forecast_rows.js");
          const s=model.symbols[0], de=Array(252).fill("2000-01-01")
            .concat(model.start,model.sessions[0][0],model.matured);
          const bars=de.map((_,i)=>[100,105,98,101+Math.sin(i),100+i]);
          const window={SI_PRICES:{d:de,s:Object.fromEntries(model.symbols.map(k=>[k,bars]))},
                        SI_META:{forecast:model}};
          const ke={[s]:{closes:bars.map(b=>b[3])}};
          const rule={pBull:.4,vol:.01,cone:Array(10).fill({})};
          const [outlook,record,label]=new Function("window","ke","de","on","Ee",
            "siPanel","siProbability",src.slice(src.indexOf("let siFeatures;"),
            src.indexOf("function SiScorecard("))+";return [siOutlook,siTrackRecord,siRecordLabel]")
            (window,ke,de,()=>rule,String,siPanel,siProbability);
          assert.equal(outlook(s,251),rule);
          assert.equal(outlook(s,252).model,model);
          assert.equal(record(s,252,model).n,0);
          assert.equal(record(s,253,model).n,model.sessions[0][1]);
          const latest=outlook(s,254);
          assert.equal(latest.cone.length,10);
          assert(Number.isFinite(latest.cone[9].mid));
          const resolved=record(s,254,model);
          assert.equal(resolved.rate,model.holdout[model.selected].accuracy);
          assert(label(resolved).includes("coverage"));
          for(const source of [{model,through:model.matured},{sym:s}]){
            const describe=(n,signals,hits)=>label({...source,n,signals,hits});
            const tiny=describe(31133,3,2);
            assert(!tiny.includes("66.67%"));
            assert(tiny.includes("3 signals") && tiny.includes("too few"));
            assert(describe(100,99,66).includes("too few"));
            assert(describe(2001,100,60).includes("too few"));
            assert(describe(2000,100,60).includes("60.00% hit"));
            assert(describe(300,0,0).includes("no signals"));
          }
          delete window.SI_META.forecast;
          assert.equal(outlook(s,254),rule);
        """], check=True)

    def test_mutating_future_bars_cannot_change_features_or_prediction(self):
        subprocess.run(["node", "-e", """
          const assert=require("node:assert/strict");
          const {siPanel,siProbability}=require("./scripts/forecast_rows.js");
          const model=require("./data/forecast-model.json");
          const symbols=model.symbols.slice(0,3);
          const p={d:Array.from({length:310},(_,i)=>i),s:{}};
          for(const [j,s] of symbols.entries()) p.s[s]=p.d.map(i=>{
            const z=100+j+i/20+Math.sin(i+j);
            return [z,z+2,z-1,z+.5,1000+i];
          });
          const run=t=>siPanel(p,{},symbols)(symbols[0],t);
          const x=run(280), prob=siProbability(model,x);
          assert.deepEqual(Object.keys(x),model.names);
          assert(prob>0 && prob<1);
          for(const s of symbols) for(let i=281;i<p.d.length;i++)
            p.s[s][i]=[1,5000,1,4000,999999];
          assert.deepEqual(run(280),x);
          assert.equal(siProbability(model,run(280)),prob);
          assert.notDeepEqual(run(281),x);
          assert.equal(run(250),null);
          assert.equal(siPanel(p,{},symbols)("UNKNOWN",280),null);
        """], check=True)
