"""Bounded public listing and document analysis. No external AI API or full-text storage."""
import re, json, time, tempfile, subprocess, shutil, urllib.parse, hashlib
from datetime import datetime, timezone, timedelta
from pathlib import Path
from collections import defaultdict
import requests
from bs4 import BeautifulSoup

MAX_BYTES=20*1024*1024
MAX_HTML=2*1024*1024
MAX_PAGES=40
MAX_ATTACHMENTS=6
OCR_BATCH_PAGES=12
OCR_PER_DOCUMENT=6
ANALYSIS_VERSION=3
HEAD={"User-Agent":"Mozilla/5.0 (compatible; RadarOkazji/4.0; public notices)"}
OFFICIAL_HOSTS={"czestochowa.sr.gov.pl","alertyprzetargowe.pl","www.alertyprzetargowe.pl","csmnp.com.pl","www.csmnp.com.pl","www.nieruchomoscikowr.gov.pl","nieruchomoscikowr.gov.pl","elicytacje.mf.gov.pl","konopiska.pl","www.konopiska.pl","www.bip.konopiska.akcessnet.net","www.bip.konopiska.pl","bip.konopiska.pl","www.otoprzetargi.pl","otoprzetargi.pl","blachownia.bip.net.pl","bip.czestochowa.pl","lubliniec.bip.info.pl","gminaklobuck.pl","herby.bipgmina.pl","bip.kochanowice.pl","www.bip.wreczyca-wielka.akcessnet.net","bip.wreczyca-wielka.akcessnet.net","licytacje.komornik.pl","www.czestochowa-komornik.com.pl","gov.pl","www.gov.pl","krz.ms.gov.pl","amw.com.pl","www.amw.com.pl"}
OFFICIAL_HOSTS.update({"pkp.pl","www.pkp.pl","www.poczta-polska.pl","poczta-polska.pl","www.srk.com.pl","srk.com.pl","www.tauron.pl","tauron.pl","www.nieruchomosci.orange.pl","nieruchomosci.orange.pl","nieruchomosci.pkobp.pl","www.zus.pl","zus.pl","www.pgg.pl","pgg.pl","www.gkpge.pl","gkpge.pl","pgegiek.pl","www.pgegiek.pl"})
OFFICIAL_HOSTS.update({"nieruchomosci.poczta-polska.pl","nieruchomosci.tauron.pl"})
OFFICIAL_HOSTS.update({"psz.zus.pl","bip.zus.pl","bip.pgg.pl","nieruchomosci.gkpge.pl","pgedystrybucja.pl","www.pgedystrybucja.pl"})
MARKET_HOSTS={"morizon.pl","www.morizon.pl","adresowo.pl","www.adresowo.pl","www.olx.pl","olx.pl","www.otodom.pl","otodom.pl","posrednik.pl","www.posrednik.pl","gratka.pl","www.gratka.pl"}
AMOUNT=r'(?<![\d.,])(?:\d{1,3}(?:[ .\u00a0\u202f]\d{3})+|\d+)(?:[,.]\d{1,2})?(?![\d.,])'
AREA=r'(?<![\d.,])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[,.]\d{1,4})?(?![\d.,])'
DATE=r'(?:\d{1,2}[./-]\d{1,2}[./-]20\d{2}|\d{1,2}\s+(?:stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|września|października|listopada|grudnia)\s+20\d{2})'
MONTHS=dict(zip("stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia".split(),range(1,13)))

def amount(s):
 s=re.sub(r'\s','',s)
 if "," in s:s=s.replace(".","").replace(",",".")
 elif re.fullmatch(r'\d{1,3}(?:\.\d{3})+',s):s=s.replace(".","")
 try:
  n=float(s)
  return n if 0<n<1e11 else None
 except ValueError:return None

def date_value(s):
 try:
  if re.match(r'\d{1,2}[./-]',s):
   d,m,y=map(int,re.split(r'[./-]',s))
  else:
   d,m,y=s.lower().split();d,y=int(d),int(y);m=MONTHS[m]
  return datetime(y,m,d).date().isoformat()
 except (ValueError,KeyError):return None

def safe_url(url,host=None):
 try:
  p=urllib.parse.urlsplit(url)
  return p.scheme=="https" and not p.username and not p.password and p.port in (None,443) and (p.hostname in OFFICIAL_HOSTS|MARKET_HOSTS or bool(p.hostname and re.fullmatch(r"[a-z0-9-]+\.nieruchomosci-online\.pl",p.hostname))) and (host is None or (p.hostname or "").removeprefix("www.")==host.removeprefix("www."))
 except (ValueError,TypeError):return False

def download(url,deadline,host=None):
 # Only public, allowlisted HTTPS hosts; no auth, no bypass, no arbitrary redirects.
 for _ in range(3):
  if not safe_url(url,host) or time.monotonic()>deadline:raise ValueError("outside allowed source or time budget")
  with requests.get(url,headers=HEAD,timeout=(4,8),stream=True,allow_redirects=False) as r:
   if r.is_redirect:
    url=urllib.parse.urljoin(url,r.headers.get("Location",""));continue
   r.raise_for_status()
   data=bytearray()
   for chunk in r.iter_content(65536):
    data.extend(chunk)
    if len(data)>MAX_BYTES or time.monotonic()>deadline:raise ValueError("document size/time limit")
   return bytes(data),url,r.headers.get("Content-Type","")
 raise ValueError("redirect limit")

def record(out,key,value,url,method,page=None):
 if value is None or value=="":return
 row={"value":value,"url":url,"method":method}
 if page is not None:row["page"]=page
 if not any(x==row for x in out[key]):out[key].append(row)

def extract_text(text,url,method="html",page=None):
 # Explicitly labelled fields only; no guessing from unlabeled table cells.
 text=re.sub(r'\s+',' ',text.replace("\xad","").replace("−","-").replace("㎡","m²")).strip()
 out=defaultdict(list)
 # Only explicit property location syntax. Do not use the bailiff or court address.
 if urllib.parse.urlsplit(url).hostname in OFFICIAL_HOSTS:
  for m in re.finditer(r'(?i:\b(?:nieruchomoś[ćci]+|działk\w*|lokal\w*)[^.;]{0,100}?\bpołożon\w*\s+(?:w\s+)?miejscowości\s*[:–-]?\s*)([A-ZĄĆĘŁŃÓŚŹŻ][\wąęćłńóśźż-]*(?:\s+[A-ZĄĆĘŁŃÓŚŹŻ][\wąęćłńóśźż-]*){0,3})(?=\s*(?:[,;.]|\b(?:przy|gmina|gm|powiat|obręb|o\s+powierzchni)\b|$))',text):
   record(out,"property_locality",m[1],url,method,page)
  # Public asset notice classification. These flags are evidence, not prices.
  if re.search(r"(?:sprzeda[żżyą]|zbyci[aeu])[^.;]{0,180}(?:nieruchomoś|działk|grunt|lokal|mieszkan|budyn)|(?:nieruchomoś|działk|grunt|lokal|mieszkan|budyn)[^.;]{0,100}(?:na sprzedaż|przeznaczon\w* do sprzedaży)",text,re.I):
   record(out,"property_sale_notice","sale",url,method,page)
  if re.search(r"art\.?\s*40\s*a\b|(?:wyłącznie|jedynie|tylko)\s+(?:dla\s+)?(?:pracownik|był\w*\s+pracownik|najemc|uprawnion)",text,re.I):
   record(out,"sale_restricted","restricted",url,method,page)
  if re.search(r"przetarg\w*\s+(?:(?:ustn|pisemn)\w*\s+)?nieograniczon|nieograniczon\w*\s+przetarg",text,re.I):
   record(out,"public_property_tender","open",url,method,page)
  # Property-specific inflected addresses used in actual notices; never a court or office address.
  for m in re.finditer(r'(?i:\b(?:nieruchomoś[ćci]+|działk\w*|lokal\w*)[^.;]{0,100}?\b(?:położon\w*|zlokalizowan\w*)\s+(?:w\s+(?:miejscowości\s+)?|pod\s+adresem\s*[:–-]?\s*)(?:\d{2}-\d{3}\s+)?)([A-ZĄĆĘŁŃÓŚŹŻ][\wąęćłńóśźż-]*(?:\s+[A-ZĄĆĘŁŃÓŚŹŻ][\wąęćłńóśźż-]*){0,3})(?=\s*(?:[,;.]|\b(?:przy|gmina|gm|powiat|obręb|ulica|ul|o\s+powierzchni)\b|$))',text):
   record(out,"property_locality",m[1],url,method,page)
 labels={
  "starting_price":r'cena\s+wywo[łl]awcza|cena\s+wywo[łl]ania',
  "estimate":r'suma\s+oszacowania|wartość\s+oszacowania|wartość\s+szacunkowa|oszacowanie',
  "deposit":r'wadium|rękojmia',
  "asking_price":r'cena\s+ofertowa|cena\s+sprzedaży',
 }
 for key,label in labels.items():
  # VAT qualifiers before or after the amount must stay explicit; net is not a gross price.
  pattern=r'\b(?:'+label+r')\s*(?:nieruchomości|działki|lokalu)?\s*(?:\(?(netto|brutto)\)?)?\s*(?:wynosi|w\s+wysokości|ustalona\s+na\s+kwotę)?\s*[:–-]?\s*('+AMOUNT+r')\s*(?:z[łl](?:otych)?|PLN)\b(?!\s*/)(?:\s*\(?(netto|brutto)\)?)?'
  for m in re.finditer(pattern,text,re.I):
   qualifier=(m[1] or m[3] or "").lower()
   if m[1] and m[3] and m[1].lower()!=m[3].lower():continue
   n=amount(m[2]);target=key
   if key in ("starting_price","asking_price") and qualifier:target=key+"_"+("net" if qualifier=="netto" else "gross")
   record(out,target,n,url,method,page)
 for m in re.finditer(r'\b(?:powierzchnia\s+(?:użytkowa\s+(?:lokalu|mieszkania)|lokalu|mieszkania)|pow\.\s*użytkowa\s+(?:lokalu|mieszkania))\s*[:–-]?\s*('+AREA+r')\s*(m²|m2)(?!\w)',text,re.I):
  record(out,"unit_area_m2",float(re.sub(r"\s","",m[1]).replace(",",".")),url,method,page)
 for m in re.finditer(r'\b(?:powierzchnia\s+(?:działki|gruntu|nieruchomości\s+gruntowej)|pow\.\s+działki)\s*[:–-]?\s*('+AREA+r')\s*(m²|m2|ha)(?!\w)',text,re.I):
  n=float(re.sub(r"\s","",m[1]).replace(",","."));record(out,"land_area_m2",round(n*(10000 if m[2].lower()=="ha" else 1),2) if n else None,url,method,page)
 for m in re.finditer(r'\b(?:powierzchnia\s+(?:użytkowa\s+)?(?:domu|budynku)|pow\.\s+użytkowa\s+domu)\s*[:–-]?\s*('+AREA+r')\s*(m²|m2)(?!\w)',text,re.I):
  record(out,"building_area_m2",float(re.sub(r"\s","",m[1]).replace(",",".")),url,method,page)
 for m in re.finditer(r'\b(?:działk(?:a|i|ę|ek|ami)|dz\.)\s*(?:ewidencyjn\w*\s*)?(?:nr|numer(?:y)?)\.?\s*[: ]?\s*(\d{1,7}(?:/\d{1,5})?(?:\s*(?:,|i|oraz)\s*\d{1,7}(?:/\d{1,5})?){0,12})',text,re.I):
  for p in re.findall(r'\d+(?:/\d+)?',m[1]):record(out,"parcels",p,url,method,page)
 for m in re.finditer(r'\b[A-Z]{2}\d[A-Z]/\d{8}/\d\b',text):record(out,"land_register",m[0],url,method,page)
 for m in re.finditer(r'\b(?:obręb(?:ie|u)?(?:\s+ewidencyjn\w*)?)\s*[:–-]?\s*(\d{1,4}|[A-ZŁŚŻŹĆŃÓĘĄ][a-ząćęłńóśźż]+(?:\s+(?:I{1,3}|Pierwsza|Druga|[A-ZŁŚŻŹĆŃÓĘĄ][a-ząćęłńóśźż]+))?)',text):record(out,"district",m[1],url,method,page)
 for key,pattern in {
  "event_date":r'(?:termin\s+(?:licytacji|przetargu|rokowań)|(?:licytacja|przetarg|rokowania)\s+(?:odbędzie\s+się|odbędą\s+się|rozpocznie\s+się)(?:\s+w\s+dniu)?|przetarg\s+w\s+dniu)\s*[:–-]?\s*',
  "deposit_deadline":r'(?:termin\s+(?:wpłaty|wniesienia)\s+(?:wadium|rękojmi)|(?:wadium|rękojmię)\s+(?:należy\s+)?(?:wpłacić|wnieść)(?:\s+najpóźniej)?\s+do(?:\s+dnia)?)\s*[:–-]?\s*',
  "submission_deadline":r'(?:termin\s+składania\s+ofert|oferty\s+(?:należy\s+)?składać\s+do(?:\s+dnia)?|termin\s+ składania\s+ofert)(?:\s+upływa)?\s*[:–-]?\s*(?:w\s+dniu\s+|do\s+dnia\s+)?',
  "end_date":r'(?:termin\s+zakończenia\s+licytacji|zakończenie\s+licytacji|licytacja\s+zakończy\s+się(?:\s+w\s+dniu)?)\s*[:–-]?\s*'
 }.items():
  for m in re.finditer(pattern+"("+DATE+")"+r"(?:\s*[,;]?\s*(?:o\s+)?godz(?:ina|inie|\.)?\s*[:–-]?\s*(\d{1,2})[:.](\d{2}))?",text,re.I):
   record(out,key,date_value(m[1]),url,method,page)
   if m[2] is not None and 0<=int(m[2])<24 and 0<=int(m[3])<60:
    record(out,key+"_time",f"{int(m[2]):02d}:{int(m[3]):02d}",url,method,page)
 return out

def merge(dst,src):
 for k,rows in src.items():
  for r in rows:record(dst,k,r["value"],r["url"],r["method"],r.get("page"))

def bounded_run(args,deadline,timeout):
 remaining=deadline-time.monotonic()
 if remaining<=0:raise subprocess.TimeoutExpired(args,0)
 return subprocess.run(args,capture_output=True,timeout=min(timeout,remaining),check=True)

def pdf_page_count(p,deadline):
 if not shutil.which("pdfinfo"):return None
 try:
  r=bounded_run(["pdfinfo",str(p)],deadline,8)
  m=re.search(rb"(?m)^Pages:\s*(\d+)\s*$",r.stdout)
  return int(m[1]) if m and int(m[1])>0 else None
 except (OSError,subprocess.SubprocessError):return None

def large_image_pages(p,deadline):
 # A scanned main image can coexist with machine-readable headers or footers.
 if not shutil.which("pdfimages"):return set()
 try:
  r=bounded_run(["pdfimages","-f","1","-l",str(MAX_PAGES),"-list",str(p)],deadline,8)
  pages=set()
  for line in r.stdout.decode("utf-8","replace").splitlines():
   cols=line.split()
   if len(cols)>=5 and cols[0].isdigit() and cols[2]=="image" and cols[3].isdigit() and cols[4].isdigit():
    if int(cols[3])>=650 and int(cols[4])>=650:pages.add(int(cols[0]))
  return pages
 except (OSError,subprocess.SubprocessError):return set()

def analyze_pdf(data,url,deadline,ocr_budget,previous=None,previous_fields=None):
 fields=defaultdict(list)
 digest=hashlib.sha256(data).hexdigest()
 info={"url":url,"type":"PDF","status":"text","sha256":digest,"pages_read":0,"text_pages":0,"ocr_pages":0,"ocr_done_pages":[],"ocr_pending_pages":[]}
 previous=previous or {};previous_fields=previous_fields or {}
 if previous.get("sha256")==digest:
  done={i for i in previous.get("ocr_done_pages",[]) if type(i)is int and 1<=i<=MAX_PAGES}
  # Carry only explicitly extracted OCR fields from exactly this unchanged PDF.
  for key,rows in previous_fields.items():
   for r in rows:
    if r.get("url")==url and r.get("method")=="ocr" and r.get("page") in done:
     record(fields,key,r["value"],url,"ocr",r["page"])
 else:done=set()
 with tempfile.TemporaryDirectory() as td:
  p=Path(td)/"input.pdf";p.write_bytes(data)
  total=pdf_page_count(p,deadline);info["pages_total"]=total
  pages=[];text_failed=False
  if shutil.which("pdftotext"):
   try:
    r=bounded_run(["pdftotext","-f","1","-l",str(min(total or MAX_PAGES,MAX_PAGES)),"-layout",str(p),"-"],deadline,15)
    pages=r.stdout.decode("utf-8","replace").split("\f")
    if pages and not pages[-1].strip():pages.pop()
   except (OSError,subprocess.SubprocessError):text_failed=True
  else:text_failed=True
  if total is None and not pages:
   info["status"]="reader_unavailable" if not shutil.which("pdftotext") else "unreadable";info["limited"]=True;return fields,info
  count=min(total or len(pages),MAX_PAGES)
  if total is None or total>MAX_PAGES:info["limited"]=True
  if len(pages)<count:pages+=[""]*(count-len(pages))
  images=large_image_pages(p,deadline)
  needs=[];text_ok=set()
  for i,txt in enumerate(pages[:count],1):
   if time.monotonic()>deadline:
    info["limited"]=True;needs.extend(range(i,count+1));break
   meaningful=len(re.sub(r"\s","",txt))
   extracted=extract_text(txt,url,"pdf_text",i) if meaningful else {}
   merge(fields,extracted)
   # OCR scan-only, damaged text and image-backed sparse/mixed pages.
   corrupt=txt.count("\ufffd")>max(3,meaningful//10)
   if text_failed or (meaningful<40 and not extracted) or corrupt or (i in images and (meaningful<600 or not extracted)):
    needs.append(i)
   else:text_ok.add(i)
  done.intersection_update(needs)
  used=0
  for i in needs:
   if i in done:continue
   if used>=OCR_PER_DOCUMENT or ocr_budget[0]<=0 or time.monotonic()>deadline or not shutil.which("tesseract") or not shutil.which("pdftoppm"):continue
   used+=1;ocr_budget[0]-=1
   try:
    image=Path(td)/"page"
    bounded_run(["pdftoppm","-f",str(i),"-l",str(i),"-scale-to","2400","-singlefile","-png",str(p),str(image)],deadline,12)
    z=bounded_run(["tesseract",str(image)+".png","stdout","-l","pol+eng","--psm","3"],deadline,20)
    merge(fields,extract_text(z.stdout.decode("utf-8","replace"),url,"ocr",i))
    done.add(i);info["ocr_pages"]+=1
   except (OSError,subprocess.SubprocessError):pass
  pending=sorted(set(needs)-done)
  info["ocr_done_pages"]=sorted(done);info["ocr_pending_pages"]=pending
  info["text_pages"]=len(text_ok);info["pages_read"]=len(text_ok|done)
  if pending or info.get("limited"):
   info["status"]="partial_scan";info["limited"]=True
  elif done:info["status"]="ocr_review"
  elif not count:info["status"]="partial_scan";info["limited"]=True
 return fields,info

def structured_market(soup,url):
 out=defaultdict(list)
 # Only one identifiable real-estate item, not aggregate prices or development ranges.
 items=[]
 def visit(x):
  if isinstance(x,list):
   for y in x:visit(y)
  elif isinstance(x,dict):
   typ=x.get("@type","");typ=typ if isinstance(typ,list) else [typ]
   if any(t in ("Apartment","House","SingleFamilyResidence","Residence","RealEstateListing","Product","Land","Plot","Accommodation") for t in typ):
    items.append(x)
   for k in ("@graph","mainEntity","itemOffered"):
    if k in x:visit(x[k])
   offer=x.get("offers")
   if isinstance(offer,dict) and isinstance(offer.get("itemOffered"),dict):visit(offer["itemOffered"])
 for el in soup.select('script[type="application/ld+json"]'):
  try:visit(json.loads(el.string or el.get_text()))
  except (ValueError,TypeError):pass
 # RealEstateListing may wrap its one property. Prefer a unique leaf.
 def same_url(a,b):
  if not a or not b:return False
  p=urllib.parse.urlsplit(a);q=urllib.parse.urlsplit(b)
  return (p.hostname or "").removeprefix("www.")==(q.hostname or "").removeprefix("www.") and p.path.rstrip("/")==q.path.rstrip("/")
 # Exact URL match permits extracting one item from a structured list/detail graph.
 matched=[x for x in items if same_url(x.get("url"),url) or (isinstance(x.get("offers"),dict) and same_url(x["offers"].get("url"),url))]
 if len(matched)==1:
  root=matched[0];offer=root.get("offers")
  nested=offer.get("itemOffered") if isinstance(offer,dict) else None
  item=nested if isinstance(nested,dict) else root
 else:
  leaves=[x for x in items if not any(k in x for k in ("mainEntity","itemOffered")) and not (isinstance(x.get("offers"),dict) and isinstance(x["offers"].get("itemOffered"),dict))]
  if len(leaves)!=1:return out
  item=leaves[0];offer=item.get("offers")
  if not offer:
   parents=[x.get("offers") for x in items if x is not item and isinstance(x.get("offers"),dict)]
   if len(parents)==1:offer=parents[0]
 if isinstance(offer,dict) and offer.get("@type")!="AggregateOffer" and offer.get("priceCurrency")=="PLN":
  try:
   p=float(offer.get("price"))
   if 1000<=p<1e10:record(out,"asking_price",p,url,"structured")
  except (ValueError,TypeError):pass
 size=item.get("floorSize")
 if not size:
  props=item.get("additionalProperty") or []
  props=[props] if isinstance(props,dict) else props
  matches=[p for p in props if isinstance(p,dict) and p.get("name")=="Powierzchnia" and p.get("unitCode") in ("MTK","m2","m²")]
  if len(matches)==1:size=matches[0]
 if isinstance(size,dict) and size.get("unitCode") in ("MTK","m2","m²"):
  try:
   n=float(size.get("value"))
   types=item.get("@type","");types=types if isinstance(types,list) else [types]
   key="building_area_m2" if any(t in ("House","SingleFamilyResidence") for t in types) else "land_area_m2" if any(t in ("Land","Plot","Place","LandParcel") for t in types) or (size is not item.get("floorSize") and re.search(r"/(?:dzialka|grunt)-",url)) else "unit_area_m2"
   if 1<=n<(1e8 if key=="land_area_m2" else 10000):record(out,key,n,url,"structured")
  except (ValueError,TypeError):pass
 return out

def detail_market_fields(soup,url,o):
 from offer_values import kind, card_area, single
 out=structured_market(soup,url)
 if urllib.parse.urlsplit(url).hostname in ("olx.pl","www.olx.pl"):
  p=soup.select_one('[data-testid="ad-price-container"],[data-testid="ad-price"]')
  if p:
   txt=p.get_text(" ",strip=True)
   m=re.fullmatch(r'\s*('+AMOUNT+r')\s*(?:zł|PLN)(?:\s*do negocjacji)?\s*',txt,re.I)
   if m:record(out,"asking_price",amount(m[1]),url,"html")
  sizes=[]
  for p in soup.select('[data-testid="ad-parameters-container"] p,[data-testid="ad-parameters"] p,[data-testid="ad-params"] p'):
   txt=p.get_text(" ",strip=True)
   m=re.match(r'^\s*Powierzchnia\s*:\s*(.+)$',txt,re.I)
   if m:sizes.append(card_area(m[1]))
   merge(out,extract_text(txt,url))
  size=single(sizes)
  key={"unit":"unit_area_m2","building":"building_area_m2","land":"land_area_m2"}.get(kind(o))
  if key and size:record(out,key,size,url,"html")
 return out

def analyze_offer(o,deadline,ocr_budget,follow_notice=True):
 url=o["url"];host=urllib.parse.urlsplit(url).hostname
 official=host in OFFICIAL_HOSTS
 now=datetime.now(timezone.utc).isoformat()
 result={"version":ANALYSIS_VERSION,"checked_at":now,"status":"unreadable","fields":{},"documents":[],"conflicts":[]}
 all_fields=defaultdict(list)
 prior=o.get("document_analysis") or {}
 prior_docs={d.get("url"):d for d in prior.get("documents",[]) if isinstance(d,dict)}
 prior_fields=prior.get("fields",{})
 def read_pdf(data,actual):
  return analyze_pdf(data,actual,deadline,ocr_budget,prior_docs.get(actual),prior_fields)
 try:
  data,actual,ctype=download(url,deadline,host)
  if data.startswith(b"%PDF"):
   fields,doc=read_pdf(data,actual);merge(all_fields,fields);result["documents"].append(doc)
  else:
   if len(data)>MAX_HTML:raise ValueError("HTML too large")
   soup=BeautifulSoup(data,"html.parser")
   if official:
    # Collect same-host relevant downloadable links before stripping page chrome.
    links=[];notices=[]
    for a in soup.select("a[href]"):
     href=urllib.parse.urldefrag(urllib.parse.urljoin(actual,a["href"]))[0];label=a.get_text(" ",strip=True)
     path=urllib.parse.urlsplit(href).path.lower()
     if follow_notice and host=="licytacje.komornik.pl" and safe_url(href,host) and re.search(r'/wyszukiwarka/obwieszczenia-o-licytacji/\d+/',path) and href!=actual and href not in notices:
      notices.append(href)
     if safe_url(href,host) and (path.endswith(".pdf") or re.search(r"\bpobierz\s+pdf\b",label,re.I) or re.search(r'\bpdf\b|ogłoszenie|obwieszczenie|warunki przetargu',label,re.I) and re.search(r'zalacznik|załącznik|attachment|download|/plik|/file|pobierz',path,re.I)):
      if not re.search(r"instrukcj|pomoc|polityk|regulamin.serwisu|dostepnosc",path+" "+label.lower()) and href not in [x[1] for x in links]:links.append((0 if re.search(r"ogłoszenie|obwieszczenie|warunki|przetarg|notice",label+" "+path,re.I) else 1,href))
    for el in soup.select("script,style,nav,header,footer,aside"):el.decompose()
    article=soup.select_one("article,main,[role=main],#content,.content")
    if article is not None:merge(all_fields,extract_text(article.get_text(" ",strip=True),actual))
    else:merge(all_fields,extract_text(soup.get_text(" ",strip=True),actual))
    links.sort(key=lambda x:x[0])
    for _,href in links[:MAX_ATTACHMENTS]:
     if time.monotonic()>deadline:result["limited"]=True;break
     try:
      pdf,final,_=download(href,deadline,host)
      if not pdf.startswith(b"%PDF"):
       if href.lower().split("?")[0].endswith(".pdf"):result["documents"].append({"url":href,"type":"PDF","status":"unreadable"})
       continue
      fields,doc=read_pdf(pdf,final)
      merge(all_fields,fields);result["documents"].append(doc)
     except (requests.RequestException,ValueError,OSError) as exc:result["documents"].append({"url":href,"type":"PDF","status":"unreadable"})
    if len(links)>MAX_ATTACHMENTS:result["limited"]=True
    if notices and time.monotonic()<deadline:
     related=analyze_offer({"url":notices[0],"document_analysis":prior},deadline,ocr_budget,follow_notice=False)
     if related.get("status") in ("unavailable","unreadable"):result["related_notice_status"]=related["status"]
     merge(all_fields,related.get("fields",{}))
     result["documents"].extend(related.get("documents",[]))
     if related.get("limited"):result["limited"]=True
   else:
    merge(all_fields,detail_market_fields(soup,actual,o))
    # Do not scrape generic prices from suggested ads or surrounding site content.
  result["status"]="read" if all_fields else "no_fields"
  if any(d.get("status")!="text" for d in result["documents"]):result["status"]="review"
  if any(d.get("limited") for d in result["documents"]):result["limited"]=True
  if result.get("limited"):result["status"]="review"
  result["fields"]={k:v[:12] for k,v in all_fields.items()}
  for k,rows in all_fields.items():
   if k not in ("parcels","land_register","district") and len({r["value"] for r in rows})>1:result["conflicts"].append(k)
  if result["conflicts"]:result["status"]="review"
 except (requests.RequestException,ValueError,OSError,TypeError) as exc:
  result["status"]="unavailable";result["error"]=type(exc).__name__
 return result

def trusted_value(analysis,key):
 if not analysis or analysis.get("status") in ("unavailable","unreadable") or analysis.get("limited") or key in analysis.get("conflicts",[]):return None
 rows=analysis.get("fields",{}).get(key,[])
 vals={r["value"] for r in rows if r.get("method")!="ocr"}
 return next(iter(vals)) if len(vals)==1 else None

def apply_fields(o,now):
 a=o.get("document_analysis") or {}
 # A document may cover several lots, so never merge its price, area or dates
 # into a single listing if the extracted values conflict or several lots appear.
 if a.get("status") in ("unavailable","unreadable") or a.get("limited") or any(d.get("status")!="text" for d in a.get("documents",[])):return
 try:
  if now-datetime.fromisoformat(a["checked_at"])>timedelta(days=7):return
 except (KeyError,ValueError,TypeError):return
 if len({r["value"] for r in a.get("fields",{}).get("parcels",[])})>1 or a.get("conflicts"):return
 official=urllib.parse.urlsplit(o["url"]).hostname in OFFICIAL_HOSTS
 price=trusted_value(a,"starting_price" if official else "asking_price")
 if price and price>=1000 and not o.get("price_pln"):
  o["price_pln"]=price;o["price_kind"]="starting" if official else "asking";o["price_from_document"]=True
  # Only a single comparable price observation, no false change due to parsing.
 area=trusted_value(a,"unit_area_m2" if o.get("category")=="mieszkania" else "land_area_m2" if o.get("category")=="dzialki" else "building_area_m2" if o.get("category")=="domy" else "_none")
 if area and not o.get("area_m2"):o["area_m2"]=area;o["area_from_document"]=True
 estimate=trusted_value(a,"estimate")
 if official and estimate:o["document_estimate"]=estimate
 # Do not archive based on OCR or event start (e-auction can last several days).
 if official:
  end=trusted_value(a,"end_date")
  if end:o["document_end_date"]=end
  event=trusted_value(a,"event_date")
  if event and not o.get("auction_start"):o["auction_start"]=event
  deposit=trusted_value(a,"deposit")
  if deposit:o["deposit_pln"]=deposit
  deposit_due=trusted_value(a,"deposit_deadline")
  if deposit_due:o["deposit_deadline"]=deposit_due

def process_batch(offers,now,budget_seconds=300,limit=40,blocked_hosts=None):
 deadline=time.monotonic()+budget_seconds;ocr=[OCR_BATCH_PAGES]
 blocked=set(blocked_hosts or {});deferred=0
 official=[];market=[]
 for o in offers:
  if not safe_url(o.get("url","")) or o.get("archived") or o.get("outside_radius"):continue
  host=(urllib.parse.urlsplit(o["url"]).hostname or "").lower().removeprefix("www.")
  if host.endswith(".nieruchomosci-online.pl"):host="nieruchomosci-online.pl"
  if host in blocked:deferred+=1;continue
  a=o.get("document_analysis") or {}
  stamp=a.get("last_attempt_at") or a.get("checked_at")
  try:
   age=now-datetime.fromisoformat(stamp)
   if a.get("version")==ANALYSIS_VERSION and age<(timedelta(hours=1) if any(d.get("ocr_pending_pages") for d in a.get("documents",[])) else timedelta(days=1 if a.get("status") in ("unavailable","unreadable") or not (o.get("price_pln") and o.get("area_m2")) else 3 if a.get("status")=="review" else 7)):continue
  except (TypeError,ValueError):pass
  (official if urllib.parse.urlsplit(o["url"]).hostname in OFFICIAL_HOSTS else market).append(o)
 def priority(o):return (not any(d.get("ocr_pending_pages") for d in (o.get("document_analysis") or {}).get("documents",[])),not bool(o.get("institution") and not (o.get("document_analysis") or {}).get("checked_at")),bool(o.get("price_pln") and o.get("area_m2")),(o.get("document_analysis") or {}).get("checked_at") or "",not bool(o.get("deadline")),o.get("discovered_at",""))
 official.sort(key=priority);market.sort(key=priority)
 # Reserve some capacity for commercial cards and prioritise public notices.
 queue=[]
 while (official or market) and len(queue)<limit:
  if official:queue.append(official.pop(0))
  if official and len(queue)<limit:queue.append(official.pop(0))
  if market and len(queue)<limit:queue.append(market.pop(0))
 pending_total=len(queue)+len(official)+len(market)+deferred
 done=0;ocr_completed=0
 for o in queue:
  if time.monotonic()>deadline:break
  prior=o.get("document_analysis") or {}
  newer=analyze_offer(o,deadline,ocr)
  ocr_completed+=sum(d.get("ocr_pages",0) or 0 for d in newer.get("documents",[]))
  if newer.get("status") in ("unavailable","unreadable") and prior.get("fields"):
   prior["last_attempt_at"]=now.isoformat();prior["last_attempt_status"]=newer["status"]
  else:o["document_analysis"]=newer
  done+=1
 return {"processed":done,"ocr_pages":ocr_completed,"ocr_attempted_pages":OCR_BATCH_PAGES-ocr[0],"ocr_pending_pages":sum(len(d.get("ocr_pending_pages",[])) for o in offers for d in (o.get("document_analysis") or {}).get("documents",[])),"pending":max(0,pending_total-done),"checked_at":now.isoformat(),"limit":limit}


