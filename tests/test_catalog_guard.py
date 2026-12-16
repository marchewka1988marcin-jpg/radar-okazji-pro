import unittest, math
from catalog_guard import safe_url,clean_catalog,clean_record,clean_rows
from radius_policy import valid_geo
class Guard(unittest.TestCase):
 def record(self,**kwargs):
  return dict(title='Mieszkanie Blachownia',url='https://example.com/a',location='Blachownia',price_kind='asking',**kwargs)
 def test_invalid_urls(self):
  for url in ['javascript:alert(1)','https://','https://user@example.com','https://evil.com\\@test.com','https://example.com/\n','https://example.com:99999',None,{}]:
   self.assertFalse(safe_url(url))
  self.assertTrue(safe_url('https://example.com/ogloszenie'))
 def test_invalid_amounts_and_object_types(self):
  for a in [-1,0,None,'123',True,float('inf'),float('nan'),10**500]:
   o=clean_record(self.record(price_pln=a,area_m2=a,price_history=[None,{'at':'bad','price_pln':1}],location_aliases='bad',comparison_features='bad'))
   self.assertIsNone(o['price_pln']);self.assertIsNone(o['area_m2']);self.assertEqual(o['price_history'],[]);self.assertEqual(o['location_aliases'],[])
 def test_invalid_catalog_rejected(self):
  with self.assertRaises(ValueError):clean_catalog({'offers':[{}]})
  with self.assertRaises(ValueError):clean_catalog({'offers':[{}],'geography':{'places':{}}})
 def test_canonical_duplicates_preserve_history(self):
  a=self.record(price_pln=100,discovered_at='2026-01-01',price_history=[{'at':'2026-01-01','price_pln':100}])
  b={**a,'url':'https://example.com/a?utm_source=x','price_pln':90,'last_seen_at':'2026-01-02','price_history':[{'at':'2026-01-02','price_pln':90}]}
  result,bad,dups=clean_rows([None,a,b]);self.assertEqual((bad,dups,len(result)),(1,1,1));self.assertEqual(result[0]['price_pln'],90);self.assertEqual(len(result[0]['price_history']),2)
 def test_geo_invalid_ranges(self):
  self.assertFalse(valid_geo({'lat':410.78015,'lon':18.96389}))
  self.assertFalse(valid_geo({'lat':50.78015,'lon':378.96389}))
  self.assertTrue(valid_geo({'lat':50.78015,'lon':18.96389}))
 def test_valid_history_is_preserved(self):
  o=self.record(price_pln=40000)
  d=clean_catalog({'offers':[o],'geography':{'places':{}},'market_history':{'records':[o]}})
  self.assertEqual(len(d['market_history']['records']),1)
 def test_explicit_rental_not_sale(self):
  rental=dict(self.record(),title='Wynajem mieszkania w formule SIM',url='https://example.com/rent')
  sale=self.record(price_pln=300000)
  d=clean_catalog({'offers':[rental,sale],'geography':{'places':{}}})
  self.assertEqual(len(d['offers']),1)
  self.assertEqual(d['source_health']['catalog_validation']['non_sale'],1)
