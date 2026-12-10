import unittest
from offer_values import recover, extract_price, area_from_text
from scripts import document_analysis as docs
from bs4 import BeautifulSoup
class OfferValuesTest(unittest.TestCase):
 def test_card_price_and_labelled_area(self):
  o={"url":"https://www.otodom.pl/pl/oferta/test-IDx","title":"Mieszkanie na sprzedaż","category":"mieszkania","description":"Otodom · oferta sprzedaży · 250 000 zł 5 000 zł/m² Powierzchnia mieszkania: 50 m²"}
  recover(o)
  self.assertEqual(o["price_pln"],250000)
  self.assertEqual(o["area_m2"],50)
 def test_house_plot_not_building(self):
  o={"url":"https://www.olx.pl/d/oferta/dom-IDx.html","title":"Dom z działką 1200 m²","category":"domy","description":"Sprzedaż · 600 000 zł · powierzchnia działki: 1200 m²"}
  self.assertIsNone(area_from_text(o))
  o["description"]+=" · powierzchnia użytkowa domu: 150 m²"
  recover(o)
  self.assertEqual(o["comparison_features"]["building_area_m2"],150)
 def test_rate_not_total(self):
  o={"url":"https://www.olx.pl/d/oferta/test.html","title":"Działka","description":"Sprzedaż · 100 zł/m²"}
  self.assertEqual(extract_price(o),(None,None))
 def test_verification_recovers_fields(self):
  o={"url":"https://www.olx.pl/d/oferta/test.html","title":"Mieszkanie","category":"mieszkania","verification":{"status":"reachable","observed_asking_price":220000,"observed_unit_area_m2":44}}
  recover(o)
  self.assertEqual((o["price_pln"],o["area_m2"]),(220000,44))
 def test_official_document_area_m2(self):
  f=docs.extract_text("Powierzchnia działki 1000 m². Cena wywoławcza 100 000 zł.","https://blachownia.bip.net.pl/test")
  self.assertEqual(f["land_area_m2"][0]["value"],1000)
 def test_structured_house(self):
  s=BeautifulSoup('<script type="application/ld+json">{"@type":"House","floorSize":{"value":120,"unitCode":"MTK"},"offers":{"priceCurrency":"PLN","price":500000}}</script>',"html.parser")
  self.assertEqual(docs.structured_market(s,"https://www.olx.pl/test")["building_area_m2"][0]["value"],120)

 def test_explicit_building_area(self):
  f=docs.extract_text("Powierzchnia użytkowa domu 150 m².","https://blachownia.bip.net.pl/test")
  self.assertEqual(f["building_area_m2"][0]["value"],150)
