"""Public property sale notices from five additional institutional families.

Use exact public listing structures and bounded attachment reads. A publication
date is never an auction date; ambiguous geography and restricted sales fail closed.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urljoin, urlsplit, urlunsplit

from scripts import document_analysis as docs
from scripts import institutions as inst
from radius_policy import PROVINCES, eligible

MAP = "https://www.gov.pl/web/aktywa-panstwowe/"
LP = "https://www.gov.pl/web/dglp/nieruchomosci-przeznaczone-do-sprzedazy"
FORESTS = ("klobuck", "herby", "lubliniec", "koszecin", "zloty-potok", "gidle", "koniecpol", "olesno", "siewierz", "brynek")
ZUS = "https://psz.zus.pl/pl/web/guest/o-zus/inne-ogloszenia/sprzedaz-i-wynajem-nieruchomosci"
PGG = "https://bip.pgg.pl/37-przetargi-na-nieruchomosci.html"
PGE = "https://www.gkpge.pl/grupa-pge/przetargi/zbycie-nieruchomosci"
PGE_PORTAL = "https://nieruchomosci.gkpge.pl/"
MONTHS = "styczen luty marzec kwiecien maj czerwiec lipiec sierpien wrzesien pazdziernik listopad grudzien".split()
SALE = re.compile(r"sprzeda[żz]|zbyci|zby[ćc]", re.I)
PROPERTY = re.compile(r"nieruchom|dzia[łl]k|grunt|lokal|mieszkan|budyn|pawilon", re.I)
EXCLUDE = re.compile(r"wynik\w*\s+(?:przetarg|licytac|aukcj)|rozstrzyg|odwołan|unieważn|wycofan|sprzedan|zakończ|najem|wynajem|dzierżaw|zamówien|zakup\w*\s+nieruchom|wadium\s*[-–:]|załączniki\s+do|wymagania\s+przetargowe|formularz|regulamin", re.I)
RESTRICT = re.compile(r"art\.?\s*40\s*a\b|(?:wyłącznie|jedynie|tylko)\s+(?:dla\s+)?(?:pracownik|był\w*\s+pracownik|najemc|uprawnion)",re.I)
PREPARING = re.compile(r"zamiar\w*\s+(?:sprzeda|zbyci)|przeznacz\w*\s+do\s+(?:sprzeda|zbyci)",re.I)
ATTACH = re.compile(r"/attachment/[0-9a-f-]{36}|/datadir/doc/[^/]+\.pdf",re.I)

@dataclass(frozen=True)
class Lead:
 source: str
 url: str
 title: str
 published: str | None = None
 fresh: bool = False
 direct: bool = False

def clean(s):
 return re.sub(r"\s+", " ", s.replace("\u200b", " ").replace("_"," ")).strip()

def link(base,a,hosts,pattern):
 href=urljoin(base,a.get("href",""))
 p=urlsplit(href)
 if p.hostname not in hosts or not docs.safe_url(href) or not re.fullmatch(pattern,p.path,re.I):return None
 return urlunsplit((p.scheme,p.netloc,p.path,"",""))

def sale_title(t):
 return bool(SALE.search(t) and PROPERTY.search(t) and not EXCLUDE.search(t) and not RESTRICT.search(t))

def publication(s):
 m=re.search(docs.DATE,s,re.I)
 return docs.date_value(m[0]) if m else None

def recent(date,now,days=65):
 return bool(date and (now.date()-timedelta(days=days)).isoformat()<=date<=now.date().isoformat())

def map_months(now):
 day=now.astimezone(inst.WARSAW).date().replace(day=1)
 for _ in range(3):
  yield MAP+MONTHS[day.month-1]+"-"+str(day.year)+"-r",day
  day=(day-timedelta(days=1)).replace(day=1)

def parse_map(soup,url,now,month):
 leads=[]
 for a in soup.select(".art-prev a[href], article a[href]"):
  t=clean(inst.txt(a))
  # General notices of a named real estate company can contain property PDFs
  # even when the heading doesn't mention a sale; each PDF is checked separately.
  if EXCLUDE.search(t) or RESTRICT.search(t):continue
  if not (sale_title(t) or re.match(r"ogłoszenia? (?:spółki )?(?:spółki restrukturyzacji kopalń|o zbyciu nieruchomości|polskiej grupy górniczej|pge)\b",t,re.I)):continue
  u=link(url,a,{"gov.pl","www.gov.pl"},r"/web/aktywa-panstwowe/ogloszeni[^/]+")
  if u:leads.append(Lead("Ministerstwo Aktywów Państwowych",u,t,month.isoformat(),recent(month.isoformat(),now)))
 return unique(leads),bool(soup.select(".art-prev"))

def parse_zus(soup,url,now):
 leads=[]
 for a in soup.select(".zus-content-list__item-content a[href]"):
  t=clean(inst.txt(a));u=link(url,a,{"psz.zus.pl","www.zus.pl","zus.pl"},r"/(?:pl/)?web/guest/-/[^/]+")
  row=a.find_parent("li");d=publication(clean(inst.txt(row.select_one(".zus-date")))) if row else None
  if u and sale_title(t) and recent(d,now):leads.append(Lead("ZUS",u,t,d,True))
 return unique(leads),bool(soup.select(".zus-content-list__item-content,.zus-content-list"))

def parse_pgg(soup,url,now):
 leads=[]
 for a in soup.select("ul.zalaczniki a[href], .tresc a[href]"):
  t=clean(inst.txt(a));u=link(url,a,{"bip.pgg.pl"},ATTACH.pattern)
  parent=a.find_parent("div",class_="tresc")
  header=clean(inst.txt(parent.select_one("p"))) if parent else ""
  if u and re.search(r"ogłoszenie\s+o\s+przetargu|ogłoszenie\s+o\s+sprzeda",t,re.I) and not EXCLUDE.search(t):
   leads.append(Lead("PGG",u,header+" — "+t if header else t,direct=True))
 return unique(leads),bool(soup.select(".tresc,ul.zalaczniki"))

def parse_pge(soup,url,now):
 leads=[]
 for a in soup.select(".property-item-container a[href], article a[href], main a[href]"):
  t=clean(inst.txt(a));u=link(url,a,{"pgegiek.pl","www.pgegiek.pl","pgedystrybucja.pl","www.pgedystrybucja.pl","nieruchomosci.gkpge.pl","www.gkpge.pl"},r"/(?:nieruchomosci|oferta|oferty)/[^/]+(?:/[^/]+)?")
  if u and sale_title(t):leads.append(Lead("PGE",u,t,fresh=True))
 return unique(leads),bool(soup.select(".property-item-container") or leads)

def parse_forest(soup,url,now):
 leads=[]
 for a in soup.select("article a[href], .art-prev a[href]"):
  t=clean(inst.txt(a))
  if EXCLUDE.search(t) or RESTRICT.search(t):continue
  u=link(url,a,{"www.gov.pl","gov.pl"},ATTACH.pattern)
  # Gov.pl attachment label is often a filename without full property wording.
  if u and (sale_title(t) or re.search(r"ogłoszenie\s+o\s+przetargu",t,re.I)):
   leads.append(Lead("Lasy Państwowe",u,t,direct=True))
  if not u and sale_title(t):
   u=link(url,a,{"www.gov.pl","gov.pl"},r"/web/(?:nadlesnictwo-[\w-]+|dglp)/[^/]+")
   if u and u!=url:leads.append(Lead("Lasy Państwowe",u,t))
 return unique(leads),bool(soup.select("article,.art-prev"))

def unique(leads):
 return list({l.url:l for l in leads}.values())

def title_place(title,resolve):
 # Never use the seller's seat/publisher name before the property sale wording.
 t=clean(title)
 match=re.search(r"(?:sprzeda[żżyą]|zbyci[aeu])\b",t,re.I)
 if match:t=t[match.end():]
 else:return None,""
 region=next((p for p in PROVINCES if re.search(r"\b(?:woj\.?|województwo)\s+"+re.escape(p)+r"\b",t,re.I)),"")
 # Explicit ZUS title address, or property-place grammar in MAP/PGE heading.
 candidates=[]
 m=re.match(r"\s*:\s*([^,–;]+?)(?=,|\s+-\s+|$)",t)
 if m:candidates.append(m[1].strip())
 for m in re.finditer(r"\b(?:położon\w*\s+)?(?:w\s+(?:miejscowości\s+)?|(?:obręb(?:ie)?|miejscowość)\s*[:–-]?\s*)([A-ZĄĆĘŁŃÓŚŹŻ][\w-]*(?:\s+[A-ZĄĆĘŁŃÓŚŹŻ][\w-]*){0,3})(?=\s*(?:[,;.]|\b(?:przy|ul|gmina|gm|woj|powiat|i|oraz)\b|$))",t):
  candidates.append(m[1])
 names={resolve({"location_raw":v+(", "+region if region else ""),"title":v}) for v in candidates}
 names.discard(None)
 # Multiple properties must not be assigned to one place merely because another
 # place is outside the radar. Leave discovery to the individual documents.
 if len(candidates)>1 and (len(names)!=1 or any(not resolve({"location_raw":v+(", "+region if region else ""),"title":v}) for v in candidates)):return None,region
 return (next(iter(names)) if len(names)==1 else None),region

def field_rows(analysis,key):
 return (analysis.get("fields") or {}).get(key,[])

def field_values(analysis,key):
 return {r.get("value") for r in field_rows(analysis,key) if r.get("value") is not None}

def make_from_analysis(lead,analysis,geo,resolve,now):
 if analysis.get("status") in ("unreadable","unavailable"):return None
 if EXCLUDE.search(lead.title) or RESTRICT.search(lead.title) or field_values(analysis,"sale_restricted"):return None
 if lead.direct and not field_values(analysis,"property_sale_notice"):return None
 place,region=title_place(lead.title,resolve)
 raw=field_values(analysis,"property_locality")
 if raw:
  mapped={resolve({"location_raw":str(v)+(", "+region if region else ""),"title":str(v)}) for v in raw}
  if None in mapped or len(mapped)!=1:return None
  doc_place=next(iter(mapped))
  if place and doc_place!=place:return None
  place=doc_place
 if not place:return None
 dates=field_values(analysis,"event_date")|field_values(analysis,"submission_deadline")|field_values(analysis,"end_date")
 today=now.astimezone(inst.WARSAW).date().isoformat()
 if dates and max(dates)<today:return None
 # Historic PDF-only catalogues must have a current explicit deadline.
 if not dates and not lead.fresh:return None
 # Documents containing several dates, OCR or terms changes are manual-review
 # leads, never a falsely confirmed live price or auction date.
 reliable=not any(r.get("method")=="ocr" for r in field_rows(analysis,"property_locality")) and not analysis.get("limited") and not analysis.get("conflicts") and all(d.get("status")=="text" for d in analysis.get("documents",[]))
 trusted_dates={docs.trusted_value(analysis,k) for k in ("submission_deadline","event_date","end_date")}-{None}
 # Submission before auction is normal. Require both to be unexpired.
 if reliable and docs.trusted_value(analysis,"submission_deadline") and docs.trusted_value(analysis,"submission_deadline")<today:return None
 deadline=min(trusted_dates) if reliable and trusted_dates and min(trusted_dates)>=today else None
 stage="announced" if deadline else "review"
 if PREPARING.search(lead.title):stage="preparing"
 if lead.source=="Lasy Państwowe" and not field_values(analysis,"public_property_tender"):
  # The central LP sale catalogue can contain employee-only Article 40a sales.
  # Only an explicitly unrestricted public sale is eligible for the catalogue.
  return None
 label=("Przetarg sprzedaży — termin z dokumentu" if stage=="announced" else "Zapowiedź sprzedaży" if stage=="preparing" else "Sprzedaż — termin / warunki do weryfikacji")
 o=inst.make_offer(lead.source,lead.url,lead.title,place,region,stage,now,inst.category(lead.title),deadline=deadline,status_label=label)
 if not o or eligible(o,geo)[0] is None:return None
 o["document_analysis"]=analysis
 if lead.published:o["institution"]["publication_date"]=lead.published
 return o

def scan_public_assets(geo,resolve,slot,now,budget=140):
 """Separate bounded jobs; rotate generic notices and check known local leads first."""
 end=time.monotonic()+budget
 def read(url):
  return inst.get_soup(url,end)
 def family(name,urls,parse):
  hits=[];leads=[];errors=0;recognized=0;scanned=0;incomplete=0;details=0
  for url,arg in urls:
   if time.monotonic()>=end:incomplete+=1;continue
   try:
    soup,actual=read(url)
    found,ok=parse(soup,actual,now,*arg);leads.extend(found)
    if name=="Lasy Państwowe" and url==LP:
     for a in soup.select(".art-prev a[href],article a[href]"):
      if clean(inst.txt(a)) not in ("Rok "+str(now.year),"Rok "+str(now.year-1)):continue
      child=link(actual,a,{"www.gov.pl","gov.pl"},r"/web/dglp/rok-[0-9]+")
      if child and not any(u==child for u,_ in urls):urls.append((child,()))
    recognized+=int(ok);incomplete+=int(not ok);scanned+=1
   except Exception:errors+=1
  leads=unique(leads)
  known=[];other=[]
  for l in leads:
   place,_=title_place(l.title,resolve)
   (known if place else other).append(l)
  start=(slot*5)%len(other) if other else 0
  selected=known[:12]+[other[(start+i)%len(other)] for i in range(min(7,len(other)))]
  ocr=[4]
  for l in selected:
   if time.monotonic()>=end:incomplete+=1;break
   a=docs.analyze_offer({"url":l.url},min(end,time.monotonic()+35),ocr)
   details+=1
   if a.get("status") in ("unreadable","unavailable"):errors+=1;continue
   if a.get("limited"):incomplete+=1
   o=make_from_analysis(l,a,geo,resolve,now)
   if o:hits.append(o)
   # A MAP article may collect unrelated tenders. Read the original announcement
   # PDFs individually so prices/places from separate properties never combine.
   if name=="Ministerstwo Aktywów Państwowych" and not o:
    for d in a.get("documents",[])[:4]:
     u=d.get("url","")
     if time.monotonic()>=end:incomplete+=1;break
     if not docs.safe_url(u,"www.gov.pl") or not ATTACH.fullmatch(urlsplit(u).path):continue
     # Don't reopen a single PDF after conflicting amendments on the parent.
     if len(a.get("documents",[]))<2:continue
     sub=docs.analyze_offer({"url":u},min(end,time.monotonic()+30),ocr)
     details+=1
     pdflead=Lead(name,u,"Ogłoszenie – sprzedaż nieruchomości",l.published,l.fresh,True)
     # Keep multi-PDF article results in review, since a sibling can amend it.
     sub["limited"]=True
     candidate=make_from_analysis(pdflead,sub,geo,resolve,now)
     if candidate:hits.append(candidate)
  deferred=max(0,len(leads)-len(selected))
  status="error" if not scanned else "partial" if errors or incomplete or deferred else "hits" if hits else "empty" if recognized else "review"
  r={"name":name,"url":urls[0][0],"count":len(hits),"status":status,"checked_at":now.isoformat(),
     "note":f"Rozpoznane katalogi: {recognized}/{len(urls)}; ogłoszenia: {len(leads)}; odczyty dokumentów/stron: {details}; rotacyjnie: {deferred}; błędy: {errors}; niepełne: {incomplete}."}
  return hits,r
 def forest():
  # Local units publish open tenders separately from the Article 40a register.
  urls=[(LP,())]+[(f"https://www.gov.pl/web/nadlesnictwo-{n}/wystapienia-komunikaty-i-ogloszenia",()) for n in FORESTS]
  # Search the current and previous annual registers through their actual links.
  # The central register is not treated as an open public tender by default.
  return family("Lasy Państwowe",urls,parse_forest)
 jobs=[lambda:family("Ministerstwo Aktywów Państwowych",[(u,(m,)) for u,m in map_months(now)],parse_map),
       lambda:family("ZUS",[(ZUS,())],parse_zus),
       lambda:family("PGG",[(PGG,())],parse_pgg),
       lambda:family("PGE",[(PGE,()),(PGE_PORTAL,())],parse_pge),forest]
 results=[];reports=[]
 with ThreadPoolExecutor(max_workers=5) as pool:
  for hits,r in pool.map(lambda fn:fn(),jobs):results.extend(hits);reports.append(r)
 return list({o["url"]:o for o in results}.values()),reports
