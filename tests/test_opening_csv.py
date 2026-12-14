import csv,io,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"archi"))
from copy import deepcopy
from opening_csv import schedule,HEADER

PID='0'*32
D=dict(id='D01',wall='south',width=850,height=2050,base=0,center=1750)
W=dict(id='W01',wall='east',width=1250,height=1050,base=910,center=2200)
MODEL=dict(length=6400,depth=4400,thickness=180,height=2900,slab=160,openings=[W,D])
DOC=dict(id=PID,source={'kind':'pdf'},revision=1,current_revision=1,model=MODEL)

def render(doc=DOC,n=1):return schedule(doc,project=PID,revision=n)
def parse(data):
    return list(csv.DictReader(io.StringIO(data.decode(),newline=''),strict=True))

class TestCSV(unittest.TestCase):
    def test_real_csv(self):
        b=render()
        self.assertEqual(b.count(b'\r\n'),3)
        d,w=parse(b)
        self.assertEqual(tuple(d),HEADER)
        self.assertEqual([d['mark'],d['center_mm'],d['jamb_min_mm'],d['jamb_max_mm'],d['station_datum']],['D01','1750','1325','2175','west_to_east'])
        self.assertEqual([w['mark'],w['base_above_ffl_mm'],w['head_above_ffl_mm'],w['station_datum']],['W01','910','1960','south_to_north'])
        self.assertEqual(d['project_ref'],'project_'+PID)
    def test_older(self):
        before=deepcopy(DOC)
        old=render()
        head=dict(DOC,current_revision=2,revision=2,model=dict(MODEL,openings=[dict(D,center=2050),W]))
        a,b=parse(render(head,2))
        self.assertEqual([a['revision'],a['jamb_min_mm'],a['jamb_max_mm']],['2','1625','2475'])
        self.assertEqual(render(dict(DOC,current_revision=2)),old)
        self.assertEqual(before,DOC)
        for doc,n in ((head,1),(DOC,2),(DOC,None),(DOC,True),(DOC,'1'),(dict(DOC,current_revision=0),1),(dict(DOC,id='1'*32),1)):
            with self.assertRaises(ValueError):render(doc,n)
    def test_refuse_profiles(self):
        for patch in [dict(schema='other'),dict(partitions=[]),dict(window_assemblies=[{}]),dict(openings=[]),dict(openings=[D,D]),dict(openings=[D,dict(D,id='D02')]),dict(height=0),dict(length=999999999)]:
            with self.assertRaises(ValueError):render(dict(DOC,model=dict(MODEL,**patch)))
        for k in ('brief','archi-snapshot','@x','typed'):
            with self.assertRaises(ValueError):render(dict(DOC,source={'kind':k}))
    def test_numbers(self):
        for x in (float('nan'),float('inf'),True,-1,'100',0,999999999999):
            with self.assertRaises(ValueError):render(dict(DOC,model=dict(MODEL,openings=[dict(D,width=x)])))
        for k in ('pdf','dxf','ifc'):
            row,=parse(render(dict(DOC,source={'kind':k},model=dict(MODEL,openings=[dict(D,width=850.5)]))))
            self.assertEqual((row['jamb_min_mm'],row['source_kind']),('1324.75',k))
    def test_no_free_text(self):
        for x in ('=1+1','+cmd','@SUM(A1)','-1','\t=x','D01\n','D01,=x','D01\r@x'):
            self.assertEqual(render(dict(DOC,title=x,planner=x)),render())
            for f in ('wall','id','width'):
                with self.assertRaises(ValueError):render(dict(DOC,model=dict(MODEL,openings=[dict(D,**{f:x})])))
