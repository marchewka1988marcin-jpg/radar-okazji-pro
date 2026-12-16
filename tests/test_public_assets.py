import unittest
from datetime import datetime, timezone, date
from bs4 import BeautifulSoup
from scripts import public_assets as a
from scripts import document_analysis as docs

NOW=datetime(2026,12,16,8,tzinfo=timezone.utc)
GEO={"places":{"Częstochowa":{"lat":50.81,"lon":19.12,"admin2":"24"},"Herby":{"lat":50.75,"lon":18.88,"admin2":"24"},"Kościelec":{"lat":50.9,"lon":19.15,"admin2":"24"},"Rybnik":{"lat":50.09,"lon":18.54,"admin2":"24"}}}
def resolve(o):
 raw=o["location_raw"].split(",")[0].strip()
 return {"Częstochowie":"Częstochowa","Herbach":"Herby"}.get(raw,raw if raw in GEO["places"] else None)
def soup(raw):return BeautifulSoup(raw,"html.parser")
def analysis(text,url,method="pdf_text"):
 fields=docs.extract_text(text,url,method,1)
 return {"status":"read","checked_at":NOW.isoformat(),"fields":fields,"documents":[{"url":url,"status":"text" if method=="pdf_text" else "ocr_review"}],"conflicts":[]}

class PublicAssetTests(unittest.TestCase):
 def test_map_months_year_boundary(self):
  self.assertEqual(list(a.map_months(datetime(2027,1,1,12,tzinfo=timezone.utc)))[1][0],a.MAP+"grudzien-2026-r")
 def test_map_only_property_sale(self):
  links='<div class="art-prev"><a href="/web/aktywa-panstwowe/ogloszenie-rfg">Ogłoszenie RFG w sprawie przetargu na sprzedaż nieruchomości położonych w Częstochowie</a><a href="/web/aktywa-panstwowe/ogloszenie-kghm">Ogłoszenie o sprzedaży samochodu</a><a href="https://evil.example/web/aktywa-panstwowe/ogloszenie-1">Sprzedaż nieruchomości</a></div>'
  leads,ok=a.parse_map(soup(links),a.MAP+"listopad-2026-r",NOW,date(2026,11,1))
  self.assertTrue(ok);self.assertEqual(len(leads),1);self.assertEqual(a.title_place(leads[0].title,resolve)[0],"Częstochowa")
 def test_zus_excludes_results_rent_and_old(self):
  def row(t,d,u):return f'<li><div class="zus-date">{d}</div><div class="zus-content-list__item-content"><a href="/pl/web/guest/-/{u}?redirect=1">{t}</a></div></li>'
  html=row("Nieruchomość na sprzedaż: Herby, ul. Leśna województwo śląskie","9 listopada 2026","sale")+row("Informacja o wyniku przetargu na sprzedaż nieruchomości w Herbach","9 grudnia 2026","result")+row("Nieruchomość na wynajem w Herbach","9 grudnia 2026","rent")+row("Nieruchomość na sprzedaż: Herby","9 stycznia 2026","old")
  leads,ok=a.parse_zus(soup(html),a.ZUS,NOW)
  self.assertTrue(ok);self.assertEqual(len(leads),1);self.assertNotIn("redirect",leads[0].url)
  self.assertEqual(a.title_place(leads[0].title,resolve),("Herby","śląskie"))
 def test_pgg_notice_only_not_requirements(self):
  html='<div class="tresc"><ul class="zalaczniki"><li><a href="/datadir/doc/a.pdf">Ogłoszenie o przetargu</a></li><li><a href="/datadir/doc/b.pdf">Wymagania Przetargowe</a></li></ul></div>'
  leads,ok=a.parse_pgg(soup(html),a.PGG,NOW)
  self.assertTrue(ok);self.assertEqual(len(leads),1);self.assertTrue(leads[0].direct)
 def test_pge_catalog_links_deduplicated(self):
  markup='<div class="property-item-container"><a href="https://pgegiek.pl/nieruchomosci/test">Sprzedaż nieruchomości w Herbach</a></div>'
  leads,ok=a.parse_pge(soup(markup*2),a.PGE,NOW)
  self.assertTrue(ok);self.assertEqual(len(leads),1)
 def test_forest_restricted_and_closed(self):
  base="https://www.gov.pl/attachment/12345678-1234-1234-1234-123456789abc"
  lead=a.Lead("Lasy Państwowe",base,"Ogłoszenie o przetargu",direct=True)
  text="Przetarg ustny nieograniczony na sprzedaż nieruchomości położonej w miejscowości Herby, ul. Leśna. Termin przetargu: 20.12.2026."
  o=a.make_from_analysis(lead,analysis(text,base),GEO,resolve,NOW)
  self.assertIsNotNone(o);self.assertEqual(o["auction_deadline"],"2026-12-20")
  self.assertIsNone(a.make_from_analysis(lead,analysis(text+" Sprzedaż na podstawie art. 40a.",base),GEO,resolve,NOW))
  self.assertIsNone(a.make_from_analysis(lead,analysis(text.replace("20.12.2026","10.12.2026"),base),GEO,resolve,NOW))
  self.assertIsNone(a.make_from_analysis(lead,analysis(text.replace("nieograniczony","ograniczony"),base),GEO,resolve,NOW))
 def test_ocr_review_not_confirmed(self):
  base="https://bip.pgg.pl/datadir/doc/a.pdf"
  lead=a.Lead("PGG",base,"Ogłoszenie o przetargu",direct=True)
  t="Sprzedaż nieruchomości położonej w miejscowości Herby, ul. Leśna. Termin przetargu: 20.12.2026. Cena wywoławcza: 80000 zł."
  o=a.make_from_analysis(lead,analysis(t,base,"ocr"),GEO,resolve,NOW)
  self.assertIsNotNone(o);self.assertEqual(o["institution"]["stage"],"review");self.assertIsNone(o["auction_deadline"]);self.assertIsNone(o["institution"]["price_pln"])
 def test_outside_and_conflicting_places(self):
  u="https://bip.pgg.pl/datadir/doc/a.pdf"
  lead=a.Lead("PGG",u,"Ogłoszenie o przetargu",direct=True)
  t="Sprzedaż nieruchomości położonej w miejscowości Rybnik, ul. Leśna. Termin przetargu: 20.12.2026."
  self.assertIsNone(a.make_from_analysis(lead,analysis(t,u),GEO,resolve,NOW))
  t=t.replace("Rybnik","Herby")+" Nieruchomość położona w miejscowości Kościelec, ul. Leśna."
  self.assertIsNone(a.make_from_analysis(lead,analysis(t,u),GEO,resolve,NOW))
 def test_submission_deadline_before_today(self):
  u="https://bip.pgg.pl/datadir/doc/a.pdf";lead=a.Lead("PGG",u,"Ogłoszenie o przetargu",direct=True)
  t="Sprzedaż nieruchomości położonej w miejscowości Herby, ul. Leśna. Termin składania ofert: 14.12.2026. Termin przetargu: 20.12.2026."
  self.assertIsNone(a.make_from_analysis(lead,analysis(t,u),GEO,resolve,NOW))
 def test_no_date_historic_pdf_rejected(self):
  u="https://bip.pgg.pl/datadir/doc/a.pdf";lead=a.Lead("PGG",u,"Ogłoszenie o przetargu",direct=True)
  self.assertIsNone(a.make_from_analysis(lead,analysis("Sprzedaż nieruchomości położonej w miejscowości Herby, ul. Leśna.",u),GEO,resolve,NOW))
