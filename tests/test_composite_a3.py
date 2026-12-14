"""Vector and refusal checks without a project server."""
import unittest
import fitz
from reportlab.lib.units import mm
from composite_a3_plan import sheet,PROFILE
from intake import InputError

def example():
    paths=[]
    def rect(layer,x,y,X,Y):
        paths.append(dict(layer=layer,role="outer",closed=True,
                          points_mm=[[x,y],[X,y],[X,Y],[x,Y],[x,y]]))
    rect("outside_north",0,12110,16300,12300)
    rect("outside_south",0,0,16300,190)
    rect("room_divider_north_split",8040,9290,8220,12110)
    rect("room_divider_west_split",190,6060,4310,6240)
    for a,b in ((4310,5735),(6665,9635),(10565,11990)):
        rect("walk_wall_north",a,9100,b,9290)
    for a,b in ((3200,4850),(5750,6550),(7450,9100)):
        rect("walk_wall_west",4310,a,4500,b)
    rooms=[dict(id="room_"+key,name=name,rect_mm=coords) for key,name,coords in (
        ("west_south","Reading Room",[190,3200,4310,6060]),
        ("west_north","Craft Studio",[190,6240,4310,9100]),
        ("north_west","Music Room",[190,9290,8040,12110]),
        ("north_east","Guest Room",[8220,9290,16110,12110]),
        ("south","Common Room",[190,190,16110,3010]),
        ("east","Library",[11990,3200,16110,9100]))]
    portals=[dict(host="walk_wall_"+wing,axis=axis,station_mm=[a,b]) for wing,axis,a,b in (
        ("north","x",5735,6665),("north","x",9635,10565),
        ("west","y",4850,5750),("west","y",6550,7450))]
    model=dict(schema=PROFILE,rooms=rooms,portals=portals,
               court=dict(open_to_sky=True,has_floor_slab=False,rect_mm=[5800,4500,10500,7800]))
    cut=dict(source_revision=3,paths=paths,units="mm",
             plane=dict(axis="z",coordinate_mm=1000,u_world_axis="x",v_world_axis="y"))
    return cut,dict(revision=3,model=model)

def verify(case,pdf):
    with fitz.open(stream=pdf,filetype="pdf") as doc:
        case.assertEqual(len(doc),1)
        page=doc[0]
        case.assertAlmostEqual(page.rect.width/mm,420,places=3)
        case.assertAlmostEqual(page.rect.height/mm,297,places=3)
        case.assertFalse(page.get_images(full=True))
        text=page.get_text()
        for name in ("Six-room courtyard","REVISION 3","1:50","16,300 overall","12,300 overall",
                     "Music Room","Guest Room","Reading Room","Craft Studio","Common Room","Library",
                     "Open court","Print at actual size (100%)"):
            case.assertIn(name,text)
        for gap in ("930 clear","900 clear"):
            case.assertEqual(text.count(gap),2)
        art=page.get_drawings()
        splits=sorted((p["rect"] for p in art if p["color"] and
                      all(abs(x-y)<.002 for x,y in zip(p["color"],(.13,.32,.45)))),key=lambda r:r.x0)
        case.assertEqual(len(splits),2)
        for r,coords in zip(splits,((190,6060,4310,6240),(8040,9290,8220,12110))):
            world=((r.x0/mm-52)*50,(297-28-r.y1/mm)*50,(r.x1/mm-52)*50,(297-28-r.y0/mm)*50)
            for a,b in zip(world,coords):case.assertAlmostEqual(a,b,delta=.02)
        case.assertTrue(any(abs(p["rect"].width/mm-40)<.001 and
                            abs(p["rect"].y0/mm-288)<.001 for p in art))

class Layout(unittest.TestCase):
    def test_vector_scale_and_repeatability(self):
        pdf=sheet(*example())
        verify(self,pdf)
        self.assertEqual(pdf,sheet(*example()))

    def test_refuse_unsupported(self):
        for change in (
            lambda c,s:s.update(revision=4), lambda c,s:c["plane"].update(axis="y"),
            lambda c,s:s["model"].update(schema="preview"),
            lambda c,s:c["paths"].pop(2),lambda c,s:c["paths"].pop(),
            lambda c,s:c["paths"][0].update(closed=False),
            lambda c,s:c["paths"][0]["points_mm"][2].__setitem__(1,13400),
            lambda c,s:s["model"]["portals"][3].update(station_mm=[6550,7451]),
            lambda c,s:s["model"]["rooms"][0].update(name="W"*32),
            lambda c,s:s["model"]["rooms"][0].update(name="☂"),
            lambda c,s:s["model"]["court"].update(open_to_sky=False)):
            cut,selected=example();change(cut,selected)
            with self.subTest(change=change),self.assertRaises(ValueError):
                sheet(cut,selected)
