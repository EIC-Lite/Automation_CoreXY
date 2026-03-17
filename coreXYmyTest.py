import machine
import time
from math import cos, sin, pi
from machine import Pin, PWM, ADC

# ──────────────────────────────────────────────
# RGB LED (PWM)
# ──────────────────────────────────────────────
red   = PWM(Pin(2),  freq=1000)
green = PWM(Pin(3),  freq=1000)
blue  = PWM(Pin(4),  freq=1000)

def set_led(r, g, b):
    red.duty_u16(r)
    green.duty_u16(g)
    blue.duty_u16(b)

def led_off():
    set_led(0, 0, 0)

# ──────────────────────────────────────────────
# Potentiometer (ADC)
# ──────────────────────────────────────────────
pot = ADC(Pin(28))

def read_speed():
    """Map pot (0–65535) → speed 20–400 mm/s."""
    raw = pot.read_u16()
    return 20 + int(raw / 65535 * 380)

def pot_brightness():
    """Return raw pot reading as 16-bit PWM brightness."""
    return pot.read_u16()

# ──────────────────────────────────────────────
# Buttons
# ──────────────────────────────────────────────
button1 = Pin(0, Pin.IN, Pin.PULL_UP)   # Toggle CW / CCW
button2 = Pin(1, Pin.IN, Pin.PULL_UP)   # Trigger re-home

def debounce_press(btn, delay_ms=80):
    """Return True on a clean active-low button press."""
    if btn.value() == 0:
        time.sleep_ms(delay_ms)
        if btn.value() == 0:
            while btn.value() == 0:
                time.sleep_ms(10)
            return True
    return False

# ──────────────────────────────────────────────
# Stepper / CoreXY pins
# ──────────────────────────────────────────────
nEN0  = machine.Pin(9,  machine.Pin.OUT)
nEN1  = machine.Pin(12, machine.Pin.OUT)
STEP0 = machine.Pin(7,  machine.Pin.OUT)
STEP1 = machine.Pin(10, machine.Pin.OUT)
DIR0  = machine.Pin(8,  machine.Pin.OUT)
DIR1  = machine.Pin(11, machine.Pin.OUT)

LX = machine.Pin(5, machine.Pin.IN, machine.Pin.PULL_UP)
LY = machine.Pin(6, machine.Pin.IN, machine.Pin.PULL_UP)

def enableAll():  nEN0.value(0); nEN1.value(0)
def disableAll(): nEN0.value(1); nEN1.value(1)

# ──────────────────────────────────────────────
# Motion constants
# ──────────────────────────────────────────────
MICROSTEPPING  = 16
MOTOR_STEPS    = 200
PULLEY_TEETH   = 60
GT2_PITCH      = 2.0
MM_PER_REV     = PULLEY_TEETH * GT2_PITCH
PULSES_PER_REV = MOTOR_STEPS  * MICROSTEPPING
MM_PER_PULSE   = MM_PER_REV   / PULSES_PER_REV

DEFAULT_SPEED_MM = 200
HOMING_SPEED_MM  = 100
M0Inv = 1
M1Inv = 1

# ──────────────────────────────────────────────
# Low-level step helper
# ──────────────────────────────────────────────
def step_motor(dx, dy, speed_mm=DEFAULT_SPEED_MM, monitorLX=False, monitorLY=False):
    pulses_x = dx / MM_PER_PULSE
    pulses_y = dy / MM_PER_PULSE
    motor_A  = pulses_x - pulses_y
    motor_B  = pulses_x + pulses_y
    dir_A = (1 - M0Inv) if motor_A >= 0 else M0Inv
    dir_B = (1 - M1Inv) if motor_B >= 0 else M1Inv
    pulses_A = int(abs(motor_A))
    pulses_B = int(abs(motor_B))
    delay = int(1_000_000 / (speed_mm / MM_PER_PULSE) / 2)
    DIR0.value(dir_A)
    DIR1.value(dir_B)
    for i in range(max(pulses_A, pulses_B)):
        if monitorLX and LX.value() == 1: return
        if monitorLY and LY.value() == 1: return
        if i < pulses_A: STEP0.value(1)
        if i < pulses_B: STEP1.value(1)
        time.sleep_us(delay)
        STEP0.value(0); STEP1.value(0)
        time.sleep_us(delay)

# ──────────────────────────────────────────────
# Homing  → RED LED
# Centering → BLUE LED
# ──────────────────────────────────────────────
def home():
    print("Homing Y...")
    set_led(pot_brightness(), 0, 0)           # RED
    step_motor(0, -1000, speed_mm=HOMING_SPEED_MM, monitorLY=True)

    print("Homing X...")
    set_led(pot_brightness(), 0, 0)           # RED
    step_motor(-1000, 0, speed_mm=HOMING_SPEED_MM, monitorLX=True)
    print("Homing complete.")

    print("Moving to initial position...")
    set_led(0, 0, pot_brightness())           # BLUE
    step_motor(250, 0)
    set_led(0, 0, pot_brightness())
    step_motor(0, 250)
    print("Ready.")

# ──────────────────────────────────────────────
# Circle drawing  → GREEN LED (brightness = speed)
# Returns: "done" | "home" | "toggle"
# ──────────────────────────────────────────────
def draw_circle_interactive(radius_mm, segments=720, direction="CCW"):
    # Track angle continuously (not discrete index)
    angle_step = 2 * pi / segments
    current_angle = 0
    
    x0, y0 = radius_mm * cos(current_angle), radius_mm * sin(current_angle)
    
    iterations = 0
    while iterations < segments or iterations > -segments:
        speed = read_speed()
        set_led(0, pot_brightness(), 0)       # GREEN

        # Update angle based on direction
        if direction == "CCW":
            current_angle += angle_step
            iterations -= 1
        else:  # CW
            current_angle -= angle_step
            iterations += 1
        
        x1, y1 = radius_mm * cos(current_angle), radius_mm * sin(current_angle)

        dx, dy = x1 - x0, y1 - y0
        step_motor(dx, dy, speed_mm=speed)

        # Save current point for next iteration
        x0, y0 = x1, y1

        if debounce_press(button2):
            print("Re-home requested.")
            return "home"
        if debounce_press(button1):
            print("Direction toggled.")
            if direction == "CW":
                direction = "CCW"
            else:
                direction = "CW"
        print(f"Iteration {iterations+1}/{segments}, Speed: {speed} mm/s, Direction: {direction}")
        

# ──────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────
enableAll()
direction = "CW"
homed     = False

try:
    while True:
        if not homed:
            home()
            homed = True

        result = draw_circle_interactive(100, segments=3600, direction=direction)

        if result == "home":
            homed = False

finally:
    disableAll()
    led_off()
    print("Stopped.")