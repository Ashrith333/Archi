"""Pure checks of supplemental dimensions, not substitutes for Native Registry."""
from copy import deepcopy
import unittest
from composite_ifc_contract import FORMAT, PROFILE, ROOMS, verified_contract, identity

PID='a'*32
SEAL='e'*64
def sample():
    rooms={
        'east':[11990,3200,16110,9100], 'south':[190,190,16110,3010],
        'north_west':[190,9290,8040,12110], 'north_east':[8220,9290,16110,12110],
        'west_south':[190,3200,4310,6060], 'west_north':[190,6240,4310,9100]}
    walls={'walk_wall_north':[4310,9100,11990,9290],'walk_wall_south':[4310,3010,11990,3200],
           'walk_wall_west':[4310,3200,4500,9100],'walk_wall_east':[11800,3200,11990,9100],
           'outside_south':[0,0,16300,190]}
    # Unused walls/panels are stubs; the pure layer cannot attest physical material.
    g={'schema':PROFILE,'units':'mm','exterior_locked':True,'input':{'entry_side':'south',
          'dimensions_mm':{'wall_height':3200}},'base':{'revision':2},'court':{},'retired':{},'circulation':{},
       'rooms':[{'id':'room_'+k,'rect_mm':v,'name':k,'area_mm2':(v[2]-v[0])*(v[3]-v[1])} for k,v in rooms.items()],
       'walls':[{'id':k,'rect_mm':v} for k,v in walls.items()]+[{'id':'stub'+str(i)} for i in range(9)],
       'panels':[{'id':'p'+str(i)} for i in range(8)],'portals':[]}
    for role,center in zip((*ROOMS,'entry'),(6150,8150,6200,10100,5300,7000,8150)):
        side=role.split('_')[0]
        host='outside_south' if role=='entry' else 'walk_wall_'+side
        half=450 if side=='west' else 465
        g['portals'].append({'id':'portal_'+role,'axis':'y' if side in ('east','west') else 'x',
            'station_mm':[center-half,center+half],'host':host,'height_mm':2100 if side=='west' else 2130,
            'nodes':['room_south','outdoors'] if side=='entry' else ['room_'+role,'walk_'+side],'base_mm':0})
    return {'format':FORMAT,'id':PID,'model':g,'assets':{'model.step':SEAL},'policy':{'exterior_locked':True},'revision':3}

class Contract(unittest.TestCase):
    def test_measurements(self):
        r=sample();copy=deepcopy(r)
        wire=verified_contract(r,PID,3,SEAL)
        self.assertEqual(wire['gaps']['portal_west_north'],('walk_wall_west',(4310,6550,0),(190,900,2100)))
        self.assertEqual(wire['gaps']['portal_north_west'],('walk_wall_north',(5735,9100,0),(930,190,2130)))
        self.assertEqual(wire['spaces']['room_north_west'][2],(7850,2820,3200))
        self.assertEqual(r,copy)
    def test_stable(self):
        args=(PID,'IfcWall','outside_south')
        self.assertEqual(identity(*args),identity(*args))
        self.assertNotEqual(identity(*args),identity('b'*32,*args[1:]))
        self.assertNotEqual(identity(*args),identity(PID,'IfcSpace',args[-1]))
    def test_refusals(self):
        for pid,n,digest in [('b'*32,3,SEAL),(PID,True,SEAL),(PID,4,SEAL),(PID,3,'f'*64)]:
            with self.assertRaises(ValueError):verified_contract(sample(),pid,n,digest)
        for update in (dict(schema='courtyard-ring-v1'),dict(units='m'),dict(windows=[]),dict(exterior_locked=False)):
            r=sample();r['model'].update(update)
            with self.assertRaises(ValueError):verified_contract(r,PID,3,SEAL)
        for update in (dict(axis='x'),dict(nodes=['room_north','walk_west']),dict(station_mm=[100,500]),
                       dict(host='walk_wall_west'),dict(base_mm=2),dict(height_mm=3300)):
            r=sample();r['model']['portals'][0].update(update)
            with self.assertRaises(ValueError):verified_contract(r,PID,3,SEAL)
        for k in ('rooms','portals','panels','walls'):
            r=sample();r['model'][k][0]=r['model'][k][-1]
            with self.assertRaises(ValueError):verified_contract(r,PID,3,SEAL)

if __name__=='__main__':unittest.main()
