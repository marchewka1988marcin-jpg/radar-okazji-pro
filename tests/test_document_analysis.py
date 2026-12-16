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


    def test_net_gross_and_deadline_time(self):
        f=d.extract_text("Cena wywoławcza netto: 100 000 PLN. Cena wywoławcza 123 000 zł brutto. Termin wpłaty wadium: 8.01.2027, godz. 14:30. Przetarg odbędzie się w dniu 12 stycznia 2027 o godz. 10.15.", "https://www.pkp.pl/test", "pdf_text", 3)
        self.assertEqual(f["starting_price_net"][0]["value"],100000)
        self.assertEqual(f["starting_price_gross"][0]["value"],123000)
        self.assertNotIn("starting_price",f)
        self.assertEqual(f["deposit_deadline_time"][0]["value"],"14:30")
        self.assertEqual(f["event_date_time"][0]["value"],"10:15")
        self.assertTrue(d.safe_url("https://www.pkp.pl/test","pkp.pl"))
        self.assertFalse(d.safe_url("https://www.srk.com.pl/test","pkp.pl"))

    def test_resume_ocr_only_for_same_pdf(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import time
        url="https://amw.com.pl/sample.pdf"
        def run(args,*_):
            if args[0]=="pdftotext":
                return SimpleNamespace(stdout=b"\f\f")
            if args[0]=="tesseract":
                return SimpleNamespace(stdout=b"Wadium 12000 PLN.")
            return SimpleNamespace(stdout=b"")
        with patch.object(d,"pdf_page_count",return_value=2),patch.object(d,"large_image_pages",return_value={1,2}),patch.object(d.shutil,"which",return_value="/tool"),patch.object(d,"bounded_run",side_effect=run):
            f,a=d.analyze_pdf(b"%PDF-one",url,time.monotonic()+10,[1])
            self.assertEqual(a["ocr_done_pages"],[1])
            self.assertEqual(a["ocr_pending_pages"],[2])
            self.assertEqual(a["status"],"partial_scan")
            self.assertTrue(a["limited"])
            g,b=d.analyze_pdf(b"%PDF-one",url,time.monotonic()+10,[1],a,f)
            self.assertEqual(b["ocr_done_pages"],[1,2])
            self.assertEqual(b["pages_read"],2)
            self.assertEqual(b["status"],"ocr_review")
            self.assertEqual({r["page"] for r in g["deposit"]},{1,2})
            self.assertIsNone(d.trusted_value({"status":"review","fields":g},"deposit"))
            _,c=d.analyze_pdf(b"%PDF-new",url,time.monotonic()+10,[1],b,g)
            self.assertEqual(c["ocr_done_pages"],[1])
            self.assertEqual(c["ocr_pending_pages"],[2])

    def test_mixed_page_with_text_header_needs_ocr(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import time
        def run(args,*_):
            if args[0]=="pdftotext":
                return SimpleNamespace(stdout=b"Official header with more than forty visible characters and footer.\f")
            if args[0]=="tesseract":
                return SimpleNamespace(stdout=b"Cena wywolawcza 120000 PLN.")
            return SimpleNamespace(stdout=b"")
        with patch.object(d,"pdf_page_count",return_value=1),patch.object(d,"large_image_pages",return_value={1}),patch.object(d.shutil,"which",return_value="/tool"),patch.object(d,"bounded_run",side_effect=run):
            f,a=d.analyze_pdf(b"%PDF-test","https://www.pkp.pl/test.pdf",time.monotonic()+10,[1])
        self.assertEqual(a["ocr_done_pages"],[1])
        self.assertEqual(f["starting_price"][0]["value"],120000)
        self.assertEqual(f["starting_price"][0]["method"],"ocr")

    def test_unavailable_keeps_previous_fields(self):
        from unittest.mock import patch
        now=datetime.now(timezone.utc)
        offer={"url":"https://amw.com.pl/sample.pdf","document_analysis":{"version":2,"status":"read","fields":{"deposit":[{"value":1000,"method":"pdf_text"}]}}}
        with patch.object(d,"analyze_offer",return_value={"status":"unavailable"}):
            d.process_batch([offer],now,limit=1)
        self.assertEqual(offer["document_analysis"]["fields"]["deposit"][0]["value"],1000)
        self.assertEqual(offer["document_analysis"]["last_attempt_status"],"unavailable")

# Integration fixture generated without external document libraries.
def _pdf(objects):
    result=bytearray(b"%PDF-1.4\n")
    offsets=[0]
    for i,body in enumerate(objects,1):
        offsets.append(len(result));result.extend(f"{i} 0 obj\n".encode()+body+b"\nendobj\n")
    xref=len(result)
    result.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for o in offsets[1:]:result.extend(f"{o:010d} 00000 n \n".encode())
    result.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(result)

def _stream(data,extra=b""):
    return b"<< /Length "+str(len(data)).encode()+b" "+extra+b" >>\nstream\n"+data+b"\nendstream"

class LiveOcrIntegration(unittest.TestCase):
    def test_real_pdf_text_and_image_ocr(self):
        import pathlib, tempfile, time, subprocess, shutil, re, zlib
        for x in ("pdftotext","pdftoppm","pdfinfo","pdfimages","tesseract"):
            if not shutil.which(x):self.skipTest(x+" unavailable")
        languages=subprocess.check_output(["tesseract","--list-langs"],stderr=subprocess.STDOUT).decode()
        if not re.search(r"(?m)^pol$",languages):self.skipTest("Polish OCR unavailable")
        catalog=b"<< /Type /Catalog /Pages 2 0 R >>"
        pages=b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
        font=b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
        page=b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        text=b"BT /F1 28 Tf 40 720 Td (Wadium 12000 PLN.) Tj 0 -55 Td (Cena wywolawcza 120000 PLN.) Tj ET"
        url="https://www.pkp.pl/test.pdf"
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/"text.pdf";p.write_bytes(_pdf([catalog,pages,page,font,_stream(text)]))
            f,doc=d.analyze_pdf(p.read_bytes(),url,time.monotonic()+45,[2])
            self.assertEqual(doc["status"],"text")
            self.assertEqual(f["deposit"][0]["value"],12000)
            prefix=pathlib.Path(td)/"image"
            subprocess.run(["pdftoppm","-f","1","-l","1","-scale-to","1800","-gray","-singlefile",str(p),str(prefix)],check=True,capture_output=True,timeout=12)
            raw=prefix.with_suffix(".pgm").read_bytes()
            m=re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s",raw)
            self.assertIsNotNone(m)
            w,h=map(int,m.groups());image=raw[m.end():];self.assertEqual(len(image),w*h)
            # Machine-readable header plus raster body: previous code skipped OCR here.
            mixed=b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> /XObject << /Im 6 0 R >> >> /Contents 5 0 R >>"
            commands=b"q 595 0 0 842 0 0 cm /Im Do Q BT /F1 10 Tf 20 20 Td (Machine readable header and footer of this official notice.) Tj ET"
            bitmap=_stream(zlib.compress(image),f"/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode".encode())
            f,doc=d.analyze_pdf(_pdf([catalog,pages,mixed,font,_stream(commands),bitmap]),url,time.monotonic()+60,[2])
            self.assertEqual(doc["status"],"ocr_review")
            self.assertEqual(doc["pages_total"],1)
            self.assertEqual(doc["ocr_done_pages"],[1])
            self.assertEqual(f["deposit"][0]["value"],12000)
            self.assertEqual(f["deposit"][0]["method"],"ocr")
