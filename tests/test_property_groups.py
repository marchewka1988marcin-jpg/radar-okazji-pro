import unittest
from property_groups import mark_duplicates

def o(host,title,price=399000,area=66,location='Blachownia',raw=''):
 return dict(url='https://'+host+'/'+title.replace(' ','-'),title=title,price_kind='asking',price_pln=price,area_m2=area,location=location,category='mieszkania',location_raw=raw)

class PropertyGroupsTests(unittest.TestCase):
 def test_different_titles_and_portals_need_evidence(self):
  a=o('gratka.pl','Wygodne mieszkanie dla rodziny ul. Bankowa 10')
  b=o('morizon.pl','Mieszkanie na sprzedaż 66 m²')
  c=o('blachownia.nieruchomosci-online.pl','Mieszkanie 3-pokojowe ul. Bankowa 10')
  mark_duplicates([a,b,c])
  self.assertEqual(a['duplicate_group'],c['duplicate_group'])
  self.assertEqual(a['duplicate_count'],2)
  self.assertNotIn('duplicate_group',b)
 def test_equal_price_and_size_not_identity(self):
  a=o('olx.pl','Mieszkanie w centrum')
  b=o('gratka.pl','Wygodne mieszkanie w mieście')
  mark_duplicates([a,b])
  self.assertNotIn('duplicate_group',a)
  self.assertNotIn('duplicate_group',b)
 def test_different_streets_do_not_merge(self):
  a=o('olx.pl','Mieszkanie ul. Wierzbowa')
  b=o('otodom.pl','Mieszkanie ul. Piłsudskiego')
  mark_duplicates([a,b])
  self.assertNotIn('duplicate_group',a)
 def test_ambiguous_same_portal(self):
  a=o('olx.pl','Mieszkanie 3 pokoje')
  b=o('olx.pl','Mieszkanie z balkonem')
  c=o('gratka.pl','Mieszkanie')
  mark_duplicates([a,b,c])
  self.assertTrue(all('duplicate_group' not in x for x in (a,b,c)))
 def test_different_prices_need_extra_evidence(self):
  a=o('olx.pl','Wygodne mieszkanie dla rodziny ul. Bankowa')
  b=o('gratka.pl','Wygodne mieszkanie dla rodziny ul. Bankowa',price=389000)
  mark_duplicates([a,b])
  self.assertEqual(a['duplicate_group'],b['duplicate_group'])
 def test_auction_not_merged(self):
  a=o('olx.pl','Mieszkanie licytacja')
  b=o('gratka.pl','Mieszkanie')
  mark_duplicates([a,b])
  self.assertNotIn('duplicate_group',a)
