"""Authored test plan, not a survey. Bounds use exclusive right/bottom."""
from base64 import b64encode
from io import BytesIO

from PIL import Image, ImageDraw

MEASURE = dict(width_mm=9000, depth_mm=6800, wall_height_mm=2750,
               slab_thickness_mm=155, doorway_height_mm=2070)
GAPS = [[60,44,78,48],[99,90,117,94]]


def parallel_png(variant="clean"):
    image=Image.new("1",(196,152),1)
    d=ImageDraw.Draw(image)
    def rect(box, color):
        x,y,X,Y=box
        d.rectangle((x,y,X-1,Y-1),fill=color)
    rect((8,7,188,143),0)
    rect((12,11,184,139),1)
    for box in [(30,44,60,48),(78,44,88,48)]:
        rect(box,0)
    y=44 if variant=="same_band" else 90
    left=93 if variant=="same_band" else 36
    rect((left,y,99,y+4),0)
    rect((117,y+(variant=="misaligned"),168,y+4+(variant=="misaligned")),0)
    if variant=="joined":
        rect((42,46,44,92),0)
    out=BytesIO()
    image.save(out,format="PNG")
    raw=out.getvalue()
    assert raw[24:29]==b"\x01\x00\x00\x00\x00"
    return raw


def encoded(variant="clean"):
    return b64encode(parallel_png(variant)).decode("ascii")
