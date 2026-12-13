"""Read back physically scaled framed paths, including actual pane voids."""
import unittest

import fitz
import test_timber_grid_windows as timber
import test_project_chat as chat
import test_ifc as cad
from test_dxf import read_step

K = 72/25.4/50
EPS = .025
BRIEF = timber.BRIEF.replace('width 1260 mm','width 1250 mm')


def close(a,b,eps=EPS):
    return max(abs(x-y) for x,y in zip(a,b)) < eps


def contours(path):
    """Extract actual drawing commands, not bounding text or image pixels."""
    loops, current = [], []
    for item in path['items']:
        if item[0]=='re':
            if current:
                loops.append(current)
                current=[]
            r=item[1]
            loops.append([(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)])
        elif item[0]=='qu':
            if current:
                loops.append(current)
                current=[]
            q=item[1]
            loops.append([tuple(p) for p in (q.ul,q.ur,q.lr,q.ll)])
        elif item[0]=='l':
            a,b=tuple(item[1]),tuple(item[2])
            if not current or not close(current[-1],a,.002):
                if current:
                    loops.append(current)
                current=[a]
            current.append(b)
            if len(current)>2 and close(current[0],b,.002):
                loops.append(current)
                current=[]
    if current:
        loops.append(current)
    return loops


def points(page,loop,origin):
    return [((x-origin[0])/K,(page.rect.height-origin[1]-y)/K) for x,y in loop]


def bounds(vertices):
    return tuple(fn(p[i] for p in vertices) for fn in (min,max) for i in (0,1))


def area(p):
    return abs(sum(a*d-b*c for (a,b),(c,d) in zip(p,p[1:]+p[:1]))/2)


def contains(loop,u,v):
    return sum((b>v)!=(d>v) and u<(c-a)*(v-b)/(d-b)+a
               for (a,b),(c,d) in zip(loop,loop[1:]+loop[:1]))%2


class FramedPdf(unittest.TestCase):
    request=chat.ProjectChatWorkflow.request
    setUp=chat.ProjectChatWorkflow.setUp
    launch=chat.ProjectChatWorkflow.launch
    stop=staticmethod(chat.ProjectChatWorkflow.stop)
    call=chat.ProjectChatWorkflow.call
    reject=chat.ProjectChatWorkflow.reject
    snapshot=chat.ProjectChatWorkflow.snapshot

    def check_plan(self,page,target,expected_area):
        candidates=[]
        for path in page.get_drawings():
            dash=(path.get('dashes') or '').partition('[')[2].partition(']')[0].strip()
            if path['fill'] is not None or not dash:
                continue
            for loop in contours(path):
                xy=points(page,loop,(125,200))
                if close(bounds(xy),target):
                    candidates.append(xy)
        self.assertEqual(len(candidates),1)
        self.assertAlmostEqual(area(candidates[0]),expected_area,delta=25)
        self.assertIn('projected frame footprint',page.get_text().casefold())

    def check_section(self,page,cut,z_ranges,coincident=False):
        raw=page.get_text()
        text=' '.join(raw.casefold().split())
        self.assertIn(f'x = {cut} mm',text)
        polygons=[points(page,loop,(125,250)) for d in page.get_drawings() if d['fill'] is not None
                  for loop in contours(d)]
        filtered=[p for p in polygons if abs(bounds(p)[0]-5445)<EPS and abs(bounds(p)[2]-5505)<EPS]
        expected=[(5445,a,5505,b) for a,b in z_ranges]
        self.assertEqual(len(expected),len(filtered),(expected,[bounds(p) for p in filtered]))
        for r in expected:
            self.assertEqual(sum(close(r,bounds(p)) for p in filtered),1)
        self.assertAlmostEqual(sum(map(area,filtered)),60*sum(b-a for a,b in z_ranges),delta=25)
        if not z_ranges:
            self.assertIn('No timber-grid frame intersects this cut.',raw)
        elif coincident:
            self.assertIn('Frame face included at coincident cut.',raw)
        else:
            self.assertIn('Timber-grid material shown where cut.',raw)

    def check_elevation(self,page,outer,holes):
        candidates=[]
        for path in page.get_drawings():
            if path['fill'] is None:
                continue
            polys=[points(page,c,(112,230)) for c in contours(path)]
            if any(close(bounds(p),outer) for p in polys):
                candidates.append((path,polys))
        (path,polys),=candidates
        self.assertTrue(path['even_odd'])
        self.assertEqual(len(polys),7)
        for r in [outer,*holes]:
            self.assertEqual(sum(close(bounds(p),r) for p in polys),1)
        for u0,z0,u1,z1 in holes:
            self.assertEqual(sum(contains(p,(u0+u1)/2,(z0+z1)/2) for p in polys)%2,0)
        self.assertEqual(sum(contains(p,outer[0]+30,outer[1]+30) for p in polys)%2,1)
        return max(map(area,polys))*2-sum(map(area,polys))

    def approved(self,at,revision,instruction):
        body={'revision':revision,'instruction':instruction}
        offer=self.call(at+'/chat/propose',body)
        return self.call(at+'/chat/apply',{**body,'proposal_token':offer['proposal_token']})

    def check_sheet(self,at,rev,cut,z_ranges,shift=0,opposite=True,coincident=False):
        raw=self.call(at+f'/export/drawing-set?revision={rev}')
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            self.assertEqual(len(pdf),4 if opposite else 3)
            for page in pdf:
                self.assertAlmostEqual(page.rect.width*25.4/72,420,delta=.01)
                self.assertAlmostEqual(page.rect.height*25.4/72,297,delta=.01)
                self.assertIn('1:50',page.get_text())
                self.assertEqual(page.get_images(),[])
            self.check_plan(pdf[0],(1665+shift,5445,2875+shift,5505),1210*60)
            self.check_section(pdf[1],cut,z_ranges,coincident)
            for title,page in (('A101',pdf[0]),('A301',pdf[1]),('A401',pdf[2])):
                self.assertIn(title,page.get_text())
            if opposite:
                self.assertIn('south elevation',pdf[2].get_text().casefold())
                self.assertIn('A402',pdf[3].get_text())
            elev=pdf[-1]
            self.assertRegex(elev.get_text().casefold(),r'north (?:framed-wall )?elevation')
            self.assertIn('6 pane voids 340 x 490 mm; reveal 45 mm, depth 60 mm',elev.get_text())
            outer=(8240-(2875+shift),865,8240-(1665+shift),2005)
            holes=[(8240-(x+shift+340),z,8240-(x+shift),z+490)
                   for z in (925,1455) for x in (1725,2100,2475)]
            area_mm2=self.check_elevation(elev,outer,holes)
        source=self.call(at+f'/export/step?revision={rev}&layers=assembly_w37')
        solid,=read_step(source,self.folder)
        self.assertAlmostEqual(area_mm2,cad.volume(solid)/60,delta=40)
        gallery=self.call(at+f'/drawings?revision={rev}')
        self.assertEqual(gallery['download_url'],at+f'/export/drawing-set?revision={rev}')
        self.assertEqual([i['id'] for i in gallery['sheets']],
                         ['A101','A301','A401','A402'] if opposite else ['A101','A301','A401'])
        request={'revision':rev,'instruction':'Create dimensioned drawings'}
        # Chat only proposes from the current revision; archived exports use the pinned links.
        answer=self.call(at+'/chat/propose',request)
        self.assertFalse(answer['committed'])
        self.assertNotIn('proposal_token',answer)
        self.assertEqual(answer['artifact'],{'format':'drawing-set','url':gallery['download_url'],
                                             'sheet_count':4 if opposite else 3})
        png=self.call(gallery['sheets'][-1]['preview_url'])
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            expected=pdf[-1].get_pixmap(dpi=144,colorspace=fitz.csRGB,alpha=False)
            self.assertEqual(fitz.Pixmap(png).samples,expected.samples)
        return raw

    def test_projected_plan_true_cut_reflected_elevation_and_historical(self):
        self.launch()
        p=self.call('/api/projects/from-brief',{'brief':BRIEF})
        at='/api/projects/'+p['id']
        self.assertEqual(self.approved(at,1,'Apply timber grid to W37')['revision'],2)
        before=self.snapshot()
        pane=[(865,925),(1415,1455),(1945,2005)]
        historic=self.check_sheet(at,2,2140,pane)
        self.reject(at+'/drawings/A402?revision=1',None,404)
        for fmt in ('pdf','dxf','dxf-model','3dm','ifc'):
            self.reject(at+'/export/'+fmt+'?revision=2',None,422)
        with fitz.open(stream=self.call(at+'/export/pdf?revision=1'),filetype='pdf') as pdf:
            self.assertEqual(len(pdf),2)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.approved(at,2,'Move D26 56 mm west')['revision'],3)
        self.check_sheet(at,3,2084,[(865,2005)])
        self.assertEqual(self.approved(at,3,'Move D26 16 mm east')['revision'],4)
        self.check_sheet(at,4,2100,[(865,2005)],coincident=True)
        self.assertEqual(self.approved(at,4,'Move W37 510 mm east')['revision'],5)
        self.check_sheet(at,5,2100,[],shift=510)
        ctx=dict(approach_side='north',approach_basis='user_confirmed',occupants=None,measurement_basis='concept')
        self.assertEqual(self.call(at+'/context',{'revision':5,'context':ctx})['revision'],6)
        before=self.snapshot()
        self.check_sheet(at,6,2100,[],shift=510,opposite=False)
        self.reject(at+'/drawings/A402?revision=6',None,404)
        self.assertEqual(self.call(at+'/export/drawing-set?revision=2'),historic)
        self.assertEqual(self.snapshot(),before)

    def test_west_true_reveal_plan_and_elevation_axes(self):
        self.launch()
        p=self.call('/api/projects/from-brief',{'brief':BRIEF.replace('W59 on east wall','W59 on west wall')})
        at='/api/projects/'+p['id']
        self.assertEqual(self.approved(at,1,'Apply timber grid to W59')['revision'],2)
        self.assertEqual(self.approved(at,2,'Move W59 275 mm north')['revision'],3)
        frozen=self.snapshot()
        for r,shift in ((2,0),(3,275)):
            raw=self.call(at+f'/export/drawing-set?revision={r}')
            with fitz.open(stream=raw,filetype='pdf') as pdf:
                self.assertEqual(len(pdf),4)
                self.assertIn('South elevation',pdf[2].get_text())
                self.assertIn('West framed-wall elevation',pdf[3].get_text())
                self.assertIn('north to south',pdf[3].get_text().casefold())
                self.assertIn('no timber-grid frame intersects',pdf[1].get_text().casefold())
                self.check_plan(pdf[0],(45,2550+shift,105,3630+shift),1080*60)
                outer=(1920-shift,921,3000-shift,1926)
                pw=890/3
                holes=[(5550-(s+pw),z,5550-s,z+422.5) for z in (981,1443.5)
                       for i in range(3) for s in (2610+shift+i*(pw+35),)]
                silhouette=self.check_elevation(pdf[3],outer,holes)
            raw_step=self.call(at+f'/export/step?revision={r}&layers=assembly_w59')
            west,=read_step(raw_step,self.folder)
            for a,b in zip(cad.bounds(west),(45,2550+shift,921,105,3630+shift,1926)):
                self.assertAlmostEqual(a,b,delta=.01)
            self.assertAlmostEqual(silhouette,cad.volume(west)/60,delta=40)
        self.assertEqual(self.snapshot(),frozen)
