from machine import UART, Pin, I2C, disable_irq, enable_irq
from micropyGPS import MicropyGPS
from i2c_lcd import I2cLcd
import time

# =========================================================
# Settings - Fig Pi pin mapping
# =========================================================

STD_OFFSET = -6
I2C_FREQ = 400000
GPS_BAUD = 9600
LCD_CANDIDATE_ADDRS = [0x27, 0x3F]

# Fig Pi: Stemma_i2c0
I2C_BUS = 0
I2C_SDA_PIN = 16
I2C_SCL_PIN = 17

# Fig Pi: UART on GPIO24/25
GPS_UART_BUS = 1
GPS_TX_PIN = 24
GPS_RX_PIN = 25

# Fig Pi: spare GPIO for PPS
PPS_PIN = 22

LCD_ROWS = 2
LCD_COLS = 16

DISPLAY_REFRESH_MS = 10

# If displayed time is exactly one second ahead, change to False
PPS_MATCHES_NEXT_SECOND = True

# =========================================================
# Global state
# =========================================================

gps = None
gps_uart = None
lcd = None

had_fix = False
last_seen_hms = None

# PPS / UTC alignment state
last_pps_us = None
pps_count = 0
base_second_total_ms = None
pps_locked = False
pending_second_ms = None

# =========================================================
# Utility functions
# =========================================================

def hms_to_total_ms(hour, minute, second):
    return (((hour * 60) + minute) * 60 + second) * 1000


def total_ms_to_hmsms(total_ms, ms):
    total_ms %= 86400000
    hour = total_ms // 3600000
    total_ms %= 3600000
    minute = total_ms // 60000
    total_ms %= 60000
    second = total_ms // 1000
    return hour, minute, second, ms


def gps_to_local_hms(gps_obj):
    hour, minute, second = gps_obj.timestamp
    hour = (int(hour) + STD_OFFSET) % 24
    minute = int(minute)
    second = int(second)
    return hour, minute, second


def get_lcd_address(i2c):
    found = i2c.scan()

    for addr in LCD_CANDIDATE_ADDRS:
        if addr in found:
            return addr

    if found:
        return found[0]

    raise RuntimeError("No I2C LCD found")


# =========================================================
# PPS interrupt
# =========================================================

def pps_irq(pin):
    global last_pps_us, pps_count, base_second_total_ms
    global pps_locked, pending_second_ms

    now_us = time.ticks_us()
    last_pps_us = now_us
    pps_count += 1

    if pending_second_ms is not None:
        base_second_total_ms = pending_second_ms
        pending_second_ms = None
        pps_locked = True
    elif pps_locked and base_second_total_ms is not None:
        base_second_total_ms = (base_second_total_ms + 1000) % 86400000


# =========================================================
# GPS helpers
# =========================================================

def read_gps_stream():
    if gps_uart.any():
        raw = gps_uart.read()
        if raw:
            for byte in raw:
                try:
                    gps.update(chr(byte))
                except Exception:
                    pass


def arm_next_pps_from_gps():
    global last_seen_hms, pending_second_ms

    if gps.fix_type != 3:
        return

    hour, minute, second = gps_to_local_hms(gps)
    current_hms = (hour, minute, second)

    if current_hms == last_seen_hms:
        return

    last_seen_hms = current_hms

    second_ms = hms_to_total_ms(hour, minute, second)
    if PPS_MATCHES_NEXT_SECOND:
        second_ms = (second_ms + 1000) % 86400000

    irq_state = disable_irq()
    pending_second_ms = second_ms
    enable_irq(irq_state)


def get_display_time():
    irq_state = disable_irq()
    local_base_ms = base_second_total_ms
    local_pps_us = last_pps_us
    local_locked = pps_locked
    enable_irq(irq_state)

    if local_base_ms is None or local_pps_us is None or not local_locked:
        return None

    elapsed_us = time.ticks_diff(time.ticks_us(), local_pps_us)

    if elapsed_us < 0:
        elapsed_us = 0
    if elapsed_us > 999999:
        elapsed_us = 999999

    ms = elapsed_us // 1000
    return total_ms_to_hmsms(local_base_ms, ms)


# =========================================================
# LCD helpers
# =========================================================

def show_waiting(status="Waiting for GPS "):
    lcd.write_line(0, "--:--:--:---")
    lcd.write_line(1, status)


def show_time():
    t = get_display_time()
    if t is None:
        show_waiting("Waiting PPS/GPS ")
        return

    hour, minute, second, ms = t
    line1 = "{:02d}:{:02d}:{:02d}:{:03d}".format(hour, minute, second, ms)

    if had_fix and pps_locked:
        line2 = "GPS+PPS LOCKED"
    elif had_fix:
        line2 = "GPS LOCK NO PPS"
    else:
        line2 = "HOLDOVER"

    lcd.write_line(0, line1)
    lcd.write_line(1, line2)


# =========================================================
# Hardware init - Fig Pi
# =========================================================

i2c = I2C(
    I2C_BUS,
    sda=Pin(I2C_SDA_PIN),
    scl=Pin(I2C_SCL_PIN),
    freq=I2C_FREQ
)

lcd_addr = get_lcd_address(i2c)
lcd = I2cLcd(i2c, lcd_addr, rows=LCD_ROWS, cols=LCD_COLS)

gps_uart = UART(
    GPS_UART_BUS,
    baudrate=GPS_BAUD,
    tx=Pin(GPS_TX_PIN),
    rx=Pin(GPS_RX_PIN)
)

gps = MicropyGPS(location_formatting="dd")

pps_pin = Pin(PPS_PIN, Pin.IN, Pin.PULL_DOWN)
pps_pin.irq(trigger=Pin.IRQ_RISING, handler=pps_irq)

# =========================================================
# Startup
# =========================================================

lcd.clear()
show_waiting()
print("Starting on Fig Pi. Waiting for 3D GPS fix and PPS lock...")

while True:
    read_gps_stream()

    if gps.fix_type == 3:
        had_fix = True
        arm_next_pps_from_gps()

        irq_state = disable_irq()
        locked = pps_locked
        enable_irq(irq_state)

        if locked:
            print("Initial GPS + PPS lock acquired.")
            break

        lcd.write_line(0, "--:--:--:---")
        lcd.write_line(1, "GPS OK WAIT PPS")
    else:
        had_fix = False
        show_waiting()

    time.sleep_ms(50)

# =========================================================
# Main loop
# =========================================================

while True:
    read_gps_stream()

    if gps.fix_type == 3:
        if not had_fix:
            print("SUCCESS: 3D fix regained.")
        had_fix = True
        arm_next_pps_from_gps()
    else:
        if had_fix:
            print("ALERT: 3D fix lost. Using PPS holdover.")
        had_fix = False

    show_time()
    time.sleep_ms(DISPLAY_REFRESH_MS)