import unittest
from market_intelligence import comparables
from scripts.source_verification import kowr_cards
from bs4 import BeautifulSoup
from datetime import datetime,timezone
def offer(i,price=240000,category='mieszkania',title='Mieszkanie',area=60):
 return {'url':'https://olx.pl/'+str(i),'title':title,'category':category,'location':'Blachownia','price_pln':price,'price_kind':'asking','area_m2':area,'verification':{'status':'reachable'}}
class MarketIntelligenceTest(unittest.TestCase):
 def test_median_and_independent_peers(self):
  a=offer(0,180000);peers=[offer(i) for i in range(1,7)]
  peers[0]['duplicate_group']=peers[1]['duplicate_group']='same'
  comparables([a]+peers)
  self.assertEqual(a['market_comparison']['sample'],5)
  self.assertEqual(a['relative_price_pct'],-25)
 def test_unsafe_house_and_conflict(self):
  a=offer(0,180000,'domy','Dom z działką',1000)
  b=offer(1);b['verification']['observed_asking_price']=500000
  comparables([a,b])
  self.assertIn('area_type',a['quality']['blocking'])
  self.assertIn('price_conflict',b['quality']['blocking'])
 def test_kowr_sales_only(self):
  soup=BeautifulSoup('<ul class="offers-list"><li><h3><a href="/nieruchomosci/oferty/123">OT Częstochowa działka nr 1 obręb Herby, gmina Herby</a></h3><dl><dt>Typ rozdysponowania:</dt><dd>sprzedaz</dd><dt>Cena wywoławcza:</dt><dd>12 000 zł</dd><dt>Powierzchnia:</dt><dd>0,1000 ha</dd></dl></li></ul>','html.parser')
  rows=list(kowr_cards(soup,lambda o:o['location_raw'],datetime.now(timezone.utc)))
  self.assertEqual(len(rows),1)
  self.assertIn('1000.0 m²',rows[0]['description'])
