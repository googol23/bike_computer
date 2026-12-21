"""Host smoke tests; fake tiles are used only as fixtures, never shipped."""
import argparse
import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import pack
import sim
import device_bench as device


class BenchmarkTests(unittest.TestCase):
    def test_packed_frames_and_samples(self):
        for width in (155, 310):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                points = [(49.9000, 8.6500), (49.8960, 8.6501)]
                gpx = root / "test.gpx"
                gpx.write_text('<gpx><trk><trkseg>'
                               + ''.join('<trkpt lat="%s" lon="%s"/>' % p for p in points)
                               + '</trkseg></trk></gpx>')
                z = 16
                tile = sim.rgb565(Image.new("RGB", (256, 256), "red"))
                for x,y in sim.needed([points], z):
                    path = sim.tilepath(root / "tiles", z, x, y)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(tile)
                dest = root / "test.omap"
                pack.build(argparse.Namespace(route=gpx, tiles=root/"tiles",
                    output=dest, zoom=z, width=width, speed=25, period=1000,
                    anchor=70, distance=200))
                raw = dest.read_bytes()
                magic,version,w,h,z,period,frames,count,anchor = struct.unpack_from(pack.HEADER, raw)
                self.assertEqual((magic,version,w,h,z,period,anchor), (b'OMAP',1,width,208,16,1000,70))
                self.assertGreater(frames,1)
                self.assertEqual(count,29)
                stride = ((w*h*2+511)//512)*512
                offset = 512 + frames*stride
                self.assertEqual(len(raw),offset+count*8)
                self.assertEqual(raw[512+w*h*2:512+stride],bytes(stride-w*h*2))
                for i in range(count):
                    f,x,y = struct.unpack_from(pack.SAMPLE,raw,offset+i*8)
                    self.assertLess(f,frames)
                    self.assertTrue(5<=x<w-5 and 5<=y<h-5)

    def test_interpolation(self):
        pts = [(49.9,8.65),(49.9,8.65),(49.89,8.65)]
        d = list(pack.replay(pts, 10, 50))
        self.assertEqual([x for x,p in d], [0,10,20,30,40,50])
        self.assertAlmostEqual(pack.distance(d[0][1],d[-1][1]),50,places=3)

    def test_marker_restore(self):
        class Display:
            w = 320
            buffer = bytearray(w*480*2)
            _buffer_view = memoryview(buffer)
            def _mark_dirty(self,*args):
                self.dirty = args
        w,h=155,208
        base = memoryview(bytearray([0x12,0x34]*(w*h)))
        display=Display()
        device.restore_marker(display,base,w,20,40)
        self.assertEqual(display.dirty,(20,209,11,11))
        for y in range(480):
            start=(y*320+20)*2
            expect = bytes([0x12,0x34]*11) if 209<=y<220 else bytes(22)
            self.assertEqual(display.buffer[start:start+22],expect)
        self.assertEqual(sum(v!=0 for v in display.buffer),242)

if __name__ == "__main__":
    unittest.main()
