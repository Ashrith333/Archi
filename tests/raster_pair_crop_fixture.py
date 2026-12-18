"""Independent synthetic plan with notes only outside its reviewed region."""
from base64 import b64encode
from io import BytesIO
from PIL import Image,ImageDraw

C=[31,39,235,203]
M=dict(width_mm=9000,depth_mm=7000,wall_height_mm=2700,
       slab_thickness_mm=160,doorway_height_mm=2050)
G=[[60,60,79,66],[166,77,172,98]]
SOURCE_G=[[91,99,110,105],[197,116,203,137]]

def fixture(variant="ok"):
    im=Image.new("RGB",(280,240),(255,255,255))
    d=ImageDraw.Draw(im)
    black=(0,0,0)
    def box(bounds):
        x,y,X,Y=bounds
        d.rectangle((x+C[0],y+C[1],X+C[0]-1,Y+C[1]-1),fill=black)
    box((12,14,192,154))
    d.rectangle((48,58,217,187),fill=(255,255,255))
    for bounds in [(26,60,60,66),(79,60,118,66),(166,35,172,77),(166,98,172,139)]:
        box(bounds)
    d.text((45,11),"TRAINING ROOM RENOVATION",fill=(95,100,104))
    d.line((43,31,222,31),fill=black)
    d.text((76,208),"9000 x 7000",fill=(90,95,110))
    if variant=="extra":box((127,116,132,119))
    if variant=="gray":d.point((112,149),fill=(30,30,30))
    if variant=="other_note":d.point((13,16),fill=(110,132,160))
    raw=BytesIO();im.save(raw,format="PNG")
    return raw.getvalue()

def encoded(variant="ok"):return b64encode(fixture(variant)).decode()
