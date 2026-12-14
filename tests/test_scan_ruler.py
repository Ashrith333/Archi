from scan_ruler import *
from dataclasses import replace as R, FrozenInstanceError
from unittest import TestCase

p=Reference(Span((0,0),(600,0)),'6',Unit.M)
q=Reference(Span((650,10),(650,410)),'4000',Unit.MM)
s=Sheet('a'*64,700,500,0,p,q)
z=Span((0,0),(150,200))
def yes(t):return confirm(t,review(t),accept=True)
def with_q(**kw):return R(s,check=R(q,**kw))
def rotated(a,t):
    x,y=a
    return {0:a,90:(499-y,x),180:(699-x,499-y),270:(y,699-x)}[t]
def turn(seg,t):return Span(rotated(seg.a,t),rotated(seg.b,t))

class Ruler(TestCase):
    def bad(self,case,why=''):
        with self.subTest(case=case),self.assertRaisesRegex(ValueError,why):review(case)
    def test_positive(self):
        self.assertEqual(review(s).mm_per_pixel,10)
        self.assertEqual(length_mm(s,z,yes(s)),2500)
        self.assertEqual(length_mm(s,Span((1,1),(0,1)),yes(s)),10)
        with self.assertRaises(FrozenInstanceError):s.width=1
    def test_units(self):
        for unit,value,expect in [(Unit.MM,'1',1),(Unit.CM,'0.1',1),(Unit.M,'0.001',1),(Unit.FT,'1',F(1524,5)),(Unit.IN,'12',F(1524,5))]:
            a=R(s,first=R(p,value=value,unit=unit),check=R(q,value=value,unit=unit,span=Span((650,0),(650,400))))
            a=R(a,first=R(a.first,span=Span((0,0),(400,0))))
            self.assertEqual(review(a).primary_mm,expect)
            self.assertEqual(length_mm(a,a.check.span,yes(a)),Decimal(expect.numerator)/expect.denominator)
    def test_units_refuse(self):
        for val in ('','1:50','3 ft','1/4','2,500','-3','nan','inf','0','0.0','1e3',' 4','0.0000001','100000001','9'*90,'٥',1,True,None,float('inf')):
            self.bad(with_q(value=val),'positive')
        for unit in ('mm',None,1,False):self.bad(with_q(unit=unit),'explicit')
    def test_mismatch(self):
        for value in ('3959.999999','4040.000001','4200','399'):
            self.bad(with_q(value=value),'more than 1%')
        for value in ('3960','4040','4039.999999'):
            a=with_q(value=value)
            self.assertEqual(length_mm(a,z,yes(a)),2500)
    def test_disjoint(self):
        for ab in [((0,0),(0,200)),((600,0),(600,400)),((400,0),(100,0)),((200,0),(200,300)),((0,0),(600,0))]:
            self.bad(with_q(span=Span(*ab)),'overlap')
        self.bad(R(s,first=R(p,span=Span((0,250),(600,250))),check=R(q,span=Span((250,10),(250,410)))),'cross')
    def test_angle(self):
        for shift in (34,-34,0):
            review(with_q(span=Span((650,410),(650+shift,10)),value='4010'))
        for shift in (35,-35):
            self.bad(with_q(span=Span((650,410),(650+shift,10))),'perpendicular')
    def test_input(self):
        for key,values in dict(source=['',None,'g'*64],width=[0,True,1.0,1000001],height=[-1,float('nan')],rotation=[-90,False,360,45,0.0]).items():
            for v in values:self.bad(R(s,**{key:v}),'sheet')
        for point in (None,[0,1],(0,),('1',0),(0,False),(1.0,0),(float('nan'),1),(-1,0),(0,500),(700,0)):
            self.bad(with_q(span=Span(point,q.span.b)))
            with self.assertRaises(ValueError):length_mm(s,Span(point,(1,1)),yes(s))
        for end in (10,209):self.bad(with_q(span=Span((650,10),(650,end))),'at least 200')
        review(with_q(span=Span((650,10),(650,210)),value='2000'))
        with self.assertRaises(ValueError):length_mm(s,Span((0,0),(0,0)),yes(s))
    def test_rotation(self):
        for t in (0,90,180,270):
            a=R(s,rotation=t,first=R(p,span=turn(p.span,t)),check=R(q,span=turn(q.span,t)))
            self.assertEqual(length_mm(a,turn(z,t),yes(a)),2500)
            self.assertEqual(length_mm(a,turn(Span((699,499),(699,498)),t),yes(a)),10)
            with self.assertRaises(ValueError):length_mm(a,Span((0,0),(500,500)),yes(a))
            if t:
                with self.assertRaises(ValueError):length_mm(a,turn(z,t),yes(s))
    def test_confirm(self):
        with self.assertRaises(TypeError):Confirmed(review(s))
        for value in (False,None,1,'yes'):
            with self.assertRaises(ValueError):confirm(s,review(s),accept=value)
        for token in (None,True,review(s),'yes'):
            with self.assertRaises(ValueError):length_mm(s,z,token)
        for a in (R(s,width=701),R(s,height=501),R(s,source='b'*64),with_q(value='3999'),with_q(value='4',unit=Unit.M),with_q(span=Span((649,10),(649,410)))):
            with self.assertRaises(ValueError):confirm(a,review(s),accept=True)
            with self.assertRaises(ValueError):length_mm(a,z,yes(s))
