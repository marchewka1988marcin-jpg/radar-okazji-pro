import pathlib, re, shutil, subprocess, unittest
from datetime import date
class FrontendStability(unittest.TestCase):
 @unittest.skipUnless(shutil.which('node'),'Node required')
 def test_frontend_rules(self):
  s=(pathlib.Path(__file__).resolve().parents[1]/'static/index.html').read_text(encoding='utf-8')
  def extract(a,b):return s[s.index(a):s.index(b,s.index(a))]
  script="const assert=require('node:assert/strict');var selectedCenter='blachownia',radiusChoices=[0,5,10,25,50];var radiusCenters={blachownia:{lat:50.78015,lon:18.96389},konopiska:{lat:50.72695,lon:19.00781}};"
  script+=extract('function safeHttps(', '// Preserve reading state')
  script+=extract('function offerKey(', 'var groupIndex')
  script+=extract('function price(o)', 'var unitLimitKey')
  script+=extract('function withinUnitLimit(', 'function proPositive')
  script+=extract('function parseRadiusChoice(', 'function radiusChoice')
  script+=extract('function geo(o)', 'function radiusSummary')
  script+=extract('function normalizeSearch(', 'function matchesKind')
  script+="\nconst o={title:'Mieszkanie',category:'mieszkania',price_kind:'asking',price_pln:200000,area_m2:100,location:'Blachownia',geo:{lat:50.78015,lon:18.96389,radius_checked:true}};assert.equal(unit(o),2000);const unknownArea={...o,title:'Mieszkanie bez metrażu',area_m2:null},unknownPrice={...o,title:'Mieszkanie bez ceny',price_pln:null},known2={...o,title:'Mieszkanie 2',price_pln:300000};assert.deepEqual(prioritizeIncomplete([o,unknownArea,known2,unknownPrice]),[unknownArea,unknownPrice,o,known2]);assert.deepEqual(prioritizeIncomplete([known2,o]),[known2,o]);assert.deepEqual(prioritizeIncomplete([]),[]);assert.deepEqual(prioritizeIncomplete([o,unknownArea,known2].filter(x=>withinUnitLimit(unit(x),4500))),[o,known2]);assert.equal(unit({...o,area_m2:0}),null);assert.equal(unit({...o,title:'Udział w mieszkaniu'}),null);assert.equal(unit({...o,title:'Dom na działce',category:'domy',area_m2:1000}),null);assert.equal(unit({...o,title:'Dom na działce',category:'domy',comparison_features:{building_area_m2:100}}),2000);assert.equal(unit({...o,price_kind:'unknown'}),null);assert.equal(withinUnitLimit(6000,4500),false);assert.equal(withinUnitLimit(null,4500),false);assert.equal(withinUnitLimit(2000,NaN),false);assert.equal(withinRadius(o,0),true);assert.equal(withinRadius({...o,location:'Łojki'},0),false);assert.equal(withinRadius({...o,geo:{lat:52,lon:20,radius_checked:true}},50),false);assert.equal(parseRadiusChoice('konopiska:25').radius,25);assert.equal(safeHttps('javascript:alert(1)'),false);assert.equal(safeHttps('https://user@example.com'),false);assert.equal(offerKey('https://example.com/a?utm_source=x'),offerKey('https://example.com/a'));"
  subprocess.run(['node','-e',script],check=True,capture_output=True,text=True)
 def test_preserve_existing_sections(self):
  s=(pathlib.Path(__file__).resolve().parents[1]/'static/index.html').read_text(encoding='utf-8')
  for ident in ('proresults','historypane','mapsection','krksales','diagnostics','backupExport','maxunit','globalradius'):
   self.assertIn('id="'+ident+'"',s)
  # A release marker must exist and be valid, but must not pin a previous release.
  release=re.search(r'<meta\s+name="radar-release"\s+content="(\d{4}-\d{2}-\d{2})-[a-zA-Z0-9][a-zA-Z0-9._-]*"\s*/?>',s)
  self.assertIsNotNone(release, 'Missing or invalid radar-release metadata')
  date.fromisoformat(release.group(1))

 def test_incomplete_priority_default_and_grouping(self):
  s=(pathlib.Path(__file__).resolve().parents[1]/'static/index.html').read_text(encoding='utf-8')
  self.assertNotIn('checked',re.search(r'<input[^>]*id="completeprice"[^>]*>',s).group())
  self.assertIn('filtered=uniqueProperties(filtered);filtered=prioritizeIncomplete(filtered);lastFiltered=filtered;',s)
