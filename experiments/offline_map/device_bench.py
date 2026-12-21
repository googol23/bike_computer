"""Standalone MicroPython benchmark. Run with mpremote; do not install as main.py.

Uses existing device config/display driver. No network, GPX parsing or map
projection on the device. Read-only data; no writes to saved rides.
"""
import gc
import os
import struct
import time

# Local test settings. Keep these identical between power measurements.
PACK_PATH = "/sd/offline_map.omap"
SD_BAUD = 1320000  # match repository SD driver's initial operating speed
BACKLIGHT = 65
MODES = ("idle", "full", "cached")
LOG_EVERY = 10   # 0 = summary only (recommended for power runs)
MAP_X, MAP_Y = 5, 174
RADIUS = 5
HEADER = "<4sHHHHIIII"
SAMPLE = "<IHH"
HEADER_SIZE = struct.calcsize(HEADER)
BLOCK = 512
SAMPLE_SIZE = struct.calcsize(SAMPLE)


def memory(label):
    import micropython
    gc.collect()
    print("MEM", label, "free", gc.mem_free(), "allocated", gc.mem_alloc())
    micropython.mem_info()
    try:
        import esp32
        print("IDF_HEAP", label, esp32.idf_heap_info(esp32.HEAP_DATA))
    except (ImportError, AttributeError, OSError):
        pass


def tasks(label):
    try:
        import esp32
        print("TASKS", label, esp32.idf_task_info())
    except (ImportError, AttributeError, OSError, RuntimeError, NotImplementedError):
        print("TASKS", label, "runtime stats unavailable")


def restore_marker(display, base, w, x, y):
    """Restore only the old marker rectangle from the immutable RGB565 frame."""
    x0, y0 = x-RADIUS, y-RADIUS
    side = RADIUS*2+1
    stride = display.w*2
    src = (y0*w+x0)*2
    dst = ((MAP_Y+y0)*display.w+MAP_X+x0)*2
    out = display._buffer_view
    n = side*2
    for _ in range(side):
        out[dst:dst+n] = base[src:src+n]
        src += w*2
        dst += stride
    display._mark_dirty(MAP_X+x0, MAP_Y+y0, side, side)


class MarkerRestore:
    """Reuse a tiny framebuffer; clip/copy in C without per-row view slices."""

    def __init__(self, display, base_fb, framebuf):
        self.display = display
        self.base_fb = base_fb
        self.side = RADIUS*2+1
        self.buffer = bytearray(self.side*self.side*2)
        self.fb = framebuf.FrameBuffer(self.buffer, self.side, self.side, framebuf.RGB565)

    def restore(self, x, y):
        x0, y0 = x-RADIUS, y-RADIUS
        self.fb.blit(self.base_fb, -x0, -y0)
        self.display.blit(self.fb, MAP_X+x0, MAP_Y+y0, self.side, self.side)


def marker(display, x, y):
    display.fill_rect(MAP_X+x-RADIUS, MAP_Y+y-RADIUS, 11, 11, 0xffff)
    display.fill_rect(MAP_X+x-3, MAP_Y+y-3, 7, 7, 0xf800)


def read_exact(file, buf):
    if file.readinto(buf) != len(buf):
        raise ValueError("Short read / truncated map pack")


def main():
    from machine import Pin, SPI, freq
    try:
        import vfs
    except ImportError:
        vfs = os
    import framebuf
    import config
    from st7796_psram import ST7796DisplayPSRAM

    print("CPU_FREQ_HZ", freq())
    memory("before_display")
    # Same chip-select wiring as the production firmware. No concurrent
    # touch, display or SD access in this isolated benchmark.
    for number, value in ((config.DISPLAY_PIN_LED,0), (config.DISPLAY_PIN_RST,1),
                          (config.DISPLAY_PIN_CS,1), (config.TOUCH_PIN_CS,1),
                          (config.SD_PIN_CS,1)):
        try:
            Pin(number, Pin.OUT, value=value, hold=False)
        except TypeError:
            Pin(number, Pin.OUT, value=value)
    spi = SPI(config.SPI_BUS_ID, baudrate=config.SPI_BAUDRATE,
              polarity=config.SPI_POLAROTY, phase=config.SPI_PHASE,
              sck=Pin(config.SPI_BUS_SCK), mosi=Pin(config.SPI_BUS_MOSI),
              miso=Pin(config.SPI_BUS_MISO))
    display = ST7796DisplayPSRAM(320,480,spi)
    display.set_backlight(BACKLIGHT)
    display.clear(0)
    display.flush()
    memory("after_display")
    use_sd = PACK_PATH.startswith("/sd/")
    mounted = False

    def sd_bus():
        if use_sd:
            spi.init(baudrate=SD_BAUD, polarity=0, phase=0)

    try:
        if use_sd:
            from _offline_map_sdcard import SDCard
            sd = SDCard(spi, Pin(config.SD_PIN_CS, Pin.OUT, value=1))
            sd_bus()
            vfs.mount(sd, "/sd", readonly=True)
            mounted = True

        sd_bus()
        with open(PACK_PATH, "rb") as file:
            header = file.read(HEADER_SIZE)
            if len(header) != HEADER_SIZE:
                raise ValueError("Short map pack header")
            magic, version, w, h, zoom, period, frames, count, anchor = struct.unpack(HEADER, header)
            if (magic != b"OMAP" or version != 1 or w not in (155,310)
                    or h != 208 or not frames or count < 2 or not period
                    or frames > count or count > 100000):
                raise ValueError("Unsupported or invalid map pack")
            frame_bytes = w*h*2
            stride = ((frame_bytes+BLOCK-1)//BLOCK)*BLOCK
            table_offset = BLOCK+frames*stride
            if os.stat(PACK_PATH)[6] != table_offset+count*SAMPLE_SIZE:
                raise ValueError("Unexpected map pack size")
            base = bytearray(stride)
            base_fb = framebuf.FrameBuffer(base, w, h, framebuf.RGB565)
            restorer = MarkerRestore(display, base_fb, framebuf)
            samples = bytearray(count*SAMPLE_SIZE)
            file.seek(table_offset)
            read_exact(file, samples)
            previous = -1
            for i in range(count):
                frame,x,y = struct.unpack_from(SAMPLE, samples, i*SAMPLE_SIZE)
                if (not previous <= frame < frames or not RADIUS <= x < w-RADIUS
                        or not RADIUS <= y < h-RADIUS):
                    raise ValueError("Invalid sample coordinates or frame index")
                previous = frame
            print("PACK", w,h,"zoom",zoom,"period_ms",period,"frames",frames,
                  "samples",count,"anchor_m",anchor,"map_buffer_bytes",stride,
                  "sample_bytes",len(samples),"sd",use_sd,"sd_baud",SD_BAUD,"brightness",BACKLIGHT)
            display.text(5,455,310,8,"Map: OpenStreetMap contributors",0xffff,font_size=8)
            display.flush()
            memory("after_map_buffers")

            def load_frame(frame):
                sd_bus()  # LCD flush leaves the shared SPI bus at 40 MHz.
                file.seek(BLOCK+frame*stride)
                read_exact(file,base)

            for mode in MODES:
                if mode not in ("idle","full","cached"):
                    raise ValueError("Unknown benchmark mode "+mode)
                frame,x,y = struct.unpack_from(SAMPLE,samples,0)
                load_frame(frame)
                display.blit(base_fb,MAP_X,MAP_Y,w,h)
                marker(display,x,y)
                display.flush()
                current,old_x,old_y = frame,x,y
                memory("before_"+mode)
                tasks("before_"+mode)
                print("START",mode)
                sum_read=sum_draw=sum_flush=sum_busy=sum_bytes=0
                max_busy=max_read=max_draw=max_flush=misses=loads=refreshes=0
                low_free=gc.mem_free()
                elapsed=0
                period_us=period*1000
                deadline=time.ticks_us()
                for i in range(count):
                    begin=time.ticks_us()
                    read_us=draw_us=flush_us=sent=0
                    if mode != "idle":
                        frame,x,y = struct.unpack_from(SAMPLE,samples,i*SAMPLE_SIZE)
                        changed = frame != current
                        if changed:
                            t=time.ticks_us()
                            load_frame(frame)
                            read_us=time.ticks_diff(time.ticks_us(),t)
                            loads+=1
                        t=time.ticks_us()
                        if changed or mode=="full":
                            display.blit(base_fb,MAP_X,MAP_Y,w,h)
                            marker(display,x,y)
                        elif x!=old_x or y!=old_y:
                            restorer.restore(old_x,old_y)
                            marker(display,x,y)
                        current,old_x,old_y=frame,x,y
                        draw_us=time.ticks_diff(time.ticks_us(),t)
                        t=time.ticks_us()
                        display.flush()
                        flush_us=time.ticks_diff(time.ticks_us(),t)
                        sent=display.last_flush_bytes
                        if sent:
                            refreshes+=1
                    busy=time.ticks_diff(time.ticks_us(),begin)
                    free=gc.mem_free()
                    low_free=min(low_free,free)
                    sum_read+=read_us
                    sum_draw+=draw_us
                    sum_flush+=flush_us
                    sum_busy+=busy
                    sum_bytes+=sent
                    max_busy=max(max_busy,busy)
                    max_read=max(max_read,read_us)
                    max_draw=max(max_draw,draw_us)
                    max_flush=max(max_flush,flush_us)
                    if LOG_EVERY and i%LOG_EVERY==0:
                        print("SAMPLE",mode,i,read_us,draw_us,flush_us,busy,sent,free)
                    deadline=time.ticks_add(deadline,period_us)
                    remaining=time.ticks_diff(deadline,time.ticks_us())
                    if remaining<0:
                        misses+=1
                        deadline=time.ticks_us()  # no burst catch-up
                    elif remaining>=1000:
                        time.sleep_ms(remaining//1000)
                    remaining=time.ticks_diff(deadline,time.ticks_us())
                    if remaining>0:
                        time.sleep_us(remaining)
                    # Accumulate short intervals, even when ticks_us wraps.
                    elapsed+=time.ticks_diff(time.ticks_us(),begin)
                tasks("after_"+mode)
                print("SUMMARY",mode,"samples",count,"elapsed_us",elapsed,
                      "active_us",sum_busy,"active_pct_wall_proxy",100*sum_busy/max(1,elapsed),
                      "map_loads",loads,"read_us",sum_read,"draw_us",sum_draw,
                      "flush_us",sum_flush,"spi_pixel_bytes",sum_bytes,
                      "max_active_us",max_busy,"max_read_us",max_read,
                      "max_draw_us",max_draw,"max_flush_us",max_flush,
                      "deadline_misses",misses,"min_sampled_gc_free",low_free,
                      "update_hz",count*1000000/max(1,elapsed),
                      "lcd_refreshes",refreshes,
                      "lcd_refresh_hz",refreshes*1000000/max(1,elapsed))
                memory("after_"+mode)
                sd_bus()
        print("DONE - reset device to return to production firmware")
    finally:
        if mounted:
            sd_bus()
            vfs.umount("/sd")
        display.set_backlight(0)


if __name__ == "__main__":
    main()
