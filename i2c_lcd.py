import time

LCD_CLR = 0x01
LCD_HOME = 0x02
LCD_ENTRY_MODE = 0x04
LCD_DISPLAY_CTRL = 0x08
LCD_FUNCTION = 0x20
LCD_SET_DDRAM = 0x80

LCD_ENTRY_LEFT = 0x02
LCD_ENTRY_SHIFT_DEC = 0x00

LCD_DISPLAY_ON = 0x04
LCD_CURSOR_OFF = 0x00
LCD_BLINK_OFF = 0x00

LCD_4BIT_MODE = 0x00
LCD_2LINE = 0x08
LCD_5x8DOTS = 0x00

ENABLE = 0x04
RS = 0x01
BACKLIGHT = 0x08


class I2cLcd:
    def __init__(self, i2c, addr, rows=2, cols=16):
        self.i2c = i2c
        self.addr = addr
        self.rows = rows
        self.cols = cols
        self.backlight = BACKLIGHT

        time.sleep_ms(50)

        # HD44780 init sequence for 4-bit mode over PCF8574
        self._write4(0x30)
        time.sleep_ms(5)
        self._write4(0x30)
        time.sleep_ms(1)
        self._write4(0x30)
        time.sleep_ms(1)
        self._write4(0x20)
        time.sleep_ms(1)

        self.command(LCD_FUNCTION | LCD_4BIT_MODE | LCD_2LINE | LCD_5x8DOTS)
        self.command(LCD_DISPLAY_CTRL | LCD_DISPLAY_ON | LCD_CURSOR_OFF | LCD_BLINK_OFF)
        self.clear()
        self.command(LCD_ENTRY_MODE | LCD_ENTRY_LEFT | LCD_ENTRY_SHIFT_DEC)
        self.home()

    def _expander_write(self, data):
        self.i2c.writeto(self.addr, bytes([data | self.backlight]))

    def _pulse_enable(self, data):
        self._expander_write(data | ENABLE)
        time.sleep_us(1)
        self._expander_write(data & ~ENABLE)
        time.sleep_us(50)

    def _write4(self, nibble):
        self._expander_write(nibble)
        self._pulse_enable(nibble)

    def _send(self, value, mode=0):
        high = (value & 0xF0) | mode
        low = ((value << 4) & 0xF0) | mode
        self._write4(high)
        self._write4(low)

    def command(self, cmd):
        self._send(cmd, 0)

    def write_char(self, ch):
        self._send(ord(ch), RS)

    def write_string(self, text):
        for ch in text:
            self.write_char(ch)

    def clear(self):
        self.command(LCD_CLR)
        time.sleep_ms(2)

    def home(self):
        self.command(LCD_HOME)
        time.sleep_ms(2)

    def move_to(self, col, row):
        row_offsets = [0x00, 0x40, 0x14, 0x54]
        self.command(LCD_SET_DDRAM | (col + row_offsets[row]))

    def write_line(self, row, text):
        text = text[:self.cols].ljust(self.cols)
        self.move_to(0, row)
        self.write_string(text)