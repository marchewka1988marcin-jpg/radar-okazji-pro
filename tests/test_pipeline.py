import unittest
from unittest.mock import patch
from datetime import datetime,timezone
from scripts import refresh,source_verification as v,document_analysis as d

class PipelineTests(unittest.TestCase):
 def test_source_errors_isolated(self):
  def bad():
   refresh.record_error("test failure")
   return []
  def good():
   return [{"url":"https://www.olx.pl/d/oferta/test.html"}]
  r={x[0]:x for x in refresh.collect_groups([[("bad",bad)],[("good",good)]])}
  self.assertEqual(r["bad"][2],["test failure"])
  self.assertEqual(r["good"][2],[])
  self.assertEqual(len(r["good"][1]),1)
 def test_gratka_has_no_olx_slugs(self):
  class Response:
   text=""
   status_code=200
   def raise_for_status(self):pass
  with patch("scripts.refresh.requests.get",return_value=Response()) as get,patch("scripts.refresh.time.sleep"):
   list(refresh.gratka_listings(("lojki_101029",)))
   urls=[x.args[0] for x in get.call_args_list]
   self.assertTrue(any("gmina-blachownia" in x for x in urls))
   self.assertFalse(any("lojki_101029" in x for x in urls))
 def test_verification_stops_blocked_host(self):
  now=datetime.now(timezone.utc)
  offers=[{"url":"https://www.olx.pl/d/oferta/"+str(i)+".html"} for i in range(4)]
  offers.append({"url":"https://www.otodom.pl/pl/oferta/test-IDx"})
  def check(o,now,end):
   status="blocked" if "olx.pl" in o["url"] else "reachable"
   o["verification"]={"status":status,"http_status":429}
   return status
  with patch("scripts.source_verification.verify_one",side_effect=check),patch("scripts.source_verification.time.sleep"):
   r=v.verify_batch(offers,now)
   self.assertEqual(r["checked"],2)
   self.assertIn("olx.pl",r["host_cooldowns"])
   self.assertEqual(r["pending"],3)
 def test_document_queue_uses_market_capacity(self):
  now=datetime.now(timezone.utc)
  offers=[{"url":"https://www.olx.pl/d/oferta/"+str(i)+".html"} for i in range(8)]
  with patch("scripts.document_analysis.analyze_offer",return_value={"status":"no_fields"}):
   r=d.process_batch(offers,now,limit=8)
   self.assertEqual(r["processed"],8)
   self.assertEqual(r["pending"],0)
 def test_public_sources_fixed(self):
  self.assertTrue(v.detail("Gmina Konopiska","https://www.konopiska.pl/aktualnosci/ogloszenie/5827"))
  self.assertTrue(d.safe_url("https://www.konopiska.pl/aktualnosci"))
  self.assertTrue(v.detail("AMW","https://amw.com.pl/pl/nieruchomosci/przetargi-nieruchomosci/brzeg-ul-lekarska-2-5349"))

 def test_gratka_current_detail_path(self):
  class Response:
   status_code=200
   text='''<div data-cy="card"><a class="property-card__link" href="/nieruchomosci/dzialka-czestochowski-blachownia/ob/49901733"><h2 data-cy="propertyCardTitle">Działka na sprzedaż 2745 m²</h2><p data-cy="propertyCardLocation">Blachownia, Blachownia, częstochowski, śląskie</p><p data-cy="propertyCardPrice">200 000 zł</p></a></div>'''
   def raise_for_status(self):pass
  with patch("scripts.refresh.requests.get",return_value=Response()),patch("scripts.refresh.time.sleep"):
   offers=list(refresh.gratka_listings())
  self.assertTrue(offers)
  self.assertTrue(all(o["url"].endswith("/ob/49901733") for o in offers))
  self.assertEqual(offers[0]["category"],"dzialki")

 def test_every_due_scheduled_run_searches_market(self):
  self.assertEqual(refresh.scan_mode("scheduled"),"discovery")
  for mode in ("public","maintenance","discovery","all"):
   self.assertEqual(refresh.scan_mode(mode),mode)

 def test_portal_rotation_not_lost_after_delayed_trigger(self):
  now=datetime(2026,12,25,11,tzinfo=timezone.utc)
  slot=refresh.scan_slot({},now)
  later=now.replace(hour=17)
  following=refresh.scan_slot({"next_market_slot":slot+1},later)
  self.assertEqual(following,slot+1)
  places=set(refresh.scan_plan({},slot)[0]+refresh.scan_plan({},following)[0])
  self.assertTrue(set(refresh.OLX_PRIORITY).issubset(places))
