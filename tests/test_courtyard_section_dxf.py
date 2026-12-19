"""Actual saved-revision HTTP export, independently reopened as native DXF."""
from io import StringIO
import unittest

import ezdxf
import test_courtyard_workflow as forms
from test_project_chat import BRIEF


class CourtyardSectionDxf(unittest.TestCase):
    request=forms.CourtyardWorkflow.request
    setUp=forms.CourtyardWorkflow.setUp
    launch=forms.CourtyardWorkflow.launch
    stop=staticmethod(forms.CourtyardWorkflow.stop)
    call=forms.CourtyardWorkflow.call
    reject=forms.CourtyardWorkflow.reject
    snapshot=forms.CourtyardWorkflow.snapshot

    def test_revision_pinned_exact_cut_contours(self):
        self.launch()
        _,brief=forms.CASES[0]
        draft=self.call("/api/brief/preview",{"brief":brief})
        p=self.call("/api/projects/from-brief",{"brief":brief,"review_token":draft["review_token"]})
        at="/api/projects/"+p["id"]
        edit={"revision":1,"instruction":"Move the entrance to the north side"}
        proposal=self.call(at+"/chat/propose",edit)
        self.assertEqual(self.call(at+"/chat/apply",{**edit,"proposal_token":proposal["proposal_token"]})["revision"],2)
        orth=self.call("/api/projects/from-brief",{"brief":BRIEF})
        stable=self.snapshot()
        for rev in (1,2):
            directory=self.call(at+f"/drawings?revision={rev}")
            self.assertEqual(directory["revision"],rev)
            self.assertEqual({s["id"]:s["section_dxf_url"] for s in directory["sheets"] if "section_dxf_url" in s},
                             {s:at+f"/drawings/{s}-section-linework.dxf?revision={rev}" for s in ("C301","C302")})
            for sheet,axis,station,ext,gap,side,edge,min_z,area in (
                ("C301","x",6170,8180,(2900,5280),"NORTH",7998,2070 if rev==2 else 0,2619560 if rev==1 else 2242820),
                ("C302","y",4090,12340,(4250,8090),"EAST",12158,2070 if rev==1 else 0,2691020 if rev==1 else 3067760)):
                with self.subTest(sheet=sheet,rev=rev):
                    route=at+f"/drawings/{sheet}-section-linework.dxf"
                    raw,headers=self.request(route+f"?revision={rev}")
                    self.assertEqual(headers["Cache-Control"],"no-store")
                    self.assertEqual(headers["Content-Disposition"],f'attachment; filename="archi-{sheet}-r{rev}-section-linework.dxf"')
                    doc=ezdxf.read(StringIO(raw.decode("ascii")))
                    audit=doc.audit()
                    self.assertFalse(audit.errors or audit.fixes)
                    self.assertEqual((doc.dxfversion,doc.units,doc.header["$TILEMODE"]),("AC1024",4,1))
                    self.assertTrue(all(not len(l) for l in doc.layouts if l.name!="Model"))
                    records=[]
                    for e in doc.modelspace():
                        self.assertEqual(e.dxftype(),"LWPOLYLINE")
                        self.assertTrue(e.closed)
                        points=list(e.get_points("xy"))
                        records.append((e.dxf.layer,points))
                    self.assertEqual(len(records),8)
                    native=self.call(at+f"/section?axis={axis}&coordinate_mm={station}&revision={rev}")
                    self.assertEqual(records,[(f"ARCHI_{sheet}_CUT_"+path["layer"].upper(),
                                              [tuple(xy) for xy in path["points_mm"][:-1]])
                                              for path in native["paths"]])
                    self.assertEqual(native["section_area_mm2"],area)
                    bounds=lambda pts: (min(x for x,y in pts),min(y for x,y in pts),
                                        max(x for x,y in pts),max(y for x,y in pts))
                    self.assertIn((edge,min_z,ext,2920),[bounds(v) for n,v in records if n.endswith("OUTSIDE_"+side)])
                    self.assertEqual(sorted((b[0],b[2]) for n,p in records if "_FLOOR_" in n
                                            for b in [bounds(p)] if b[1]==-166 and b[3]==0),[(0,gap[0]),(gap[1],ext)])
        for q in ("","?revision=0","?revision=1&revision=2","?revision=1&layers=floor"):
            self.reject(at+"/drawings/C301-section-linework.dxf"+q,None,422)
        self.reject(at+"/drawings/C301-section-linework.dxf?revision=999",None,404)
        orth_gallery=self.call("/api/projects/"+orth["id"]+"/drawings/orthogonal?revision=1")
        self.assertTrue(all("section_dxf_url" not in s for s in orth_gallery["sheets"]))
        self.reject("/api/projects/"+orth["id"]+"/drawings/C301-section-linework.dxf?revision=1",None,422)
        self.assertEqual(self.snapshot(),stable)

    def test_unsupported_offset_and_native_inner_loop_are_refused(self):
        from unittest.mock import patch
        import cadquery as cq
        from courtyard_ring import make_graph, parse_brief
        from courtyard_section_dxf import linework, supported_sheets
        from model import InputError
        g=parse_brief(forms.CASES[0][1])
        args=g["input"]
        off=make_graph(args["dimensions_mm"],args["room_names"],args["entry_side"],
                       court_center=[6270,4090])
        with self.assertRaisesRegex(InputError,"centered courtyard"):
            linework(off,"C301",1)
        self.assertEqual(supported_sheets(off,1),[])
        outer=cq.Solid.makeBox(12000,500,400)
        aperture=cq.Solid.makeBox(12002,200,100,cq.Vector(-1,100,100))
        with patch("courtyard_section_dxf.solids",return_value={"outside_east":outer.cut(aperture)}):
            with self.assertRaisesRegex(InputError,"no holes are flattened"):
                linework(g,"C301",1)
            self.assertNotIn("C301",supported_sheets(g,1))
