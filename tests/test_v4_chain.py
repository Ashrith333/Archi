"""V13 tee fixture. No CAD output, network or HTTP."""
import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from test_dxf_tee_divider import original_tee
from dxf_import import parse_dxf
from intake import InputError
from v4_chain import verified_head,verified_prefix
import project_library as lib

PID='b'*12+'4'+'b'*19


class Chain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=original_tee()
        m,w,p,dx=parse_dxf(cls.data,include_provenance=True)
        volume=8000*6000*180+27200*200*3000-200*(960*2100+1000*1000)+2235600000+656400000
        cls.first=dict(id=PID,revision=1,model=m,warnings=w,planner=p,
                       policy={'exterior_locked':True},operation={'type':'import'},
                       source=dict(kind='dxf',dxf=dx,sha256=hashlib.sha256(cls.data).hexdigest()),
                       checks=dict(solids=7,volume_mm3=float(volume)))

    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.dir=self.root/PID
        self.dir.mkdir()

    def chain(self,direct=False):
        rows=[deepcopy(self.first)]
        for i,(idx,delta) in enumerate(((0,180.),(0,-75.),(1,150.),(1,-75.)),2):
            row=deepcopy(rows[-1])
            row['revision']=i
            part=row['model']['partitions'][idx]
            door=part['doorway']
            old=door['center']
            door['center']+=delta
            op=dict(type='partition_doorway_move',partition_id=part['id'],opening=door['id'],
                    from_mm=old,to_mm=old+delta,delta_mm=delta)
            if i==2 and direct:
                row['partition_registry']=dict(parts=['P17','P18'],doors=['D57','D58'])
            else:
                op['origin']='chat'
            row['operation']=op
            rows.append(row)
        return rows

    def write(self,rows):
        for i,row in enumerate(rows,1):
            path=self.dir/f'revision-{i}'
            path.mkdir(exist_ok=True)
            (path/'revision.json').write_text(json.dumps(row))
        (self.dir/'current').write_text(str(len(rows)))

    def test_prefixes(self):
        for direct in (False,True):
            for n in range(1,5):
                rows=self.chain(direct)[:n]
                self.write(rows)
                for src in (None,self.data):
                    self.assertEqual(verified_head(self.root,PID,n,source_bytes=src),rows[-1])

    def test_archive_prefix_not_head(self):
        rows=self.chain()
        self.write(rows)
        with lib._directory(self.dir) as fd:
            self.assertEqual(verified_prefix(fd,PID,4),rows[3])
            with self.assertRaises(InputError):
                verified_head(self.root,PID,4)
            with self.assertRaises(InputError):
                verified_prefix(fd,'a'*12+'4'+'a'*19,4)
            self.write(rows[:3])
            with self.assertRaises(InputError):
                verified_prefix(fd,PID,4)
            rows[1]['operation']['type']='v4_spanning_shift'
            self.write(rows)
            with self.assertRaises(InputError):
                verified_prefix(fd,PID,4)

    def test_replay_refusals(self):
        for i,path,value in [
            (0,'policy.exterior_locked',1),(0,'operation.origin','chat'),
            (0,'source.dxf.profile','ARCHI ENVELOPE V3'),(0,'source.dxf.mm_per_source_unit',1.),
            (0,'source.extra',True),(1,'operation.extra',True),(1,'operation.origin','ui'),
            (1,'operation.opening','D58'),(1,'operation.delta_mm',-180.),
            (2,'operation.from_mm',3600.),(2,'operation.to_mm',3706.),
            (2,'model.partitions.1.doorway.center',4460.),(2,'model.openings.0.center',3320.),
            (2,'planner','other'),(2,'warnings',[]),(2,'design_context',{}),
            (2,'partition_registry',{'parts':['P17','P18'],'doors':['D57','D58']}),
            (2,'source.sha256','e'*64),(3,'checks.volume_mm3',1.),(3,'id','a'*32),
            (3,'model.foo',1),(3,'operation.type','rules_update'),(3,'policy.exterior_locked',False)
        ]:
            with self.subTest(path=path):
                rows=self.chain()[:4]
                obj=rows[i]
                *keys,last=path.split('.')
                for key in keys:
                    obj=obj[int(key) if key.isdigit() else key]
                obj[last]=value
                self.write(rows)
                with self.assertRaises(InputError):
                    verified_head(self.root,PID,4)
        rows=self.chain(True)[:4]
        rows[-1]['partition_registry']['doors'].append('D59')
        self.write(rows)
        with self.assertRaises(InputError):
            verified_head(self.root,PID,4)

    def test_external_anchor_and_bounds(self):
        rows=self.chain()
        self.write(rows)
        for n in (True,0,4,5):
            with self.assertRaises(InputError):
                verified_head(self.root,PID,n)
        self.write(rows[:1])
        with self.assertRaises(InputError):
            verified_head(self.root,PID,1,source_bytes=self.data+b' ')
        rows[0]['model']['openings'][0]['center']+=10.
        self.write(rows[:1])
        with self.assertRaises(InputError):
            verified_head(self.root,PID,1,source_bytes=self.data)
        path=self.dir/'revision-1'/'revision.json'
        path.write_text('{"revision":1,'+path.read_text()[1:])
        with self.assertRaises(InputError):
            verified_head(self.root,PID,1)

