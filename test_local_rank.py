import unittest
from local_rank import local_rank, CENTER

def offer(i, **kwargs):
    return dict(dict(title='Mieszkanie',category='mieszkania',location='Blachownia',
        price_kind='asking',verification={'status':'reachable'},url=f'https://test.invalid/{i}',
        geo=CENTER['geo'],area_m2=50,price_pln=200000 if not i else 300000), **kwargs)

class Ranking(unittest.TestCase):
    def test_reference(self):
        rows=[offer(i) for i in range(6)]
        local_rank(rows)
        x=rows[0]['local_rank']
        self.assertEqual((x['median'],x['sample'],x['discount']),(6000,5,33.333))
        rows[0]['archived']=True
        local_rank(rows)
        self.assertFalse(any('local_rank' in o for o in rows))

    def test_exclusions_both_sides(self):
        for change in (dict(price_kind='starting'),dict(price_kind=None),dict(price_pln=0),
            dict(area_m2=None),dict(area_m2=-1),dict(price_pln=float('nan')),
            dict(verification={'status':'closed'}),dict(title='Udział w mieszkaniu'),
            dict(title='Mieszkanie 77 m²'),dict(source='Komornik'),dict(geo={}),
            dict(geo=dict(radius_checked=True,lat=52,lon=19)),dict(quality={'blocking':['conflict']})):
            for idx in (0,5):
                with self.subTest(change=change,idx=idx):
                    rows=[offer(i) for i in range(6)]
                    rows[idx].update(change)
                    local_rank(rows)
                    self.assertNotIn('local_rank',rows[0])

    def test_peers(self):
        for change in (dict(location='Częstochowa'),dict(area_m2=70),dict(url=offer(1)['url']),
            dict(duplicate_group='dup'),dict(category='domy',title='Dom',comparison_features={'building_area_m2':50})):
            rows=[offer(i) for i in range(6)]
            rows[1]['duplicate_group']='dup'
            rows[-1].update(change)
            local_rank(rows)
            self.assertNotIn('local_rank',rows[0])
