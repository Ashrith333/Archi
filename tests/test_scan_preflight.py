"""Only synthetic, generated in-memory fixtures. No network, disk fixtures or OCR."""
import unittest
from unittest.mock import patch
from hashlib import sha256
import fitz
import scan_preflight as scan


def source(change=None, *, turn=0, gray=False, fmt="png", deflate=True, encrypt=None, size=(480,320)):
    w,h=size
    with fitz.open() as pdf:
        page=pdf.new_page(width=w,height=h)
        pix=fitz.Pixmap(fitz.csGRAY if gray else fitz.csRGB,(0,0,w,h),False)
        pix.clear_with(255)
        pix.set_rect(fitz.IRect(0,0,16,16),(0,) if gray else (255,0,0))
        pix.set_rect(fitz.IRect(48,60,384,65),(40,) if gray else (10,40,127))
        xref=page.insert_image(page.rect,stream=pix.tobytes(fmt))
        page.set_rotation(turn)
        if change:change(pdf,page,xref)
        options={} if encrypt is None else dict(encryption=fitz.PDF_ENCRYPT_AES_256,owner_pw="test",user_pw=encrypt)
        return pdf.tobytes(deflate=deflate,**options)


class ScanProfile(unittest.TestCase):
    def reject(self,payload):
        with patch.object(scan,"_render",side_effect=AssertionError("must reject before rendering")) as render:
            with self.assertRaises(scan.ScanError):scan.preview_pdf(payload)
            render.assert_not_called()

    def test_quarter_turns_and_identity(self):
        for angle,corner in [(0,(5,5)),(90,(314,5)),(180,(474,314)),(270,(5,474))]:
            with self.subTest(angle=angle):
                document=source(turn=angle)
                result=scan.preview_pdf(document)
                self.assertEqual(result,scan.preview_pdf(document))
                self.assertEqual(result.rotation,angle)
                self.assertEqual((result.width,result.height),(480,320))
                self.assertEqual((result.display_width,result.display_height),
                                 (320,480) if angle%180 else (480,320))
                pix=fitz.Pixmap(result.png)
                self.assertEqual((pix.width,pix.height),(result.display_width,result.display_height))
                self.assertEqual(pix.pixel(*corner),(255,0,0))
                self.assertEqual(result.pdf_sha256,sha256(document).hexdigest())
                self.assertEqual(result.png_sha256,sha256(result.png).hexdigest())
                self.assertRegex(result.source,r"^[0-9a-f]{64}$")
                self.assertFalse(hasattr(result,"scale"))

    def test_distinct_source_bytes_same_pixels(self):
        a,b=[scan.preview_pdf(source(deflate=d)) for d in (True,False)]
        self.assertEqual(a.png,b.png)
        self.assertNotEqual(a.source,b.source)

    def test_grayscale_flated_raw_and_jpeg(self):
        for fmt in ("png","jpeg"):
            for gray in (True,False):
                self.assertEqual(scan.preview_pdf(source(gray=gray,fmt=fmt)).width,480)

    def test_untrusted_inputs_and_locked(self):
        for b in (b"",None,bytearray(source()),b"%PDF-1.7\n%%EOF",source()[:-55],source()+b"junk",
                  b"0"*(scan.MAX_BYTES+1),source(encrypt="test"),source(encrypt="")):
            self.reject(b)

    def test_overlays_and_other_content(self):
        for edit in (lambda d,p,x:d.new_page(),
                     lambda d,p,x:p.insert_text((12,38),"Invisible OCR",render_mode=3),
                     lambda d,p,x:p.draw_line((10,100),(110,170)),
                     lambda d,p,x:p.add_text_annot((10,12),"note"),
                     lambda d,p,x:p.insert_image(p.rect,xref=x),
                     lambda d,p,x:p.set_cropbox(fitz.Rect(2,2,470,305)),
                     lambda d,p,x:d.xref_set_key(p.xref,"Rotate","45"),
                     lambda d,p,x:d.xref_set_key(x,"SMask",f"{x} 0 R"),
                     lambda d,p,x:d.xref_set_key(x,"BitsPerComponent","16")):
            with self.subTest(change=edit):self.reject(source(edit))

    def test_injected_ops_or_scaled_image_even_in_one_stream(self):
        for content in (b"BT 3 Tr ET",b"0 0 20 20 re S",b"/fzImg0 Do"):
            def update(doc,page,xref):
                doc.update_stream(page.get_contents()[0],page.read_contents()+content)
            self.reject(source(update))
        self.reject(source(lambda d,p,x:d.update_stream(p.get_contents()[0],p.read_contents().replace(b"480",b"475"))))

    def test_refuse_extra_unused_images(self):
        def extra(d,p,x):
            old=p.get_contents()[0]
            pix=fitz.Pixmap(fitz.csRGB,(0,0,12,12),False)
            pix.clear_with(11)
            p.insert_image(p.rect,stream=pix.tobytes("png"))
            d.xref_set_key(p.xref,"Contents",f"{old} 0 R")
        self.reject(source(extra))

    def test_size_limits_before_render(self):
        for a,b in [(4000,2001),(8193,32),(14401,10),(120,0)]:
            self.reject(source(lambda d,p,x:(d.xref_set_key(x,"Width",str(a)),d.xref_set_key(x,"Height",str(b)))))
        self.reject(source(lambda d,p,x:d.xref_set_key(p.xref,"MediaBox","[0 0 30000 20000]")))
        self.reject(source(lambda d,p,x:d.xref_set_key(p.xref,"MediaBox","[0 0 478 320]")))

    def test_stream_corruption_and_wrong_dimensions(self):
        self.reject(source(lambda d,p,x:d.update_stream(x,b"short")))
        self.reject(source(lambda d,p,x:d.update_stream(x,b"A"*500000)))
        def jpeg_edit(d,p,x):
            raw=d.xref_stream_raw(x)
            d.update_stream(x,raw[:-2],compress=False)
            d.xref_set_key(x,"Filter","/DCTDecode")
        self.reject(source(jpeg_edit,fmt="jpeg"))
        def wrong_size(d,p,x):
            d.xref_set_key(x,"Width","240")
            d.xref_set_key(x,"Height","160")
        self.reject(source(wrong_size,fmt="jpeg"))

    def test_exact_pixel_budget_without_allocating_large_images(self):
        self.assertEqual(scan._pixel_grid(2000,2000),(2000,2000))
        self.assertEqual(scan._pixel_grid(4000,2000),(2000,1000))
        for dimensions in ((4000,2001),(8193,1),(3101,1700),(1,0)):
            with self.assertRaises(scan.ScanError):scan._pixel_grid(*dimensions)

    def test_output_budget_using_reduced_cap(self):
        # Exercise the same reduction path with small fixtures, not a large native allocation.
        with patch.object(scan,"MAX_PREVIEW",100000):
            r=scan.preview_pdf(source(turn=90))
            self.assertEqual((r.image_width,r.image_height,r.width,r.height),(480,320,240,160))
            self.assertEqual((r.display_width,r.display_height),(160,240))
            self.assertLessEqual(r.display_width*r.display_height,100000)
            self.reject(source(size=(481,320)))


if __name__=="__main__":
    unittest.main()
