
from machine import Pin, I2C
from htu21 import HTU21
from machine import Pin, I2C
import ssd1306
import time


sensor = HTU21(I2C(
    0,
    scl=Pin(19),
    sda=Pin(21),
    freq=400000
))
sensor.reset()


# OLED 128x32
oled = ssd1306.SSD1306_I2C(128, 32, I2C(0, scl=Pin(17), sda=Pin(16), freq=400000))
oled.fill(0)
oled.show()

while True:
    try:
        t, h = sensor.read()
        # t,h = 55, 66
        
    
        oled.fill(0)
    
        oled.text("HTU21 Sensor", 0, 0)
        oled.text("T: {:.1f} C".format(t), 0, 12)
        oled.text("H: {:.1f} %".format(h), 0, 22)
    
        oled.show()
    except Exception as e:
        print(e)

    time.sleep(2)