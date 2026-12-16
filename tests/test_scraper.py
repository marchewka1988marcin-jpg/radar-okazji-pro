"""Regression tests for public property collectors. No network access."""
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

from scripts import refresh

class FakeResponse:
    def __init__(self, html):
        self.text = html
    def raise_for_status(self):
        return None

OLX_HTML = """
<div data-cy="l-card">
  <a data-testid="card-title-link"
     aria-label="Dom na sprzedaż Blachownia"
     href="https://www.olx.pl/d/oferta/dom-blachownia-CID3-IDx1.html?tracking=foo">
     Dom na sprzedaż Blachownia
  </a>
  <p data-testid="ad-price">349 000 zł</p>
  <p data-testid="location-date">Blachownia - dzisiaj</p>
</div>
<div data-cy="l-card">
  <a data-testid="card-title-link" href="https://www.otodom.pl/pl/oferta/test-IDa123">Oferta z Otodom</a>
  <p data-testid="location-date">Częstochowa</p>
</div>
"""

class ScraperTest(unittest.TestCase):
    @patch("scripts.refresh.time.sleep")
    @patch("scripts.refresh.requests.get")
    def test_olx_accepts_own_offers_and_removes_tracking(self, get, sleep):
        get.return_value = FakeResponse(OLX_HTML)
        results = list(refresh.olx_listings())
        self.assertEqual(len(results), 18)
        self.assertTrue(all(x["url"] == "https://www.olx.pl/d/oferta/dom-blachownia-CID3-IDx1.html" for x in results))
        self.assertTrue(all(x["source"] == "OLX" for x in results))
        self.assertIn("349 000", results[0]["description"])
        self.assertEqual(get.call_count, 18)

    @patch("scripts.refresh.requests.get")
    def test_bip_excludes_results_and_rentals(self, get):
        today = datetime.now(timezone.utc).date().isoformat()
        get.return_value = FakeResponse(
            '<ul>'
            '<li><a href="https://blachownia.bip.net.pl/kategorie/175/artykuly/1-test">'
            'Ogłoszenie o przetargu na sprzedaż działki Blachownia</a>'
            '(Opublikowano: ' + today + ')</li>'
            '<li><a href="https://blachownia.bip.net.pl/kategorie/175/artykuly/2-test">'
            'Informacja o negatywnym wyniku przetargu na sprzedaż działki</a>'
            '(Opublikowano: ' + today + ')</li>'
            '<li><a href="https://blachownia.bip.net.pl/kategorie/175/artykuly/3-test">'
            'Przetarg na najem lokalu Blachownia</a>'
            '(Opublikowano: ' + today + ')</li>'
            '</ul>')
        results = list(refresh.bip_blachownia())
        self.assertEqual(len(results), 1)
        self.assertIn("Blachownia", results[0]["title"])

    def test_search_filters_by_locality(self):
        self.assertTrue(refresh.LOCAL.search("działka w Częstochowie"))
        self.assertFalse(refresh.LOCAL.search("nieruchomość Wrocław"))


    def test_enrichment_preserves_real_price_changes(self):
        now=datetime.now(timezone.utc)
        o={"title":"Mieszkanie 50 m²","description":"Sprzedaż · 300 000 zł · Częstochowa - dzisiaj","category":"mieszkania"}
        refresh.enrich(o,now)
        self.assertEqual(o["price_pln"],300000)
        self.assertEqual(o["area_m2"],50)
        self.assertEqual(o["location"],"Częstochowa")
        refresh.enrich(o,now)
        self.assertEqual(len(o["price_history"]),1)
        o["description"]="Sprzedaż · 270 000 zł · Częstochowa - dzisiaj"
        refresh.enrich(o,now)
        self.assertEqual([x["price_pln"] for x in o["price_history"]],[300000,270000])

    def test_no_price_from_unit_price_or_area_range(self):
        o={"title":"Mieszkania 40–80 m²","description":"Sprzedaż · 8 000 zł/m² · Częstochowa"}
        refresh.enrich(o,datetime.now(timezone.utc))
        self.assertNotIn("price_pln",o)
        self.assertNotIn("area_m2",o)

    def test_comparables_require_five_similar_apartments(self):
        group=[{"title":"Mieszkanie","category":"mieszkania","location":"Częstochowa","price_kind":"asking","price_pln":300000,"area_m2":50} for _ in range(6)]
        group[0]["price_pln"]=240000
        refresh.comparables(group)
        self.assertEqual(group[0]["relative_price_pct"],-20)
        self.assertEqual(group[0]["comparable_count"],5)
        refresh.comparables(group[:5])
        self.assertNotIn("relative_price_pct",group[0])


    def test_distance_is_symmetric(self):
        a=(50.78,18.97)
        b=(50.81,19.12)
        self.assertEqual(refresh.distance_km(a,a),0)
        self.assertAlmostEqual(refresh.distance_km(a,b),refresh.distance_km(b,a))
        self.assertTrue(10<refresh.distance_km(a,b)<12)

    def test_duplicate_groups_retain_distinct_sources(self):
        base={"title":"Przestronne mieszkanie na sprzedaż z balkonem ul. Bankowa 10","location":"Częstochowa","category":"mieszkania","price_kind":"asking","price_pln":270000,"area_m2":50}
        a=dict(base,url="https://www.olx.pl/d/oferta/test-IDx.html")
        b=dict(base,url="https://www.otodom.pl/pl/oferta/test-IDx")
        c=dict(base,url="https://www.gratka.pl/nieruchomosci/test",title="Przestronne mieszkanie na sprzedaż z balkonem ul. Wierzbowa 12",price_pln=280000)
        refresh.mark_duplicates([a,b,c])
        self.assertEqual(a["duplicate_group"],b["duplicate_group"])
        self.assertEqual(a["duplicate_count"],2)
        self.assertNotIn("duplicate_group",c)
        self.assertNotEqual(a["url"],b["url"])

    @patch("scripts.refresh.requests.get")
    def test_geodata_uses_fresh_cache(self,get):
        now=datetime.now(timezone.utc)
        data={"schema":3,"updated_at":now.isoformat(),"places":{"Blachownia":{"lat":50.78,"lon":18.97,"distance_km":0}},"national_matches":{"blachownia":[{"lat":50.78,"lon":18.97,"admin2":"2404"}]}}
        self.assertEqual(refresh.locality_data(data,now),data)
        get.assert_not_called()


    def test_opportunity_score_explains_comparables(self):
        o={"title":"Mieszkanie 50 m²","price_kind":"asking","price_pln":240000,"area_m2":50,"relative_price_pct":-20,"comparable_count":5}
        refresh.rate_opportunities([o],datetime.now(timezone.utc))
        self.assertEqual(o["opportunity"]["score"],75)
        self.assertEqual(o["opportunity"]["basis"],"comparable")

    def test_auction_score_is_not_market_discount(self):
        o={"title":"Licytacja nieruchomości","description":"Cena wywoławcza 200 000 zł · oszacowanie 300 000 zł","price_kind":"starting","price_pln":200000}
        refresh.rate_opportunities([o],datetime.now(timezone.utc))
        self.assertEqual(o["opportunity"]["score"],92)
        self.assertEqual(o["opportunity"]["basis"],"auction")
        self.assertEqual(o["opportunity"]["reference_price_pln"],300000)

    def test_no_score_without_comparison_and_risky_property(self):
        a={"title":"Dom","price_kind":"asking","price_pln":200000}
        b={"title":"Udział w mieszkaniu","price_kind":"asking","price_pln":200000,"area_m2":50,"relative_price_pct":-30,"comparable_count":8}
        c={"title":"Dom","price_kind":"asking","price_pln":200000,"price_history":[{"price_pln":250000},{"price_pln":200000}]}
        refresh.rate_opportunities([a,b,c],datetime.now(timezone.utc))
        self.assertIsNone(a["opportunity"]["score"])
        self.assertIsNone(b["opportunity"]["score"])
        self.assertEqual(c["opportunity"]["basis"],"price_drop")
        self.assertIsNone(c["opportunity"]["score"])

    def test_primary_area_with_balcony_and_not_balcony_area(self):
        a={"title":"Mieszkanie 50 m² z balkonem"}
        b={"title":"Mieszkanie z balkonem 10 m²"}
        refresh.enrich(a,datetime.now(timezone.utc))
        refresh.enrich(b,datetime.now(timezone.utc))
        self.assertEqual(a["area_m2"],50)
        self.assertNotIn("area_m2",b)


    def test_village_names_and_variants(self):
        for name in ("Łojki","Brzózka","Wyrazów","Cisie","Gać","Rększowice","Hutki","Herby","Kochanowice"):
            self.assertEqual(refresh.resolve_locality({"location_raw":name+" - dzisiaj"}),name)
        self.assertEqual(refresh.resolve_locality({"title":"Działka Aleksandria II, gmina Konopiska"}),"Aleksandria Druga")
        self.assertEqual(refresh.resolve_locality({"location_raw":"Aleksandria - dzisiaj","title":"Działka Aleksandria I"}),"Aleksandria Pierwsza")
        self.assertEqual(refresh.resolve_locality({"location_raw":"Pogodna, Kochcice, Kochanowice, lubliniecki, śląskie"}),"Kochcice")
        self.assertIsNone(refresh.resolve_locality({"location_raw":"Kędzierzyn-Koźle, Blachownia Śląska","title":"Działka Blachownia"}))
        self.assertIsNone(refresh.resolve_locality({"location_raw":"Wrocław","title":"Działka Łojki"}))

    def test_dynamic_village_index(self):
        try:
            refresh.configure_localities({"places":{"Nowa Testowa":{"distance_km":15}}})
            self.assertEqual(refresh.resolve_locality({"location_raw":"Nowa Testowa - dzisiaj"}),"Nowa Testowa")
            self.assertFalse(refresh.LOCAL.search("Wrocław"))
        finally:
            refresh.configure_localities({})

    def test_rotation_covers_priority_portal_pages(self):
        slugs=set()
        for slot in range(2):
            extra,urls,queries,villages,counties=refresh.scan_plan({},slot)
            slugs.update(extra)
            self.assertTrue(any("lubliniecki" in u for u in urls))
            self.assertTrue(any("Łojki" in q and "Wyrazów" in q for q in queries))
            self.assertTrue(any("Herby" in q and "Kochanowice" in q for q in queries))
        self.assertTrue(set(refresh.OLX_PRIORITY).issubset(slugs))


    @patch("scripts.refresh.requests.get")
    def test_regional_auction_uses_address_not_generic_title(self,get):
        get.return_value=FakeResponse('<a href="/licytacje/123/nieruchomosc">e-licytacja grunty Nieruchomość gruntowa śląskie 42-290 Łojki Początek: 10.01.2099 10:00 Cena wywołania 120 000 zł Suma oszacowania 180 000 zł</a>')
        results=list(refresh.regional_auctions())
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]["location_raw"],"Łojki")
        self.assertEqual(results[0]["auction_start"],"2099-01-10")
        self.assertIsNone(results[0]["auction_deadline"])
        refresh.enrich(results[0],datetime.now(timezone.utc))
        self.assertEqual(results[0]["price_pln"],120000)

    @patch("scripts.refresh.time.sleep")
    @patch("scripts.refresh.requests.get")
    def test_court_offset_and_duplicates(self,get,sleep):
        def card(n):
            return f'<a href="/licytacje/{n}/grunt">grunty śląskie 42-221 Częstochowa Początek: 30.12.2099 11:00 Cena wywołania 15 888,89 zł</a>'
        def listing(url,**kwargs):
            if url==refresh.KRK_COURT:
                return FakeResponse(''.join(card(i) for i in range(20))+'<li class="v-pagination__next"><button aria-disabled="false"></button></li>')
            if url==refresh.KRK_COURT+"&offset=20":return FakeResponse(card(94049))
            return FakeResponse(card(1))
        get.side_effect=listing
        hits=list(refresh.regional_auctions())
        self.assertEqual(len(hits),21)
        self.assertEqual(hits[-1]["location_raw"],"Częstochowa")
        self.assertIn("/94049/",hits[-1]["url"])

    def test_krk_does_not_confuse_court_with_property(self):
        self.assertEqual(refresh.krk_card_location("Sąd Częstochowa śląskie 42-290 Łojki Początek: 10.01.2099"),("Łojki","Łojki"))
        self.assertEqual(refresh.krk_card_location("Sąd Częstochowa śląskie 43-300 Bielsko-Biała Cena wywołania"),(None,"Bielsko-Biała"))
        self.assertEqual(refresh.krk_card_location("śląskie 42-290 Łojki (działka nr 3) Cena wywołania"),("Łojki","Łojki"))

    def test_krk_pdf_property_location_not_office(self):
        url="https://licytacje.komornik.pl/plik/123.pdf"
        fields=refresh.docs.extract_text("Kancelaria w Częstochowie. nieruchomość położona w miejscowości Łojki, gmina Blachownia.",url,"pdf_text",1)
        self.assertEqual(refresh.krk_document_location({"status":"read","fields":fields}),"Łojki")
        fields=refresh.docs.extract_text("Sąd Rejonowy w Częstochowie. Kancelaria w Blachowni.",url,"pdf_text",1)
        self.assertIsNone(refresh.krk_document_location({"status":"read","fields":fields}))
        fields=refresh.docs.extract_text("nieruchomość położona w miejscowości Łojki, gmina Blachownia.",url,"ocr",1)
        self.assertIsNone(refresh.krk_document_location({"status":"read","fields":fields}))

    def test_court_property_address_not_office(self):
        u="https://czestochowa.sr.gov.pl/example,lic,1"
        fields=refresh.docs.extract_text("Komornik przy Sądzie Rejonowym w Częstochowie. Nieruchomość położona w Blachowni, przy ul. Testowej.",u)
        self.assertEqual(fields["property_locality"][0]["value"],"Blachowni")
        self.assertEqual(refresh.krk_document_location({"fields":fields}),"Blachownia")

if __name__ == "__main__":
    unittest.main()
