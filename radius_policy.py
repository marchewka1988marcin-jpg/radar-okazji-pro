"""Mandatory 50 km geographic gate shared by scanner and HTTP service."""
import re, unicodedata, math
from collections import Counter
from market_history import public_history
ORIGIN=(50.78015,18.96389)
RADIUS=50.0
PROVINCES={"śląskie":"24","opolskie":"16","łódzkie":"10","małopolskie":"12","świętokrzyskie":"26","wielkopolskie":"30","dolnośląskie":"02","mazowieckie":"14","lubelskie":"06","podkarpackie":"18","kujawsko-pomorskie":"04","pomorskie":"22","podlaskie":"20","warmińsko-mazurskie":"28","lubuskie":"08","zachodniopomorskie":"32"}
OUTSIDE=re.compile(r'(?<!\w)(?:kędzierzyn(?:ie|a|u)?[-– ]+koźl(?:e|u|a|em)|kedzierzyn(?:ie|a|u)?[-– ]+kozl(?:e|u|a|em)|sosnowi(?:ec|ecu|ca)|gliwic(?:e|ach)|wrocław(?:iu|ia)?|warszaw(?:a|ie|y)|katowic(?:e|ach)|krak(?:ów|owie|owa)|łódź|łodzi)(?!\w)',re.I)
def exact(s):
 return re.sub(r'\s+',' ',unicodedata.normalize("NFC",str(s or "")).casefold().replace("-"," ").replace("–"," ")).strip()
def km(lat,lon):
 a,b,c,d=map(math.radians,(*ORIGIN,float(lat),float(lon)))
 h=math.sin((c-a)/2)**2+math.cos(a)*math.cos(c)*math.sin((d-b)/2)**2
 return 6371*2*math.asin(math.sqrt(min(1,h)))
def valid_geo(g):
 try:
  lat,lon=float(g["lat"]),float(g["lon"])
  return not isinstance(g["lat"],bool) and not isinstance(g["lon"],bool) and math.isfinite(lat) and math.isfinite(lon) and abs(lat)<=90 and abs(lon)<=180 and km(lat,lon)<=RADIUS
 except (KeyError,TypeError,ValueError,OverflowError):return False
def address_evidence(o):
 raw=str(o.get("location_raw") or "")
 desc=str(o.get("description") or "")
 if not raw and desc.startswith("Sprzedaż ·"):raw=desc.split("·")[-1].strip()
 if o.get("source")=="Komornik KRK" and o.get("krk_address_evidence") in ("card","document"):
  return raw,str(o.get("krk_address_region") or "")
 if o.get("source")=="Komornik KRK":
  postal=list(re.finditer(r'\b(\d{2}-\d{3})\s+(.+?)(?=Początek|Zakończenie|Termin licytacji|Cena wywoławcza|Cena wywołania|$)',desc,re.I))
  if postal:
   m=postal[-1];raw=m[2].strip(" ,;.")
   regions=list(re.finditer(r'(?<![\w-])('+"|".join(re.escape(p) for p in PROVINCES)+r')(?![\w-])',desc[:m.start()],re.I))
   if regions:return raw,PROVINCES[regions[-1][1].lower()]
 regions={code for name,code in PROVINCES.items() if re.search(r'(?<![\w-])'+re.escape(name)+r'(?![\w-])',raw,re.I)}
 return raw,next(iter(regions)) if len(regions)==1 else ""
def eligible(o,geo):
 raw,region=address_evidence(o)
 title=str(o.get("title") or "")
 if OUTSIDE.search(raw) or OUTSIDE.search(title):return None,"explicit_outside"
 name=o.get("location")
 if not name:return None,"unknown"
 if geo.get("schema")==3:
  candidates=geo.get("national_matches",{}).get(exact(name),[])
 else:
  g=geo.get("places",{}).get(name)
  candidates=[g] if g and name not in geo.get("ambiguous",[]) else []
 if not candidates:return None,"ambiguous_or_unknown"
 aliases=o.get("location_aliases",[])
 spellings={exact(name),*(exact(x) for x in aliases)}
 if raw and o.get("source")=="Komornik KRK" and exact(re.split(r'\s+[-–]\s+|,',raw,maxsplit=1)[0]) not in spellings:return None,"address_mismatch"
 # Never accept a known explicit locality under a different, nearer name.
 # The first address component is the locality for OLX and many public cards.
 # Other structured addresses may begin with a street; reject only an exact
 # match against the national locality index, not an arbitrary text substring.
 if raw:
  first=exact(re.split(r'\s+[-–]\s+|,',raw,maxsplit=1)[0])
  known=geo.get("national_matches",{}) if geo.get("schema")==3 else {exact(k):v for k,v in geo.get("places",{}).items()}
  if first in known and first not in spellings:return None,"address_mismatch"

 if region:candidates=[g for g in candidates if str(g.get("admin2","")).startswith(region)]
 if not candidates:return None,"region_mismatch"
 g=candidates[0]
 if any(abs(float(x["lat"])-float(g["lat"]))>.015 or abs(float(x["lon"])-float(g["lon"]))>.02 for x in candidates[1:]):return None,"ambiguous"
 if not valid_geo(g):return None,"outside_radius"
 if not raw and not any(re.search(r'(?<!\w)'+re.escape(x)+r'(?!\w)',title,re.I) for x in [str(name)]+aliases):return None,"unconfirmed_address"
 return dict(g,lat=float(g["lat"]),lon=float(g["lon"]),precision="locality",distance_km=km(g["lat"],g["lon"]),radius_checked=True),"accepted"
def filter_catalog(data):
 geo=data.get("geography") or {};kept=[];counts=Counter()
 for o in data.get("offers",[]):
  if not isinstance(o,dict):continue
  try:g,reason=eligible(o,geo)
  except (TypeError,ValueError,KeyError,AttributeError,OverflowError):g,reason=None,"invalid_geometry"
  counts[reason]+=1
  if g is not None:kept.append(dict(o,geo=g,outside_radius=False))
 return dict(data,offers=kept,market_history=public_history(data,eligible),radius_policy={"radius_km":50,"strict":True,"rejected":sum(v for k,v in counts.items() if k!="accepted"),"reasons":dict(counts)})
