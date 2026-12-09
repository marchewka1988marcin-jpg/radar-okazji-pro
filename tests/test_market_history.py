import unittest
from datetime import datetime, timezone,timedelta
from market_history import update_history,public_history,detached_checks
from radius_policy import eligible

class HistoryTests(unittest.TestCase):
 def setUp(self):
  self.now=datetime(2026,12,8,tzinfo=timezone.utc)
  self.g={"lat":50.78015,"lon":18.96389,"radius_checked":True,"distance_km":0,"admin2":"2404"}
  self.geo={"schema":3,"national_matches":{"blachownia":[self.g]}}
  self.o={"url":"https://www.olx.pl/d/oferta/test.html","title":"Mieszkanie","location":"Blachownia","location_raw":"Blachownia","geo":self.g,"category":"mieszkania","price_kind":"asking","price_pln":200000,"area_m2":50,"discovered_at":self.now.isoformat(),"last_seen_at":self.now.isoformat()}
 def step(self,prev,status,hours,strikes=0,sold=False):
  o=dict(self.o,verification={"checked_at":(self.now+timedelta(hours=hours)).isoformat(),"status":status,"closure_checks":strikes,"sold_label":sold})
  return update_history(prev,[o],self.now+timedelta(hours=hours),eligible)
 def test_temporary_failure_not_sale(self):
  r=self.step({}, "unavailable",1)
  self.assertEqual(r["records"][0]["status"],"watching")
 def test_two_checks_and_return(self):
  a=self.step({},"missing_signal",1,1)
  self.assertEqual(a["records"][0]["status"],"suspect")
  b=self.step(a,"closed",8,2)
  self.assertEqual(b["records"][0]["status"],"missing")
  self.assertEqual(b["records"][0]["last_price_pln"],200000)
  c=self.step(b,"reachable",16)
  self.assertEqual(c["records"][0]["status"],"returned")
  self.assertNotIn("disappeared_at",c["records"][0])
 def test_persistent_after_catalog_eviction(self):
  a=self.step({},"closed",8,2)
  b=update_history(a,[],self.now+timedelta(days=10),eligible)
  self.assertEqual(b["records"][0]["status"],"missing")
  self.assertEqual(len(public_history({"market_history":b,"geography":self.geo},eligible)["records"]),1)
 def test_sale_label_not_transaction_price(self):
  r=self.step({},"closed",8,2,True)["records"][0]
  self.assertEqual(r["status"],"sold_marked")
  self.assertNotIn("transaction_price",r)
 def test_starting_price_excluded(self):
  self.o["price_kind"]="starting"
  r=self.step({},"closed",8,2)["records"][0]
  self.assertNotIn("last_price_pln",r)
 def test_no_disappearance_from_search_absence(self):
  a=self.step({},"reachable",1)
  r=update_history(a,[],self.now+timedelta(days=20),eligible)
  self.assertEqual(r["records"][0]["status"],"watching")

 def test_detached_history_is_checked(self):
  a=self.step({},"missing_signal",1,1)
  detached=detached_checks(a,[],self.geo,eligible,self.now+timedelta(days=2))
  self.assertEqual(len(detached),1)
  self.assertEqual(detached[0]["verification"]["status"],"missing_signal")
 def test_pending_return_closed_again(self):
  a=self.step({},"closed",8,2)
  self.o["last_seen_at"]=(self.now+timedelta(hours=10)).isoformat()
  b=update_history(a,[self.o],self.now+timedelta(hours=10),eligible)
  self.assertEqual(b["records"][0]["status"],"pending_return")
  c=self.step(b,"closed",16,2)
  self.assertEqual(c["records"][0]["status"],"missing")

 def test_history_comparison_features_house(self):
  self.o.update(category="domy",title="Dom w Blachowni",description="Powierzchnia domu: 120 m². Powierzchnia działki: 900 m². 4 pokoje. Rok budowy: 1998",area_m2=900)
  r=self.step({},"closed",8,2)["records"][0]
  self.assertEqual(r["comparison_features"]["building_area_m2"],120)
  self.assertEqual(r["comparison_features"]["land_area_m2"],900)
  self.assertEqual(r["comparison_features"]["rooms"],4)
  self.assertEqual(r["comparison_features"]["year_built"],1998)
 def test_ambiguous_house_area_is_not_building_area(self):
  self.o.update(category="domy",title="Dom w Blachowni",area_m2=900)
  r=self.step({},"closed",8,2)["records"][0]
  self.assertNotIn("building_area_m2",r["comparison_features"])
