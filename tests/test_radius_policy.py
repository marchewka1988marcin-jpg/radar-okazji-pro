import unittest
from radius_policy import eligible,filter_catalog,km
class RadiusTests(unittest.TestCase):
 def setUp(self):
  self.local={"lat":50.79476,"lon":19.00506,"admin2":"2404"}
  self.far={"lat":50.35,"lon":18.2,"admin2":"1603"}
  self.geo={"schema":3,"national_matches":{"łojki":[self.local],"dąbrówka":[self.local,self.far],"gródków":[self.local],"kę dzierzyn":[self.far]}}
 def test_local(self):
  g,r=eligible({"location":"Łojki","location_raw":"Łojki - dzisiaj","title":"Działka"},self.geo)
  self.assertEqual(r,"accepted")
  self.assertLess(g["distance_km"],50)
 def test_ambiguous(self):
  self.assertIsNone(eligible({"location":"Dąbrówka","location_raw":"Dąbrówka","title":"Dom"},self.geo)[0])
 def test_region_mismatch(self):
  self.assertIsNone(eligible({"source":"Komornik KRK","location":"Dąbrówka","description":"łódzkie 99-232 Dąbrówka Początek: 10.12.2026","title":"Dąbrówka"},self.geo)[0])
 def test_accents(self):
  self.assertIsNone(eligible({"source":"Komornik KRK","location":"Gródków","description":"opolskie 49-200 Grodków Termin licytacji: 10.12.2026","title":"Gródków"},self.geo)[0])
 def test_explicit_outside(self):
  self.assertIsNone(eligible({"location":"Łojki","location_raw":"Łojki","title":"Dom w Kędzierzynie-Koźlu"},self.geo)[0])
 def test_api_unknown(self):
  self.assertEqual(filter_catalog({"geography":self.geo,"offers":[{"title":"Dom","location":None}]} )["offers"],[])
 def test_outside_even_when_claimed_nearby(self):
  g={"schema":3,"national_matches":{"test":[dict(self.far,distance_km=1)]}}
  self.assertIsNone(eligible({"location":"Test","location_raw":"Test","title":"Dom"},g)[0])

 def test_explicit_locality_mismatch(self):
  self.geo["national_matches"]["bytom"]=[self.far]
  self.assertEqual(eligible({"location":"Łojki","location_raw":"Bytom - dzisiaj","title":"Dom"},self.geo)[1],"address_mismatch")
 def test_distance_is_not_rounded_before_filtering(self):
  g,r=eligible({"location":"Łojki","location_raw":"Łojki","title":"Działka"},self.geo)
  self.assertEqual(g["distance_km"],km(self.local["lat"],self.local["lon"]))
