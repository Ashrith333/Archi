"""Synthetic pixel-only orthographic linework chosen independently of the application."""
from io import BytesIO
from PIL import Image, ImageDraw

MEASURE = {"width_mm":10000,"depth_mm":7000,"wall_height_mm":2800,
           "slab_thickness_mm":180,"doorway_height_mm":2100}


def image_bytes(mode="normal"):
    image=Image.new("L",(480,350),255)
    pencil=ImageDraw.Draw(image)
    pencil.rectangle((24,20,423,299),fill=0)
    pencil.rectangle((32,28,415,291),fill=255)
    pencil.rectangle((112,135,205,140),fill=0)
    pencil.rectangle((244,135,335,140),fill=0)
    if mode=="ambiguous":
        pencil.rectangle((110,195,211,202),fill=0)
    if mode=="skew":
        pencil.rectangle((30,28,30,288),fill=255)
    if mode=="irregular":
        image.putpixel((190,138),255)
    if mode=="rotated":
        image=image.transpose(Image.Transpose.ROTATE_90)
    out=BytesIO();image.save(out,format="PNG",optimize=False)
    return out.getvalue()
