from io import BytesIO
from PIL import Image,ImageDraw
import base64
M=dict(width_mm=8000,depth_mm=6000,wall_height_mm=2700,slab_thickness_mm=160,doorway_height_mm=2050)
def img(name='ok'):
 i=Image.new('L',(200,160),255); p=ImageDraw.Draw(i)
 p.rectangle((10,10,169,129+0),0);p.rectangle((15,15,164,124),255)
 p.rectangle((25,62,79,67),0);p.rectangle((100,62,121,67),0)
 # second independent Y-axis trace, same floor, minimum modeled portal width 900 mm
 if name=='crossed':
    p.rectangle((86,32,91,57),0);p.rectangle((86,78,91,112),0)
 elif name=='collinear':
    p.rectangle((130,62,144,67),0);p.rectangle((149,62,161,67),0)
 else:
    p.rectangle((150,40,155,64),0);p.rectangle((150,83,155,113),0)
 if name=='text':p.text((95,94),'ROOM 2',0)
 if name=='joined':p.line((121,64,150,64),0)
 if name=='touches_shell':p.line((155,113,168,113),0)
 if name=='gray_mark':p.rectangle((100,99,111,104),128)
 if name=='offset':p.rectangle((150,83,155,113),255);p.rectangle((149,83,154,113),0)
 x=BytesIO();i.save(x,format='PNG');return base64.b64encode(x.getvalue()).decode()
G=[[80,62,100,68],[150,65,156,83]]
