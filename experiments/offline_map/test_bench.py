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

    def test_reusable_marker_restore(self):
        class FrameBuffer:
            def __init__(self, buffer, w, h, fmt):
                self.buffer, self.w, self.h = buffer, w, h

            def blit(self, source, x, y):
                for dy in range(self.h):
                    for dx in range(self.w):
                        sx, sy = dx - x, dy - y
                        if 0 <= sx < source.w and 0 <= sy < source.h:
                            dst = (dy * self.w + dx) * 2
                            src = (sy * source.w + sx) * 2
                            self.buffer[dst : dst + 2] = source.buffer[src : src + 2]

        class Framebuf:
            RGB565 = 1

        Framebuf.FrameBuffer = FrameBuffer

        class Display:
            def blit(self, fb, x, y, w, h):
                self.last = (bytes(fb.buffer), x, y, w, h)

        w, h = 155, 208
        base = FrameBuffer(bytearray((i % 251 for i in range(w * h * 2))), w, h, 1)
        display = Display()
        restore = device.MarkerRestore(display, base, Framebuf)
        buffer = restore.buffer
        for x, y in ((5, 5), (20, 40), (149, 202)):
            restore.restore(x, y)
            expected = b"".join(
                base.buffer[((row * w + x - 5) * 2) : ((row * w + x + 6) * 2)]
                for row in range(y - 5, y + 6)
            )
            self.assertEqual(
                display.last,
                (expected, device.MAP_X + x - 5, device.MAP_Y + y - 5, 11, 11),
            )
            self.assertIs(restore.buffer, buffer)
            self.assertEqual(len(buffer), 242)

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
