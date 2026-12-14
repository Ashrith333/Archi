"""Transient reference ruler only. No image decoding, OCR, storage or geometry creation.
Caller preflights an undistorted, single-scale plan and image budgets. Feed integer
pixel-centre indices in the displayed quarter-turn orientation, after undoing CSS zoom.
source is a digest of the source page+raster+crop identity. Receipts bind to inputs;
they are not authentication, a signature or proof of a human click.
"""
from dataclasses import dataclass
from decimal import Decimal, localcontext, Context
from enum import Enum
from fractions import Fraction as F
from hashlib import sha256
import re

class Unit(Enum):
    MM=F(1)
    CM=F(10)
    M=F(1000)
    FT=F(1524,5)
    IN=F(127,5)

@dataclass(frozen=True,slots=True)
class Span:
    a: tuple[int,int]
    b: tuple[int,int]

@dataclass(frozen=True,slots=True)
class Reference:
    span: Span
    value: str
    unit: Unit

@dataclass(frozen=True,slots=True)
class Sheet:
    source: str
    width: int
    height: int
    rotation: int
    first: Reference
    check: Reference

@dataclass(frozen=True,slots=True)
class Review:
    digest: str
    primary_mm: F
    check_mm: F
    primary_scale_squared: F
    check_scale_squared: F
    @property
    def mm_per_pixel(self):
        return _sqrt(self.primary_scale_squared)

@dataclass(frozen=True,slots=True,init=False)
class Confirmed:
    review: Review

    def __init__(self,s:Sheet,displayed:Review,*,accept:bool):
        current=review(s)
        if accept is not True or type(displayed) is not Review or displayed!=current:
            raise ValueError("Review and explicitly confirm the current references and scale.")
        object.__setattr__(self,"review",current)

def _sqrt(q):
    with localcontext(Context(prec=32)):
        return (Decimal(q.numerator)/Decimal(q.denominator)).sqrt()

def _mm(r):
    if type(r) is not Reference or type(r.unit) is not Unit:
        raise ValueError("Both references need explicit mm, cm, m, ft or in units.")
    if type(r.value) is not str or len(r.value)>16 or not re.fullmatch(r'[0-9]{1,9}(?:[.][0-9]{1,6})?',r.value):
        raise ValueError("Enter a positive decimal length, not a scale or unit expression.")
    m=F(r.value)*r.unit.value
    if not 0<m<=100_000_000:
        raise ValueError("Reference must be positive and no longer than 100 km.")
    return m

def _point(sheet,p):
    if type(p) is not tuple or len(p)!=2 or any(type(i) is not int for i in p):
        raise ValueError("Use integer pixel centre coordinates.")
    x,y=p
    w,h,t=sheet.width,sheet.height,sheet.rotation
    if not (0<=x<max(w,h) and 0<=y<max(w,h)):
        raise ValueError("Point outside image; do not clip.")
    u,v={0:(x,y),90:(y,h-1-x),180:(w-1-x,h-1-y),270:(w-1-y,x)}[t]
    if not (0<=u<w and 0<=v<h):
        raise ValueError("Point outside image; do not clip.")
    return u,v

def _span(sheet,s,minimum):
    if type(s) is not Span:
        raise ValueError("Two endpoints required.")
    a,b=_point(sheet,s.a),_point(sheet,s.b)
    dx,dy=b[0]-a[0],b[1]-a[1]
    n=dx*dx+dy*dy
    if n<minimum**2:
        raise ValueError(f"Span must be at least {minimum} native pixel(s).")
    return a,b,dx,dy,n

def _side(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def _touch(a,b,c,d):
    if any(max(a[i],b[i])<min(c[i],d[i]) or max(c[i],d[i])<min(a[i],b[i]) for i in (0,1)):
        return False
    return _side(a,b,c)*_side(a,b,d)<=0 and _side(c,d,a)*_side(c,d,b)<=0

def review(s:Sheet)->Review:
    if (type(s) is not Sheet or type(s.source) is not str or not re.fullmatch('[0-9a-f]{64}',s.source)
        or any(type(i) is not int or not 1<=i<=1_000_000 for i in (s.width,s.height))
        or type(s.rotation) is not int or s.rotation not in (0,90,180,270)):
        raise ValueError("Invalid sheet identity, pixel dimensions or quarter turn.")
    m,j=_mm(s.first),_mm(s.check)
    a,b,x,y,n=_span(s,s.first.span,200)
    c,d,u,v,k=_span(s,s.check.span,200)
    if _touch(a,b,c,d):
        raise ValueError("References must not cross, overlap or share an endpoint.")
    # Conservative rational lower bound on sin(5 degrees).
    if (x*u+y*v)**2 * 10**24 > 87155742747**2*n*k:
        raise ValueError("References must be perpendicular within 5 degrees.")
    primary,check=m*m/n,j*j/k
    if not F(99,100)**2*primary<=check<=F(101,100)**2*primary:
        raise ValueError("Second scale differs from the first by more than 1%. Recheck both spans and units; no averaging.")
    fields=(s.source,s.width,s.height,s.rotation,a,b,s.first.value,s.first.unit.name,c,d,s.check.value,s.check.unit.name)
    return Review(sha256(repr(('reference-ruler-v1',fields)).encode('ascii')).hexdigest(),m,j,primary,check)

def confirm(s:Sheet,displayed:Review,*,accept:bool)->Confirmed:
    return Confirmed(s,displayed,accept=accept)

def length_mm(s:Sheet,segment:Span,confirmation:Confirmed)->Decimal:
    current=review(s)
    if type(confirmation) is not Confirmed or type(confirmation.review) is not Review or confirmation.review!=current:
        raise ValueError("Current scale confirmation required.")
    return _sqrt(current.primary_scale_squared*_span(s,segment,1)[4])
