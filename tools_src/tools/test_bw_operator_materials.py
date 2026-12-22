"""Implementation-level checks with only synthetic colors and the installed DDS decoder."""
import io
import struct
import unittest
from PIL import Image
import bw_operator_materials as m


class MaterialChecks(unittest.TestCase):
    def test_decode_sub_block_mips(self):
        for fmt in m.FORMATS:
            for size in ((2,2),(8,4),(4,16),(64,64)):
                with self.subTest(fmt=fmt,size=size):
                    image=Image.new("RGBA",size,(60,178,113,91))
                    raw=m.dds_bytes(image,fmt)
                    levels=m.mip_sizes(*size)
                    self.assertEqual(len(levels),struct.unpack_from("<I",raw,28)[0])
                    self.assertEqual(Image.open(io.BytesIO(raw)).size,size)
                    fmt_name,header,block=m.FORMATS[fmt]
                    self.assertEqual(len(raw),header+sum(((w+3)//4)*((h+3)//4)*block for w,h in levels))
                    self.assertEqual(struct.unpack_from("<I",raw,20)[0],((size[0]+3)//4)*((size[1]+3)//4)*block)

    def test_uniform_swatch(self):
        color=Image.new("RGBA",(64,64),(77,20,17,255))
        for name in ("test_cloth","test_metal","test_boot","test_face","test_generic"):
            a,kind=m.estimated_maps(color,name)
            b,_=m.estimated_maps(color,name)
            for channel,im in a.items():
                fmt="BC5" if channel=="normal" else "BC1"
                raw=m.dds_bytes(im,fmt)
                self.assertEqual(raw,m.dds_bytes(b[channel],fmt))
                decoded=Image.open(io.BytesIO(raw))
                lo,hi=decoded.getextrema()[0]
                self.assertLess(lo,hi,(name,channel))
        self.assertEqual(color.getpixel((3,4)),(77,20,17,255))

    def test_bc3_has_alpha(self):
        im=Image.new("RGBA",(8,8),(255,255,255,0))
        im.putpixel((3,3),(255,255,255,255))
        self.assertEqual(Image.open(io.BytesIO(m.dds_bytes(im,"BC3"))).getextrema()[3],(0,255))


if __name__=="__main__":
    unittest.main()
