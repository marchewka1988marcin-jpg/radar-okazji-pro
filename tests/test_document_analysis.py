import unittest
from datetime import datetime, timezone
from scripts import document_analysis as d

class DocumentTests(unittest.TestCase):
    def test_explicit_fields(self):
        f=d.extract_text("Cena wywoławcza 120 000,00 zł. Suma oszacowania 180 000 zł. Wadium 12 000 zł. Działka nr 44/4. Powierzchnia działki 0,1200 ha. Przetarg odbędzie się w dniu 12 stycznia 2027. Termin wpłaty wadium: 8.01.2027.","https://blachownia.bip.net.pl/test","pdf_text",2)
        self.assertEqual(f["starting_price"][0]["value"],120000)
        self.assertEqual(f["estimate"][0]["value"],180000)
        self.assertEqual(f["deposit"][0]["value"],12000)
        self.assertEqual(f["parcels"][0]["value"],"44/4")
        self.assertEqual(f["land_area_m2"][0]["value"],1200)
        self.assertEqual(f["event_date"][0]["value"],"2027-01-12")
        self.assertEqual(f["deposit_deadline"][0]["value"],"2027-01-08")
        self.assertEqual(f["starting_price"][0]["page"],2)
    def test_ocr_and_conflicting_fields_not_automatic(self):
        a={"status":"review","fields":{"starting_price":[{"value":100000,"method":"ocr"}]},"conflicts":[]}
        self.assertIsNone(d.trusted_value(a,"starting_price"))
        a["fields"]["starting_price"]=[{"value":100000,"method":"pdf_text"},{"value":200000,"method":"html"}]
        a["conflicts"]=["starting_price"]
        self.assertIsNone(d.trusted_value(a,"starting_price"))
    def test_no_multi_lot_merge(self):
        now=datetime.now(timezone.utc)
        o={"url":"https://blachownia.bip.net.pl/test","document_analysis":{"checked_at":now.isoformat(),"status":"read","fields":{"parcels":[{"value":"1","method":"pdf_text"},{"value":"2","method":"pdf_text"}],"starting_price":[{"value":100000,"method":"pdf_text"}]}}}
        d.apply_fields(o,now)
        self.assertNotIn("price_pln",o)
    def test_allowlist(self):
        self.assertTrue(d.safe_url("https://blachownia.bip.net.pl/test"))
        self.assertFalse(d.safe_url("https://blachownia.bip.net.pl.evil.test/test"))
        self.assertFalse(d.safe_url("http://blachownia.bip.net.pl/test"))
        self.assertFalse(d.safe_url("https://127.0.0.1/test"))
    def test_amount_formats(self):
        self.assertEqual(d.amount("120.000,00"),120000)
        self.assertEqual(d.amount("120 000"),120000)
