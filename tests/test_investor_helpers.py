"""Run the embedded investment helpers with Node when available."""
import pathlib, re, shutil, subprocess, unittest

class InvestorHelpers(unittest.TestCase):
 @unittest.skipUnless(shutil.which("node"), "Node.js required")
 def test_helpers(self):
  s=(pathlib.Path(__file__).resolve().parents[1]/"static/index.html").read_text(encoding="utf-8")
  body=s[s.index("function proPositive("):s.index("function drop(o)")]
  prefix="function price(o){return o.price_pln>0?o.price_pln:null}function normalizeSearch(s){return String(s).toLowerCase().replace(/ł/g,'l').normalize('NFD').replace(/[\\u0300-\\u036f]/g,'')}"
  test="\nconst assert=(x,m)=>{if(!x)throw Error(m)};\nconst o={price_kind:'asking',price_pln:80000,discovered_at:'2026-10-01',price_history:[{at:'2026-10-01',price_pln:100000},{at:'2026-10-10',price_pln:90000},{at:'2026-11-01',price_pln:80000}]};\nlet a=proSignal(o,Date.parse('2026-12-01'));assert(a.drop===20&&a.saving===20000&&a.changes===2&&a.days===61,'history');assert(proSignal({...o,price_kind:'starting'}).drop===0,'auction not price drop');assert(proRisks({title:'Mieszkanie z lokatorem, do remontu'}).length===2,'risk');assert(!proRisks({title:'Działka budowlana'}).length,'no false risk');let c=proCalc({buy:100000,renovation:20000,fees:5000,holding:0,sale:150000,selling:5000,rent:1000,monthly:200,vacancy:1});assert(c.total===125000&&c.net===20000&&c.roi===16&&c.rentNet===8600,'calc');assert(proCalc({buy:0})===null,'bad calc');assert(proDocumentValue({document_analysis:{conflicts:['deposit'],fields:{deposit:[{value:100,method:'html'}]}}},'deposit')===null,'conflict');assert(proDocumentValue({document_analysis:{fields:{deposit:[{value:100,method:'ocr'}]}}},'deposit')===null,'ocr');console.log('8 assertions passed');"
  subprocess.run(["node","-e",prefix+body+test],check=True,capture_output=True,text=True)
