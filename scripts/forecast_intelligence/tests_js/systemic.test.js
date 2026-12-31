const test = require('node:test');
const assert = require('node:assert/strict');
const page = require('../../../public/forecast-intelligence.js');
const registry = require('../../../research/forecast-intelligence/systemic-monitor.json');
const clock = Date.parse('2026-12-15T15:00:00Z');
function sample(vix=22, hy=3.8, dd=10) {
  const obs = (id,value)=>({id,value,observed_at:'2026-12-14',freshness:'fresh'});
  return {generated_at:new Date(clock).toISOString(),
    evidence:{records:[obs('fred:VIXCLS',vix),obs('fred:BAMLH0A0HYM2',hy)]},
    systemic_monitor:{registry:{...registry,reviews:[]},equity:{date:'2026-12-14',drawdown_pct:dd}}};
}
const read = d=>page.systemicState(d,clock);
test('Monitor boundaries include equality for all three signals',()=>{
  assert.equal(read(sample()).label,'Normal');
  for (const d of [sample(30),sample(22,5),sample(22,3,20)]) assert.equal(read(d).label,'Elevated risk');
  for (const d of [sample(50),sample(22,8),sample(22,3,35),sample(85,12,60)]) {
    assert.equal(read(d).label,'Severe stress');
    assert.equal(read(d).confirmed,false);
  }
});
test('No false normal or zero from missing, stale, conflicting or future observations',()=>{
  for (const override of [{freshness:'stale'},{value:null},{corroboration:'conflict'},
      {observed_at:'2026-12-16'},{observed_at:'2026-12-08'}]) {
    const d=sample();Object.assign(d.evidence.records[0],override);
    assert.equal(read(d).label,'Incomplete coverage');
    assert.equal(read(d).rows[0].value,null);
  }
  const d=sample(50);d.systemic_monitor.equity=null;
  assert.equal(read(d).label,'Severe stress');assert.equal(read(d).usable,2);
  assert.equal(page.systemicState(d,clock+7*86400000).usable,0);
});
test('Only a dated, corroborated review can confirm a crisis, and it expires',()=>{
  const d=sample(50,8,35);
  const source = (publisher, primary_official)=>({publisher,primary_official,
    title:'Test only',url:'https://'+publisher+'.example/',date:'2026-12-14'});
  const r={status:'confirmed',date:'2026-12-15',finding:'Test only',
    independent_sources_checked:true,widespread_impairment:true,real_economy_threat:true,
    sources:[source('one',true),source('one',true)]};
  d.systemic_monitor.registry.reviews=[r];assert.equal(read(d).confirmed,false);
  r.sources[1]=source('two',false);assert.equal(read(d).confirmed,true);
  assert.equal(page.systemicState(d,clock+8*86400000).confirmed,false);
  for(const field of ['real_economy_threat','widespread_impairment','independent_sources_checked']) {
    r[field]=false;assert.equal(read(d).confirmed,false);r[field]=true;
  }
  r.sources[0].primary_official=false;assert.equal(read(d).confirmed,false);
  r.sources[0].primary_official=true;
  d.systemic_monitor.registry.reviews.push({status:'cleared',date:'2026-12-15'});
  assert.equal(read(d).confirmed,false);
});
test('Original conditional bands remain separate from scored forecasts',()=>{
  assert.equal(registry.scoreable,false);
  const r=registry.scenarios.find(x=>x.label==='Systemic financial crisis');
  assert.deepEqual(r.btc,[28000,33000]);assert.deepEqual(r.pengu,[0.000222,0.0005]);
});
