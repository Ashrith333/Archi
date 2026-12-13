"""Reviewed entrance moves cut and close exactly one aperture each."""
import unittest

import test_courtyard_workflow as courtyards
import test_ifc as occ
from test_dxf import read_step


class CourtyardEntryMove(unittest.TestCase):
    request=courtyards.CourtyardWorkflow.request
    setUp=courtyards.CourtyardWorkflow.setUp
    launch=courtyards.CourtyardWorkflow.launch
    stop=staticmethod(courtyards.CourtyardWorkflow.stop)
    call=courtyards.CourtyardWorkflow.call
    reject=courtyards.CourtyardWorkflow.reject
    snapshot=courtyards.CourtyardWorkflow.snapshot
    glb_vertices=courtyards.CourtyardWorkflow.glb_vertices

    def make(self,brief):
        review=self.call('/api/brief/preview',{'brief':brief})
        return self.call('/api/projects/from-brief',{'brief':brief,'review_token':review['review_token']})

    def portal(self,side,dims):
        L,D,_,_,_,t,_,_,_,_,dw,dh,_=dims
        x,X=(L-dw)/2,(L+dw)/2
        y,Y=(D-dw)/2,(D+dw)/2
        return occ.box(*{'east':(L-t,y,0,L,Y,dh),'west':(0,y,0,t,Y,dh),
                         'north':(x,D-t,0,X,D,dh),'south':(x,0,0,X,t,dh)}[side])

    def step_evidence(self,at,dims,old,new):
        a=read_step(self.call(at+'/export/step?revision=1'),self.folder)
        b=read_step(self.call(at+'/export/step?revision=2'),self.folder)
        self.assertEqual((len(a),len(b)),(20,20))
        self.assertTrue(all(occ.BRepCheck_Analyzer(s,True).IsValid() for s in a+b))
        former=self.portal(old,dims)
        recent=self.portal(new,dims)
        volume=dims[5]*dims[10]*dims[11]
        for shapes,open_portal,closed_portal in ((a,former,recent),(b,recent,former)):
            self.assertAlmostEqual(sum(occ.common_volume(s,open_portal) for s in shapes),0,delta=1)
            self.assertAlmostEqual(sum(occ.common_volume(s,closed_portal) for s in shapes),volume,delta=1)
        self.assertAlmostEqual(sum(map(occ.volume,a)),sum(map(occ.volume,b)),delta=1)
        changed=[]
        for prior in a:
            later,=[s for s in b if all(abs(x-y)<.01 for x,y in zip(occ.bounds(prior),occ.bounds(s)))]
            share=occ.common_volume(prior,later)
            added,removed=occ.volume(later)-share,occ.volume(prior)-share
            if max(abs(added),abs(removed))>1:
                changed.append((added,removed))
        self.assertEqual(len(changed),2)
        for levels,wanted in zip(sorted(changed),((0,volume),(volume,0))):
            for actual,expected in zip(levels,wanted):
                self.assertAlmostEqual(actual,expected,delta=1)
        return volume

    def test_two_cardinal_moves_native_geometry_and_durable_lock(self):
        server=self.launch()
        oversized=courtyards.CASES[0][1].replace('entrance east','entrance north').replace('832 mm wide','4.3 m wide')
        before=self.snapshot()
        self.reject('/api/brief/preview',{'brief':oversized},422)
        self.assertEqual(self.snapshot(),before)
        # All four current interior portals share the entry width; each
        # existing portal is checked against the stricter wall-span grammar.
        projects=[]
        for (dims,brief),target in zip(courtyards.CASES,('north','south')):
            p=self.make(brief)
            projects.append((p,dims,target))
        for index,(p,dims,target) in enumerate(projects):
            old=dims[-1]
            pid=p['id']
            at='/api/projects/'+pid
            wrong='/api/projects/'+projects[1-index][0]['id']
            route=at+'/chat'
            names={f'outside_{old}',f'outside_{target}'}
            snapshot=self.snapshot()
            before_model=self.call(at)['model']
            before_step=self.call(at+'/export/step')
            before_mesh=self.call(at+'/export/mesh')
            req={'revision':1,'instruction':f'Move the entrance to the {target} side'}
            self.reject(route+'/propose',{'revision':1,'instruction':f'Move the entrance to the {old} side'},422)
            self.reject(route+'/propose',{'revision':1,'instruction':'Move the entrance to the northeast side'},422)
            offer=self.call(route+'/propose',req)
            self.assertFalse(offer['committed'])
            self.assertEqual(offer['operation'],{'type':'courtyard_entry_relocate','from_side':old,'to_side':target,
                                                'portal':'portal_entry','origin':'chat'})
            entry=offer['preview']['entry']
            self.assertEqual(entry,{'from_side':old,'to_side':target,'room':before_model['input']['room_names'][target],
                                    'old_station_mm':[(dims[1]-dims[10])/2,(dims[1]+dims[10])/2],
                                    'new_station_mm':[(dims[0]-dims[10])/2,(dims[0]+dims[10])/2]})
            self.assertEqual(offer['preview']['model']['input']['entry_side'],target)
            self.assertEqual({m['layer'] for m in offer['preview']['meshes']},names)
            changes={m['layer']:m for m in offer['preview']['changes']}
            added=dims[5]*dims[10]*dims[11]
            for layer,field in ((f'outside_{old}','added_mm3'),(f'outside_{target}','removed_mm3')):
                self.assertAlmostEqual(changes[layer][field],added,delta=1)
            body={**req,'proposal_token':offer['proposal_token']}
            self.reject(route+'/apply',{**body,'proposal_token':'0'*64},422)
            self.reject(route+'/apply',{**body,'instruction':req['instruction']+'. '},422)
            if index==0:
                self.reject(wrong+'/chat/apply',body,422)
            self.assertEqual(self.call(at)['model'],before_model)
            self.assertEqual(self.call(at+'/export/mesh'),before_mesh)
            self.assertEqual(self.call(at+'/export/step'),before_step)
            self.assertEqual(self.snapshot(),snapshot)
            approved=self.call(route+'/apply',body)
            self.assertEqual((approved['id'],approved['revision']),(pid,2))
            self.assertEqual(offer['preview']['model'],approved['model'])
            self.reject(route+'/apply',body,409)
            self.assertEqual(self.call(at+'/export/step?revision=1'),before_step)
            later_mesh=self.call(at+'/export/mesh?revision=2')
            self.assertCountEqual([m for m in before_mesh if m['layer'] not in names],
                                  [m for m in later_mesh if m['layer'] not in names])
            self.assertCountEqual(offer['preview']['meshes'],[m for m in later_mesh if m['layer'] in names])
            glb=self.glb_vertices(self.call(at+'/export/glb?revision=2&layers='+','.join(sorted(names))))
            self.assertEqual(set(glb),names)
            newer=approved['model']
            self.assertEqual(newer['input']['entry_side'],target)
            for key in ('rooms','court','circulation','walls','panels'):
                self.assertEqual(newer[key],before_model[key])
            self.assertEqual([q for q in newer['portals'] if q['id']!='portal_entry'],
                             [q for q in before_model['portals'] if q['id']!='portal_entry'])
            entrance,=[q for q in newer['portals'] if q['id']=='portal_entry']
            self.assertEqual(entrance['host'],f'outside_{target}')
            self.assertEqual(entrance['nodes'],[f'room_{target}','outdoors'])
            self.assertEqual(entrance['station_mm'],[(dims[0]-dims[10])/2,(dims[0]+dims[10])/2])
            self.assertEqual(entrance['axis'],'x')
            self.step_evidence(at,dims,old,target)
            diff=self.call(at+'/compare?from_revision=1&to_revision=2')
            self.assertEqual({r['layer'] for r in diff['layers'] if r['status']=='modified'},names)
            for key in ('added_mm3','removed_mm3'):
                self.assertAlmostEqual(diff['totals'][key],added,delta=1)
        self.stop(server)
        self.launch()
        for p,dims,target in projects:
            at='/api/projects/'+p['id']
            saved=self.call(at)
            self.assertEqual((saved['revision'],saved['model']['input']['entry_side']),(2,target))
            prior=self.call(at+'?revision=1')
            self.assertEqual(prior['model']['input']['entry_side'],dims[-1])
            row=self.call(at+'/history')['revisions'][0]
            self.assertEqual((row['operation'],row['from_side'],row['to_side']),('courtyard_entry_relocate',dims[-1],target))
            chat=self.call(at+'/chat')
            self.assertIsNone(chat['context'])
            turn=chat['turns'][-1]
            self.assertEqual(turn['operation']['to_side'],target)
            self.assertIn(target,turn['summary'].casefold())
        p,dims,target=projects[0]
        at='/api/projects/'+p['id']
        req={'revision':2,'instruction':f'Move the entrance to the {dims[-1]} side'}
        pending=self.call(at+'/chat/propose',req)
        locked=self.call(at+'/rules',{'revision':2,'exterior_locked':True})
        self.assertEqual((locked['revision'],locked['policy']['exterior_locked']),(3,True))
        before=self.snapshot()
        self.reject(at+'/chat/propose',{**req,'revision':3},422)
        self.reject(at+'/chat/apply',{**req,'proposal_token':pending['proposal_token']},409)
        self.assertEqual(self.snapshot(),before)
        unlocked=self.call(at+'/rules',{'revision':3,'exterior_locked':False})
        self.assertEqual((unlocked['revision'],unlocked['policy']['exterior_locked']),(4,False))
        req['revision']=4
        offer=self.call(at+'/chat/propose',req)
        restored=self.call(at+'/chat/apply',{**req,'proposal_token':offer['proposal_token']})
        self.assertEqual((restored['id'],restored['revision'],restored['model']['input']['entry_side']),(p['id'],5,dims[-1]))
