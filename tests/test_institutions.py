import json
import unittest
from datetime import datetime, timezone
from bs4 import BeautifulSoup
from scripts import institutions as i
from scripts import document_analysis as docs
from scripts import source_verification as v
from catalog_guard import clean_record
from market_intelligence import eligible

NOW=datetime(2026,12,16,8,tzinfo=timezone.utc)
def soup(s):return BeautifulSoup(s,"html.parser")
def resolve(o):
 return o["location_raw"].split(",")[0] if o["location_raw"].split(",")[0] in ("Herby","Lubliniec","Częstochowa") else None
class InstitutionTests(unittest.TestCase):
 def test_pkp_map_only_sales_and_nearby(self):
  def f(id,lon,lat,typ):
   return {"id":id,"type":"Feature","properties":{"address":f'<b>Typ:</b> {typ}<a href="/pl/sprzedaz?menu=2&show={id}">informacje</a>'},"geometry":{"coordinates":[lon,lat]}}
  data={"type":"FeatureCollection","features":[f("101",18.88,50.75,"sprzedaż"),f("102",21,52,"sprzedaż"),f("103",18.88,50.75,"najem")]}
  ids,ok=i.parse_pkp_map(soup("<script>var geoJsonData = "+json.dumps(data)+"; </script>"))
  self.assertTrue(ok);self.assertEqual(list(ids),["101"])
 def pkp(self,status="w przygotowaniu",category="Lokale mieszkaniowe",city="Herby",price_label="Cena wywoławcza"):
  fields={"Adres":"42-284 "+city+", Lubliniecka 19 / 5","Województwo":"śląskie","Status":status,"Typ nieruchomości":category,"Typ postępowania":"Przetarg ustny nieograniczony","Powierzchnia":"31,09 m<sup>2</sup>","Powierzchnia gruntu":"4457,00 m<sup>2</sup>",price_label:"48 000,00 zł"}
  markup="<p>Numer oferty: 101</p><table>"+"".join(f"<tr><td>{k}</td><td>{val}</td></tr>" for k,val in fields.items())+"</table>"
  return i.parse_pkp_detail(soup(markup),i.PKP+"?menu=2&show=101",resolve,NOW)
 def test_pkp_explicit_area_not_plot(self):
  o=self.pkp();self.assertEqual(o["institution"]["stage"],"preparing")
  i.apply_fields(o,NOW);self.assertEqual(o["price_pln"],48000);self.assertEqual(o["area_m2"],31.09)
  self.assertEqual(o["price_kind"],"starting");self.assertFalse(eligible(o))
  self.assertIn("show=101",o["url"])
 def test_pkp_orientative_and_closed(self):
  o=self.pkp(price_label="Cena orientacyjna")
  i.apply_fields(o,NOW);self.assertEqual(clean_record(o)["price_kind"],"indicative")
  self.assertEqual(self.pkp(status="zakończony")["institution"]["stage"],"closed")
  self.assertIsNone(self.pkp(city="Warszawa"))
 def test_pkp_detail_wrong_id(self):
  self.assertIsNone(i.parse_pkp_detail(soup("<p>Numer oferty: 999</p>"),i.PKP+"?menu=2&show=101",resolve,NOW))
 def test_amw_inventory_only_sale(self):
  def row(id,status):
   return f'<div class="element"><div class="col-title"><h2><a href="/pl/nieruchomosci/nieruchomosci-amw/lubliniec-{id}">Lubliniec</a>, dz. 410/5</h2></div><div class="col-informations"><p><span>Powierzchnia</span>0,0136 ha</p><p><span>Cena wywoławcza</span>35000 PLN</p></div><div class="col-location"><p>Woj.: śląskie</p></div><div class="col-category"><p>Wykaz - {status}</p></div></div>'
  hits,recognized=i.parse_amw(soup('<div class="real-estate-list-container">'+row(100,"Sprzedaż")+row(101,"Najem")+"</div>"),i.AMW,resolve,NOW)
  self.assertTrue(recognized);self.assertEqual(len(hits),1);o=hits[0];self.assertEqual(o["institution"]["stage"],"preparing");self.assertEqual(o["institution"]["area_m2"],136)
 def test_srk_deadlines(self):
  def row(id,when):
   return f'<tr class="przetarg__item"><td>Sprzedaż nieruchomości gruntowej w Herbach</td><td>Herby ul. Leśna</td><td><span class="przetarg__data">{when}</span><a href="/oferta/przetargi-nieruchomosci/{id}">szczegóły</a></td></tr>'
  hits,recognized=i.parse_srk(soup('<table class="przetargi">'+row(1,"2027-01-19")+row(2,"2026-12-10")+"</table>"),i.SRK,resolve,NOW,{"places":{"Herby":{}}})
  self.assertTrue(recognized);self.assertEqual(len(hits),1);self.assertEqual(hits[0]["auction_deadline"],"2027-01-19")
 def test_poczta_catalog_explicit_location(self):
  row='<div class="property-item"><h2><a href="/oferta/814-6-1/herby">Aukcja — budynek biurowy</a></h2><h6>Dworcowa, Herby, śląskie</h6><p class="price">100 000 PLN</p></div>'
  hits,_=i.parse_poczta(soup(row),i.POCZTA+"sprzedaz",resolve,NOW)
  self.assertEqual(len(hits),1);self.assertEqual(hits[0]["institution"]["price_kind"],"unknown")
 def test_tauron_net_and_rental(self):
  def row(typ):
   fields={"Typ ogłoszenia":typ,"Rodzaj nieruchomości":"gruntowa niezabudowana","Powierzchnia gruntu":"200,00 m2","Cena":"netto","Data składania ofert":"19.12.2026"}
   return '<div class="property__list--item"><div class="property__list--item--adress">42-284 Herby</div><div class="property__list--item--name">Działka gruntu</div><div class="property__list--item--price">24 332,00 zł</div><a href="/szczegoly?propertyId=%7B5898BFAA-DB3B-4007-919C-F94C46913DEB%7D&prevPage=/lista">Więcej</a>'+''.join(f'<p class="property__list--item--detail"><span class="property__list--item--detail--label">{k}:</span><span class="property__list--item--detail--text">{val}</span></p>' for k,val in fields.items())+'</div>'
  hits,recognized=i.parse_tauron(soup(row("sprzedaż")+row("najem")),"https://nieruchomosci.tauron.pl/lista",resolve,NOW)
  self.assertTrue(recognized);self.assertEqual(len(hits),1);o=hits[0];i.apply_fields(o,NOW)
  self.assertEqual(o["price_kind"],"net");self.assertEqual(o["area_m2"],200);self.assertNotIn("prevPage",o["url"])
  self.assertTrue(docs.safe_url(o["url"]))
 def test_orange_net(self):
  raw='<a href="/szczegoly_ogloszenia/2051/0/T04518"><p class="offer-tile__address"><span>Herby<br>Dworcowa 1</span></p><p class="offer-tile__details">Cena netto: 1,200,000 PLN Powierzchnia budynków: 100 m<sup>2</sup></p></a>'
  hits,_=i.parse_orange(soup(raw),i.ORANGE+"sprzedaz",resolve,NOW,{})
  self.assertEqual(hits[0]["institution"]["price_pln"],1200000)
  self.assertEqual(hits[0]["institution"]["price_kind"],"net")
 def test_pkp_redirect_missing_id(self):
  o={"url":i.PKP+"?menu=2&show=101"}
  status=v.verify_one(o,NOW,1,fetch=lambda url,end:(b"<h1>Sprzedaz</h1>",i.PKP,"text/html"))
  self.assertEqual(status,"redirected")
