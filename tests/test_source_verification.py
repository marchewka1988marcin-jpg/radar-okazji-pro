import unittest
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup
from scripts import source_verification as s

class SourceVerificationTests(unittest.TestCase):
 def test_detail_paths(self):
  self.assertTrue(s.detail("Morizon","https://www.morizon.pl/oferta/sprzedaz-dzialka-abc"))
  self.assertFalse(s.detail("Morizon","https://www.morizon.pl/nieruchomosci/"))
  self.assertTrue(s.detail("Adresowo","https://adresowo.pl/o/dzialka-abc"))
 def test_source_closure_requires_two_checks(self):
  now=datetime.now(timezone.utc)
  o={"url":"https://www.olx.pl/d/oferta/test.html"}
  def missing(url,deadline):
   r=requests.Response();r.status_code=404
   raise requests.HTTPError(response=r)
  self.assertEqual(s.verify_one(o,now,0,missing),"missing_signal")
  self.assertFalse(o.get("archived",False))
  self.assertEqual(s.verify_one(o,now+timedelta(hours=7),0,missing),"closed")
  self.assertTrue(o["archived"])
 def test_blocked_is_not_closed(self):
  now=datetime.now(timezone.utc)
  o={"url":"https://www.olx.pl/d/oferta/test.html"}
  def blocked(url,deadline):
   r=requests.Response();r.status_code=403
   raise requests.HTTPError(response=r)
  self.assertEqual(s.verify_one(o,now,0,blocked),"blocked")
  self.assertFalse(o.get("archived",False))
 def test_http_success_not_active_verification(self):
  self.assertEqual(s.classify(BeautifulSoup("<title>Dom na sprzedaż</title><h1>Dom</h1>","html.parser")),"reachable")
  self.assertEqual(s.classify(BeautifulSoup("<h1>Ogłoszenie nieaktualne</h1>","html.parser")),"closed_signal")
