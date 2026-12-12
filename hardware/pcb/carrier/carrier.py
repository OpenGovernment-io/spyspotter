"""
Spy Spotter Pro/Sweep carrier board: the design as data (docs/CARRIER_BOARD.md).

  python hardware/pcb/carrier/carrier.py --check      # electrical rules + floorplan, both tiers
  python hardware/pcb/carrier/carrier.py              # check, then write bom.csv, nets.csv, floorplan.png
  python hardware/pcb/carrier/carrier.py --nets       # print every net and the pins on it

This is NOT a KiCad project and nothing here has been built. It is the schematic written down as a netlist,
so the pin plan can be checked against the firmware before anyone draws it, plus a floorplan that shows the
parts fit the outline with nominal sizes. Draw the KiCad schematic from this file, then check KiCad's
netlist against nets.csv.

Two boards on one panel: "main" (on the shelf) and "face" (under the lid), joined by a 24-way cable.
`fit` says where a part is populated:
  all    both tiers            sweep  Sweep only            opt  footprint only (future add-on)
Jumpers are solder jumpers; BUILDS gives their state per tier.

Hard rule 1 (receive-only): the CC1101's GDO pins stay unconnected and the board has no PA, antenna switch
or any other transmit path. check() fails if that changes.
"""
import argparse, csv, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent

PARTS = []


def part(ref, board, what, value="", fit="all", pkg="", lv=False, hv_ok=(), inp=(), default="open", **pins):
    """lv: a 3.3 V part (no pin may sit on a net above 3.3 V except hv_ok). inp: inputs that must not float."""
    PARTS.append(dict(ref=ref, board=board, what=what, value=value, fit=fit, pkg=pkg, lv=lv, default=default,
                      hv_ok=set(hv_ok), inp=set(inp), pins={k.replace("_", "", 1) if k[0] == "_" else k: v
                                                            for k, v in pins.items()}))


def two(ref, board, what, value, a, b, fit="all", pkg="0603"):
    part(ref, board, what, value, fit, pkg, _1=a, _2=b)


_cap = [0]


def cap(board, value, net, fit="all", pkg="0603"):
    _cap[0] += 1
    two(f"C{_cap[0]}", board, "capacitor", value, net, "GND", fit, pkg)


# ===================================================================== main board
XIAO_HV = ("5V", "BAT+")
part("U1", "main", "XIAO ESP32-C5 (scanner), castellated + bottom BAT pads", pkg="XIAO SMD", lv=True,
     hv_ok=XIAO_HV, inp=("D2", "D3"),               # D2/D3 are strapping pins: must be held
     **{"5V": "VBUS_C5", "GND": "GND", "3V3": "3V3_C5", "BAT+": "VBAT", "BAT-": "GND",
        "D0": "LINK_C5TX", "D1": "LINK_C5RX", "D2": "C5_D2", "D3": "SD_CS", "D4": "SDA_C5", "D5": "SCL_C5",
        "D6": "GPS_C5TX", "D7": "GPS_C5RX", "D8": "SCK", "D9": "MISO", "D10": "MOSI"})
part("U2", "main", "XIAO ESP32-C3 (bridge), castellated + bottom BAT pads", pkg="XIAO SMD", lv=True,
     hv_ok=XIAO_HV, inp=("D8", "D9"),               # C3 strapping pins
     **{"5V": None, "GND": "GND", "3V3": "3V3_C3", "BAT+": "VBAT", "BAT-": "GND",
        "D0": "C3_D0", "D1": "I2S_BCLK", "D2": "I2S_WS", "D3": "AMP_DIN", "D4": "SDA_C3", "D5": "SCL_C3",
        "D6": "LINK_C3TX", "D7": "LINK_C3RX", "D8": "RF_EN", "D9": "MODE_BTN", "D10": "C3_D10"})

# UART link, 1 k in series so a board on USB can't back-power the other through its pin
two("R1", "main", "resistor", "1k", "LINK_C5TX", "LINK_C3RX")
two("R2", "main", "resistor", "1k", "LINK_C3TX", "LINK_C5RX")
part("TP1", "main", "link tap pads (listen with a USB-serial adapter)", fit="opt", pkg="1x3 2.54",
     _1="GND", _2="LINK_C5TX", _3="LINK_C3TX")

# pull-ups: strapping pins and chip selects
two("R3", "main", "resistor", "10k", "C5_D2", "3V3_C5")
two("R4", "main", "resistor", "10k", "SD_CS", "3V3_C5")
two("R5", "main", "resistor", "10k", "RF_EN", "3V3_C3")
two("R6", "main", "resistor", "10k", "MODE_BTN", "3V3_C3")
# I2C pull-ups. The OLED module has its own; these make the scanner bus work without it.
two("R7", "main", "resistor", "10k", "SDA_C5", "3V3_C5")
two("R8", "main", "resistor", "10k", "SCL_C5", "3V3_C5")
two("R9", "main", "resistor", "4.7k", "SDA_C3", "3V3_C3")
two("R10", "main", "resistor", "4.7k", "SCL_C3", "3V3_C3")

# power in: battery -> reverse-polarity FET -> slide switch -> VBAT
part("J1", "main", "battery connector (JST-PH polarity is NOT standard: check the cell)", pkg="JST-PH 2",
     _1="BAT_RAW", _2="GND")
part("Q3", "main", "P-MOSFET, reverse-battery protection", "AO3401A class", pkg="SOT-23",
     D="BAT_RAW", S="BAT_PROT", G="GND")
part("SW1", "main", "slide switch, right-angle, at the -Y edge", pkg="SPDT", _1=None, _2="BAT_PROT", _3="VBAT")
cap("main", "22u", "VBAT", pkg="0805")
part("J15", "main", "5 V charge-in pads (dock contacts or a Qi receiver)", fit="opt", pkg="2 pads",
     _1="CHG_IN", _2="GND")
part("D2", "main", "Schottky diode, charge-in to the C5's 5 V pin", "SS14 class", fit="opt", pkg="SOD-123",
     A="CHG_IN", K="VBUS_C5")

# microSD on the scanner's SPI bus
part("J2", "main", "microSD socket, push-push, at the -X edge", pkg="microSD", lv=True,
     CS="SD_CS", DI="MOSI", VDD="3V3_C5", CLK="SCK", VSS="GND", DO="SD_DO", DAT1=None, DAT2=None, CD=None,
     SHELL="GND")
cap("main", "10u", "3V3_C5", pkg="0805")
cap("main", "100n", "3V3_C5")
two("R11", "main", "0 ohm link: SD data out straight to MISO (remove if U9 is fitted)", "0", "SD_DO", "MISO")
part("U9", "main", "tri-state buffer: frees MISO when the SD card is deselected", "74LVC1G125", fit="opt",
     pkg="SOT-23-5", lv=True, inp=("OE", "A"), OE="SD_CS", A="SD_DO", Y="MISO", VCC="3V3_C5", GND="GND")

# SPI module slot: the CC1101 on a Sweep. GDO pins are never connected (receive-only, hard rule 1).
part("J4", "main", "SPI module slot (CC1101, RX only). CONFIRM the module's pin order", fit="sweep",
     pkg="2x4 2.54", lv=True,
     _1="GND", _2="3V3_C5", _3=None, _4="C5_D2", _5="SCK", _6="MOSI", _7="MISO", _8=None)
RX_ONLY_NC = {"J4": ("3", "8")}          # GDO0, GDO2
cap("main", "10u", "3V3_C5", fit="sweep", pkg="0805")

# I2C expansion: one Qwiic / STEMMA QT socket per bus on the main board
part("QW1", "main", "Qwiic socket, scanner bus", pkg="JST-SH 4", lv=True,
     _1="GND", _2="3V3_C5", _3="SDA_C5", _4="SCL_C5")
part("QW2", "main", "Qwiic socket, bridge bus", pkg="JST-SH 4", lv=True,
     _1="GND", _2="3V3_C3", _3="SDA_C3", _4="SCL_C3")

# planned add-ons with their own footprints (docs/HARDWARE_UPGRADES.md)
part("U3", "main", "accelerometer (polled, no interrupt pin)", "LIS3DH", fit="opt", pkg="LGA-16", lv=True,
     inp=("CS", "SA0"), VDD="3V3_C5", VDDIO="3V3_C5", GND="GND", SDA="SDA_C5", SCL="SCL_C5", CS="3V3_C5",
     SA0="3V3_C5", INT1=None, INT2=None)
cap("main", "100n", "3V3_C5", fit="opt")
part("U4", "main", "real-time clock, kept running from the cell with the switch off", "RV-3028-C7 class",
     fit="opt", pkg="SON-8", lv=True, hv_ok=("VBACKUP",), inp=("EVI",),
     VDD="3V3_C5", VBACKUP="RTC_BKP", SDA="SDA_C5", SCL="SCL_C5", GND="GND", INT=None, CLKOUT=None, EVI="GND")
two("R12", "main", "resistor", "1k", "BAT_PROT", "RTC_BKP", fit="opt")
part("U5", "main", "I2C GPIO expander: 8 extra slow pins for the bridge", "PCA9534 class", fit="opt",
     pkg="TSSOP-16", lv=True, inp=("A0", "A1", "A2"),
     VCC="3V3_C3", GND="GND", SDA="SDA_C3", SCL="SCL_C3", A0="GND", A1="GND", A2="GND", INT=None,
     P0="EXP0", P1="AUX1", P2="AUX2", P3="EXP3", P4="EXP4", P5="EXP5", P6="EXP6", P7="EXP7")
cap("main", "100n", "3V3_C3", fit="opt")
part("J8", "main", "add-on header", fit="opt", pkg="2x6 1.27",
     _1="VBAT", _2="GND", _3="3V3_C3", _4="RF_5V", _5="SDA_C3", _6="SCL_C3",
     _7="EXP3", _8="EXP4", _9="EXP5", _10="EXP6", _11="EXP7", _12="GND")

# solder jumpers
part("JP1", "main", "LED data source: 1-2 = bridge D0 (Sweep), 2-3 = scanner D2 (Pro today)", pkg="jumper3",
     _1="C3_D0", _2="LED_SRC", _3="C5_D2")
two("R14", "main", "resistor", "330", "LED_SRC", "LED_DATA")
part("JP2", "main", "bridge D10: 1-2 = microphone (Sweep), 2-3 = vibration motor (Pro)", pkg="jumper3",
     _1="MIC_SD", _2="C3_D10", _3="VIB_DRV")

# vibration motor driver (firmware 0.6.0 has `vibrate`; a Sweep needs U5 for it)
two("R13", "main", "0 ohm link: expander P0 drives the motor", "0", "EXP0", "VIB_DRV", fit="opt")
part("Q4", "main", "N-MOSFET, motor driver", "2N7002", fit="opt", pkg="SOT-23", G="VIB_DRV", S="GND", D="MOTOR_N")
two("R15", "main", "resistor", "100k", "VIB_DRV", "GND", fit="opt")
part("D4", "main", "flyback diode", "1N4148W", fit="opt", pkg="SOD-123", A="MOTOR_N", K="VBAT")
part("M1", "main", "coin vibration motor pads", fit="opt", pkg="2 pads", _1="VBAT", _2="MOTOR_N")

# audio amplifier (on the main board: its peak current stays off the face cable)
part("U6", "main", "I2S class-D amplifier", "MAX98357A", pkg="QFN-16", inp=("DIN", "BCLK", "LRCLK", "SD_MODE"),
     VDD="VBAT", GND="GND", DIN="AMP_DIN", BCLK="I2S_BCLK", LRCLK="I2S_WS", GAIN=None, SD_MODE="AMP_SD",
     OUTP="SPK_P", OUTN="SPK_N")
two("R16", "main", "resistor (as on the breakout: (L+R)/2)", "1M", "AMP_SD", "VBAT")
cap("main", "10u", "VBAT", pkg="0805")
cap("main", "100n", "VBAT")
part("J5", "main", "speaker connector", pkg="JST-PH 2", _1="SPK_P", _2="SPK_N")

# RF detector power (Sweep). D8 HIGH = off, LOW = on: the SAME polarity as the hand-built units.
# Two N-FETs shift D8 up to VBAT, so the P-FET gate swings the full VBAT and nothing above 3.3 V touches D8.
part("Q1A", "main", "N-MOSFET (half of a dual), inverter", "2N7002DW", fit="sweep", pkg="SOT-363",
     inp=("G",), G="RF_EN", S="GND", D="RF_INV")
two("R17", "main", "resistor", "100k", "RF_INV", "VBAT", fit="sweep")
part("Q1B", "main", "N-MOSFET (other half), gate driver", "2N7002DW", fit="sweep", pkg="SOT-363",
     inp=("G",), G="RF_INV", S="GND", D="RF_GATE")
two("R18", "main", "resistor", "100k", "RF_GATE", "VBAT", fit="sweep")
part("Q2", "main", "P-MOSFET load switch", "AO3401A class", fit="sweep", pkg="SOT-23", inp=("G",),
     S="VBAT", G="RF_GATE", D="RF_VIN")
part("U7", "main", "boost converter, 5.0 V", "MT3608", fit="sweep", pkg="SOT-23-6", inp=("EN", "FB"),
     IN="RF_VIN", EN="RF_VIN", SW="RF_SW", FB="RF_FB", GND="GND")
two("L1", "main", "inductor", "22uH", "RF_VIN", "RF_SW", fit="sweep", pkg="6x6")
part("D1", "main", "Schottky diode", "SS34", fit="sweep", pkg="SMA", A="RF_SW", K="RF_5V")
two("R19", "main", "resistor 1 % (5.0 V = 0.6 V x (1 + 110k/15k))", "110k", "RF_5V", "RF_FB", fit="sweep")
two("R20", "main", "resistor 1 %", "15k", "RF_FB", "GND", fit="sweep")
cap("main", "22u", "RF_VIN", fit="sweep", pkg="0805")
cap("main", "22u", "RF_5V", fit="sweep", pkg="0805")
part("J6", "main", "AD8318 module connector (module stays in the floor bay)", fit="sweep", pkg="JST-PH 4",
     _1="RF_5V", _2="GND", _3="RF_VOUT_RAW", _4="GND")

# mode button: sweep mode on a Sweep, locate mode on a Pro (the C3's BOOT pin: input with pull-up only)
part("SW2", "main", "tact switch, right-angle, at the -Y edge", pkg="tact RA", _1="MODE_BTN", _2="GND")
part("J16", "main", "pads for a panel button in parallel with SW2", fit="opt", pkg="2 pads",
     _1="MODE_BTN", _2="GND")
D9_ALLOWED = {"U2", "R6", "SW2", "J16"}

# face cable. Grounds sit between the LED data, the I2S clocks, the analog line and the I2C buses.
FACE_CABLE = ["VBAT", "VBAT", "GND", "LED_DATA", "GND", "I2S_BCLK", "I2S_WS", "MIC_SD", "GND", "RF_VOUT_RAW",
              "GND", "SDA_C3", "SCL_C3", "3V3_C3", "GND", "3V3_C5", "SDA_C5", "SCL_C5", "GPS_C5TX", "GPS_C5RX",
              "GND", "AUX1", "AUX2", "GND"]
for ref, board in (("J7", "main"), ("J10", "face")):
    part(ref, board, "face cable, 24-way 0.5 mm FFC (cable type must keep pin 1 on pin 1)", pkg="FFC-24",
         **{f"_{i + 1}": n for i, n in enumerate(FACE_CABLE)})

# ===================================================================== face board
part("U8", "face", "16-bit ADC, address 0x48", "ADS1115", pkg="MSOP-10", lv=True,
     inp=("ADDR", "AIN0", "AIN1", "AIN2", "AIN3"),
     VDD="3V3_C3", GND="GND", SCL="SCL_C3", SDA="SDA_C3", ADDR="GND", ALERT=None,
     AIN0="IR_SENSE", AIN1="RF_SENSE", AIN2="BOARD_ID", AIN3="VBAT_SENSE")
cap("face", "100n", "3V3_C3")
# A0: IR photodiode. One load resistor is selected by a solder jumper (470 k closed by default).
part("D5", "face", "IR photodiode with daylight filter, through-hole", "SFH 203 FA / BPV10NF", pkg="5 mm TH",
     K="3V3_C3", A="IR_SENSE")
for i, (val, state) in enumerate((("470k", "1-2"), ("100k", "open"), ("1M", "open"))):
    two(f"R{21 + i}", "face", "IR load resistor", val, "IR_SENSE", f"IR_R{i}")
    part(f"JP{3 + i}", "face", f"IR load select ({val})", pkg="jumper2", default=state, _1=f"IR_R{i}", _2="GND")
# A1: AD8318 output (up to ~4.9 V) halved. Fitted on a Pro too, so A1 never floats.
two("R24", "face", "resistor 0.1 %", "10k", "RF_VOUT_RAW", "RF_SENSE")
two("R25", "face", "resistor 0.1 %", "10k", "RF_SENSE", "GND")
cap("face", "100n", "RF_SENSE")
# A2: board ID / revision. Rev A = half of 3V3. Hand-built units tie A2 to GND.
two("R26", "face", "resistor 1 %", "10k", "3V3_C3", "BOARD_ID")
two("R27", "face", "resistor 1 %", "10k", "BOARD_ID", "GND")
# A3: battery voltage, halved (the low-battery warning firmware 0.6.0 left out)
two("R28", "face", "resistor 1 %", "100k", "VBAT", "VBAT_SENSE")
two("R29", "face", "resistor 1 %", "100k", "VBAT_SENSE", "GND")
cap("face", "100n", "VBAT_SENSE")

for i in range(3):
    part(f"LED{i + 1}", "face", "addressable LED", "WS2812B-5050", pkg="5050", inp=("DIN",),
         VDD="VBAT", GND="GND", DIN="LED_DATA" if i == 0 else f"LED_D{i}", DOUT=f"LED_D{i + 1}" if i < 2 else "LED_OUT")
    cap("face", "100n", "VBAT")
part("J14", "face", "LED chain-out pads (more LEDs, or a remote indicator)", fit="opt", pkg="3 pads",
     _1="VBAT", _2="LED_OUT", _3="GND")

part("J11", "face", "OLED header (SSD1306 module). CONFIRM the module's pin order", pkg="1x4 2.54", lv=True,
     _1="GND", _2="3V3_C5", _3="SCL_C5", _4="SDA_C5")
part("J3", "face", "GPS pads (BE-180 module, patch facing the lid)", pkg="1x4 2.54", lv=True,
     _1="3V3_C5", _2="GND", _3="GPS_C5RX", _4="GPS_C5TX")       # module TX -> C5 D7, module RX <- C5 D6
part("MK1", "face", "I2S MEMS microphone, bottom port, hole in the board", "INMP441 / ICS-43434", fit="sweep",
     pkg="LGA", lv=True, inp=("LR",), VDD="3V3_C3", GND="GND", SCK="I2S_BCLK", WS="I2S_WS", SD="MIC_SD", LR="GND")
cap("face", "100n", "3V3_C3", fit="sweep")

# lens finder: battery -> panel button -> six red LEDs. No GPIO.
part("J12", "face", "lens-finder button pads (7 mm panel button in the wall)", pkg="2 pads",
     _1="VBAT", _2="LENS_SW")
for i in range(6):
    two(f"R{30 + i}", "face", "resistor", "220", "LENS_SW", f"LENS_A{i}")
    part(f"D{6 + i}", "face", "red LED around the sight hole", pkg="0805 / 3 mm", A=f"LENS_A{i}", K="GND")

part("QW3", "face", "Qwiic socket, bridge bus (for a sensor that looks out through the lid)", pkg="JST-SH 4",
     lv=True, _1="GND", _2="3V3_C3", _3="SDA_C3", _4="SCL_C3")
part("J13", "face", "aux pads on the break-off tab (two expander pins)", fit="opt", pkg="1x4 2.54", lv=True,
     _1="3V3_C3", _2="AUX1", _3="AUX2", _4="GND")

# ===================================================================== rules
RAIL = {"C5": "3V3_C5", "C3": "3V3_C3"}
# which XIAO owns a signal: a pull-up on it must go to that XIAO's 3V3
DOMAIN = {**{n: "C5" for n in ("C5_D2", "SD_CS", "SDA_C5", "SCL_C5", "SCK", "MISO", "MOSI", "SD_DO",
                               "GPS_C5TX", "GPS_C5RX", "LINK_C5TX", "LINK_C5RX")},
          **{n: "C3" for n in ("RF_EN", "MODE_BTN", "SDA_C3", "SCL_C3", "I2S_BCLK", "I2S_WS", "AMP_DIN",
                               "MIC_SD", "C3_D0", "C3_D10", "LINK_C3TX", "LINK_C3RX", "BOARD_ID", "IR_SENSE",
                               "AUX1", "AUX2")}}
# nets that can be above 3.3 V
HOT = {"VBAT", "BAT_RAW", "BAT_PROT", "RTC_BKP", "VBUS_C5", "CHG_IN", "RF_INV", "RF_GATE", "RF_VIN", "RF_SW",
       "RF_5V", "RF_VOUT_RAW", "LENS_SW", "MOTOR_N", "SPK_P", "SPK_N", "AMP_SD"}
# strapping pins: (XIAO, pin) -> rail it must be pulled to by a resistor fitted on every build
STRAPS = {("U1", "D2"): "3V3_C5", ("U1", "D3"): "3V3_C5", ("U2", "D8"): "3V3_C3", ("U2", "D9"): "3V3_C3"}

# I2C addresses (7-bit). "qwiic" rows are suggestions for the sockets, listed so clashes show up here.
I2C = {
    "C5": {"OLED SSD1306 (module)": 0x3C, "U3 LIS3DH": 0x19, "U4 RV-3028": 0x52},
    "C3": {"U8 ADS1115": 0x48, "U5 PCA9534": 0x20, "qwiic: MLX90640 thermal": 0x33, "qwiic: MAX17048 gauge": 0x36},
}

# Jumper states and firmware environment per build
BUILDS = {
    "sweep": dict(fit={"all", "sweep"}, jumpers={"JP1": "1-2", "JP2": "1-2"},
                  scanner={"TIER_SWEEP"}, bridge={"TIER_SWEEP", "LEDS_ON_BRIDGE"}),
    "pro":   dict(fit={"all"}, jumpers={"JP1": "2-3", "JP2": "2-3"},
                  scanner={"TIER_PRO"}, bridge={"TIER_PRO"}),
    "full":  dict(fit={"all", "sweep", "opt"}, jumpers={"JP1": "1-2", "JP2": "1-2"}, scanner=None, bridge=None),
}
# firmware define -> the net that XIAO pin must be on
FW_SCANNER = {"PIN_LINK_TX": "LINK_C5TX", "PIN_LINK_RX": "LINK_C5RX", "PIN_CC1101_CS": "C5_D2",
              "PIN_LEDS": "LED_SRC", "PIN_SD_CS": "SD_CS", "PIN_I2C_SDA": "SDA_C5", "PIN_I2C_SCL": "SCL_C5",
              "PIN_GPS_TX": "GPS_C5TX", "PIN_GPS_RX": "GPS_C5RX", "PIN_SPI_SCK": "SCK", "PIN_SPI_MISO": "MISO",
              "PIN_SPI_MOSI": "MOSI"}
FW_BRIDGE = {"PIN_LINK_TX": "LINK_C3TX", "PIN_LINK_RX": "LINK_C3RX", "PIN_I2S_BCLK": "I2S_BCLK",
             "PIN_I2S_WS": "I2S_WS", "PIN_I2S_DOUT": "AMP_DIN", "PIN_I2C_SDA": "SDA_C3", "PIN_I2C_SCL": "SCL_C3",
             "PIN_LEDS": "LED_SRC", "PIN_RF_PWR": "RF_EN", "PIN_SWEEP_BTN": "MODE_BTN", "PIN_I2S_DIN": "MIC_SD",
             "PIN_VIB": "VIB_DRV"}


def fw_pins(path, defines, stop=None):
    """PIN_x -> Dn from a firmware file, following #if defined(...) for the given defines."""
    out, stack = {}, []          # stack entries: [parent active, a branch was taken, this branch active]
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if stop and s.startswith(stop):
            break
        m = re.match(r"#\s*(ifdef|ifndef|if|elif|else|endif)\b(.*)", s)
        if m:
            kw, rest = m.group(1), m.group(2).split("//")[0].strip()
            d = re.fullmatch(r"defined\s*\(\s*(\w+)\s*\)", rest)
            ev = bool(d and d.group(1) in defines)
            if kw in ("if", "ifdef", "ifndef"):
                v = ev if kw == "if" else (rest in defines) == (kw == "ifdef")
                parent = all(f[2] for f in stack)
                stack.append([parent, v, parent and v])
            elif kw == "endif":
                stack.pop()
            else:
                f = stack[-1]
                v = (not f[1]) and (ev if kw == "elif" else True)
                f[1], f[2] = f[1] or v, f[0] and v
            continue
        if all(f[2] for f in stack):
            m = re.match(r"#\s*define\s+(PIN_\w+)\s+(D\d+)\b", s)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def fitted(build):
    return [p for p in PARTS if p["fit"] in BUILDS[build]["fit"]]


def nets(build):
    """(groups, where): groups = net name -> frozenset of names joined by closed jumpers;
    where = group -> [(ref, pin)] over fitted parts, jumpers left out."""
    parent = {}

    def find(n):
        parent.setdefault(n, n)
        while parent[n] != n:
            n = parent[n]
        return n

    ps = fitted(build)
    for p in ps:
        for n in p["pins"].values():
            if n:
                find(n)
        if p["pkg"].startswith("jumper"):
            state = BUILDS[build]["jumpers"].get(p["ref"], p["default"])
            if state != "open":
                a, b = (p["pins"][x] for x in state.split("-"))
                parent[find(a)] = find(b)
    members = {}
    for n in parent:
        members.setdefault(find(n), set()).add(n)
    groups = {n: frozenset(members[find(n)]) for n in parent}
    where = {}
    for p in ps:
        if p["pkg"].startswith("jumper"):
            continue
        for pin, n in p["pins"].items():
            if n:
                where.setdefault(groups[n], []).append((p["ref"], pin))
    return groups, where


def _pins(p):
    return p["pins"]


def check_nets(build):
    bad = []
    B = BUILDS[build]
    groups, where = nets(build)
    by_ref = {p["ref"]: p for p in fitted(build)}
    refs = [p["ref"] for p in PARTS]
    bad += [f"duplicate reference {r}" for r in sorted({r for r in refs if refs.count(r) > 1})]

    # 1. the two regulators are never joined; neither is tied to the battery
    for a, b in (("3V3_C5", "3V3_C3"), ("3V3_C5", "VBAT"), ("3V3_C3", "VBAT")):
        if groups[a] == groups[b]:
            bad.append(f"{a} is joined to {b}")
    # 2. every net reaches at least two pins (full build); every input is driven or tied (each build)
    if build == "full":
        count = {}
        for p in PARTS:                              # jumper pads count here: an open jumper still ends a net
            for pin, n in p["pins"].items():
                if n:
                    count.setdefault(n, []).append(f"{p['ref']}.{pin}")
        bad += [f"net {n} has one pin: {pins[0]}" for n, pins in count.items() if len(pins) < 2]
    for p in by_ref.values():
        for pin in p["inp"]:
            n = p["pins"].get(pin)
            if not n or len(where[groups[n]]) < 2:
                bad.append(f"{p['ref']}.{pin} floats on a {build} build")
    # 3. nothing above 3.3 V on a 3.3 V part
    for p in by_ref.values():
        if p["lv"]:
            for pin, n in _pins(p).items():
                if n and pin not in p["hv_ok"] and groups[n] & HOT:
                    bad.append(f"{p['ref']}.{pin} is on {n}, which can be above 3.3 V")
    # 4. pull-ups go to the rail of the XIAO that owns the signal
    for p in by_ref.values():
        if p["what"].startswith("resistor") or p["what"].startswith("IR load"):
            a, b = p["pins"]["1"], p["pins"]["2"]
            for sig, rail in ((a, b), (b, a)):
                dom = {DOMAIN[n] for n in groups[sig] if n in DOMAIN}
                if rail in RAIL.values() and dom and RAIL[next(iter(dom))] != rail:
                    bad.append(f"{p['ref']} pulls {sig} to {rail}, the other board's rail")
    # 5. strapping pins are held by a resistor that is fitted on every build
    for (ref, pin), rail in STRAPS.items():
        g = groups[by_ref[ref]["pins"][pin]]
        ok = any(q["fit"] == "all" and q["what"].startswith("resistor") and
                 {groups[q["pins"]["1"]], groups[q["pins"]["2"]]} == {g, groups[rail]} for q in by_ref.values())
        if not ok:
            bad.append(f"strapping pin {ref}.{pin} has no pull-up to {rail}")
    # 6. the C3's BOOT pin (D9) sees only its pull-up and a button
    extra = {r for r, _ in where[groups["MODE_BTN"]]} - D9_ALLOWED
    if extra:
        bad.append(f"MODE_BTN (C3 D9, BOOT) also goes to {sorted(extra)}")
    # 7. receive-only
    for ref, pins in RX_ONLY_NC.items():
        for pin in pins:
            if ref in by_ref and by_ref[ref]["pins"][pin] is not None:
                bad.append(f"{ref}.{pin} (CC1101 GDO) must stay unconnected: hard rule 1")
    # 8. both ends of the face cable agree
    if _pins(next(p for p in PARTS if p["ref"] == "J7")) != _pins(next(p for p in PARTS if p["ref"] == "J10")):
        bad.append("J7 and J10 pin maps differ")
    # 9. I2C addresses are unique on each bus
    for bus, devs in I2C.items():
        seen = {}
        for name, addr in devs.items():
            if addr in seen:
                bad.append(f"I2C {bus} bus: {name} and {seen[addr]} share 0x{addr:02X}")
            seen[addr] = name
    # 10. the firmware's pin plan lands on the right nets
    if B["scanner"] is not None:
        for ref, table, pins in (
                ("U1", FW_SCANNER, fw_pins(ROOT / "firmware/src/scanner/pins.h", B["scanner"])),
                ("U2", FW_BRIDGE, fw_pins(ROOT / "firmware/src/bridge/main.cpp", B["bridge"], stop="HardwareSerial"))):
            for name, d in pins.items():
                if name not in table:
                    bad.append(f"{build}: firmware {name} is not in the board's table")
                elif table[name] not in groups[by_ref[ref]["pins"][d]]:
                    bad.append(f"{build}: firmware {name} = {ref}.{d}, but that pin is on "
                               f"{by_ref[ref]['pins'][d]}, not {table[name]}")
            if len(pins) < 7:
                bad.append(f"{build}: only {len(pins)} pins read from the firmware for {ref}")
    return bad


# ===================================================================== floorplan (nominal sizes, mm)
# Origin: the board's -X/-Y corner (USB edge is y = 0). Both boards share one 70 x 52 outline, which fits
# the smallest case they go in (Pro, 72 x 54 interior) and registers to the -X/-Y corner of the Sweep's.
BOARD = (70.0, 52.0)
FP_GAP = 0.5
LENS_HOLE = (20.5, 35.5, 30.5, 45.5)      # 9 mm sight tube + clearance; same spot on both boards
_NOTCH = [(0, 0, 4.5, 4.5), (65.5, 0, 70, 4.5), (0, 47.5, 4.5, 52), (65.5, 47.5, 70, 52)]   # lid-screw bosses
# kind: part | over (a module standing above the board: low parts may sit under it) | low | cut | keep
# (name, kind, side, x0, y0, x1, y1)
FLOORPLAN = {
    "main": [(f"boss notch {i}", "cut", "both", *r) for i, r in enumerate(_NOTCH)] + [
        ("lens sight hole", "cut", "both", *LENS_HOLE),
        ("battery lead notch", "cut", "both", 0, 41, 2, 47),
        ("AD8318 lead notch", "cut", "both", 68, 9, 70, 15),
        ("M2 hole", "cut", "both", 0.3, 20, 4.7, 24.4),
        ("M2 hole ", "cut", "both", 65.2, 23.3, 69.6, 27.7),
        ("U1 XIAO C5", "part", "top", 5.5, 0, 23.3, 21),
        ("U2 XIAO C3", "part", "top", 24.1, 0, 41.9, 21),
        ("U.FL leads", "keep", "top", 5.5, 21, 41.9, 23),
        ("SW1 power", "part", "top", 45, 0, 54, 4.5),
        ("SW2 mode", "part", "top", 57.5, 0, 64.5, 4),
        ("U6 amp", "part", "top", 43, 6, 53, 16),
        ("J5 speaker", "part", "top", 43, 17, 50, 22.3),
        ("RF power + J6 (Sweep)", "part", "top", 54.5, 6, 67.4, 22.5),
        ("J2 microSD", "part", "top", 0, 25, 15, 40),
        ("U9 buffer", "part", "top", 16, 26, 19, 29),
        ("J4 SPI slot: CC1101 (Sweep)", "over", "top", 32, 23.5, 62, 39.5),
        ("U5 expander", "low", "top", 34, 26, 40.5, 33),
        ("U3 accel", "low", "top", 43, 28, 46, 31),
        ("U4 RTC", "low", "top", 49, 28, 53, 30),
        ("Q4 motor drv", "low", "top", 56, 27, 60, 31),
        ("J1 battery", "part", "top", 2.5, 41, 9.5, 47),
        ("Q3", "part", "top", 5, 48, 9, 51),
        ("M1 motor", "part", "top", 11, 41.5, 15.5, 45.5),
        ("J15 charge-in", "part", "top", 11, 47, 17, 50.5),
        ("J8 add-on", "part", "top", 36, 40.5, 44.5, 45),
        ("JP1 JP2 TP1", "part", "top", 47, 41, 53, 45),
        ("J7 face cable", "part", "top", 32, 46, 48, 51.5),
        ("QW1", "part", "top", 50, 46, 56, 51),
        ("QW2", "part", "top", 57, 46, 63, 51),
    ],
    "face": [(f"boss notch {i}", "cut", "both", *r) for i, r in enumerate(_NOTCH) if i != 1] + [
        ("lens sight hole", "cut", "both", *LENS_HOLE),
        # snapped off for the 20 mm speaker cases; kept as a prototyping area with the 50 mm speaker
        ("break-off tab: 20 mm speaker / proto area", "over", "top", 47.5, 0, 70, 25.5),
        ("J13 aux", "low", "top", 50, 20, 60.5, 22.5),
        ("D5 photodiode", "part", "top", 6, 2.2, 11.6, 7.8),
        ("LED1", "part", "top", 6.3, 17.5, 11.3, 22.5),
        ("LED2", "part", "top", 6.3, 27.5, 11.3, 32.5),
        ("LED3", "part", "top", 6.3, 37.5, 11.3, 42.5),
        ("J11 OLED module", "over", "top", 14.8, 1.3, 42.3, 29.1),
        ("U8 ADC", "low", "top", 19, 8, 24, 12),
        ("dividers", "low", "top", 26, 8, 34, 12),
        ("lens LED ring", "ring", "top", 16.2, 31.2, 34.8, 49.8),
        ("J3 GPS module", "over", "top", 38, 31, 57, 50),
        ("MK1 mic (Sweep)", "part", "top", 60, 35, 64, 38.5),
        ("QW3", "part", "top", 58.5, 41.5, 64.5, 46.5),
        ("J12 lens button", "part", "top", 12.5, 44, 15.2, 49),
        ("J14 LED out", "part", "top", 5, 44.5, 11.5, 47),
        ("J10 face cable", "part", "bottom", 32, 45, 48, 50.5),
    ],
}


def _gap(a, b):
    dx = max(a[0] - b[2], b[0] - a[2])
    dy = max(a[1] - b[3], b[1] - a[3])
    return max(dx, dy) if max(dx, dy) < 0 else (max(dx, 0) ** 2 + max(dy, 0) ** 2) ** 0.5


def check_floorplan():
    bad = []
    W, H = BOARD
    for board, items in FLOORPLAN.items():
        for i, (na, ka, sa, *ra) in enumerate(items):
            if ra[0] < 0 or ra[1] < 0 or ra[2] > W or ra[3] > H:
                bad.append(f"{board}: {na} is outside the {W:g} x {H:g} outline")
            for nb, kb, sb, *rb in items[i + 1:]:
                if "both" not in (sa, sb) and sa != sb:
                    continue
                kinds = {ka, kb}
                if kinds == {"over", "low"} or kinds == {"ring", "cut"} and "lens" in na + nb:
                    continue
                if kinds == {"cut"}:
                    continue
                if "keep" in kinds and _gap(ra, rb) >= 0:    # a keep-out only forbids overlap
                    continue
                if _gap(ra, rb) < FP_GAP - 1e-9:
                    bad.append(f"{board}: {na} and {nb} are {_gap(ra, rb):.1f} mm apart (need {FP_GAP})")
    return bad


def check_all():
    out = []
    for b in BUILDS:
        out += check_nets(b)
    return out + check_floorplan()


# ===================================================================== outputs
def write_bom(path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ref", "board", "fit", "part", "value", "package"])
        for p in PARTS:
            w.writerow([p["ref"], p["board"], p["fit"], p["what"], p["value"], p["pkg"]])


def net_rows():
    groups, where = nets("full")
    rows = {}
    for p in fitted("full"):
        for pin, n in _pins(p).items():
            if n:
                rows.setdefault(n, []).append(f"{p['ref']}.{pin}")
    return sorted(rows.items())


def write_nets(path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["net", "pins"])
        for n, pins in net_rows():
            w.writerow([n, " ".join(pins)])


def draw(path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    col = {"part": "#4c8dd6", "over": "#e0a030", "low": "#7a5fc0", "cut": "#ffffff", "keep": "#d9d9d9",
           "ring": "#d65c5c"}
    W, H = BOARD
    fig, axes = plt.subplots(1, 2, figsize=(15, 6.2))
    for ax, (board, items) in zip(axes, FLOORPLAN.items()):
        ax.add_patch(Rectangle((0, 0), W, H, fc="#2f7d4f", ec="k", lw=1.5))
        order = {"over": 0, "ring": 0, "keep": 1, "part": 2, "low": 3, "cut": 4}
        for name, kind, side, x0, y0, x1, y1 in sorted(items, key=lambda it: order[it[1]]):
            ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=col[kind], ec="k", lw=0.7,
                                   alpha=0.55 if kind in ("over", "ring") else 0.95,
                                   hatch="//" if side == "bottom" else None))
            if kind != "cut" or "lens" in name:
                small = min(x1 - x0, y1 - y0) < 6
                ax.text((x0 + x1) / 2, y1 - 0.6 if kind in ("over", "ring") else (y0 + y1) / 2,
                        name.replace(" (", "\n("), ha="center", va="top" if kind in ("over", "ring") else "center",
                        fontsize=5 if small else 6.5, rotation=90 if (y1 - y0) > 2 * (x1 - x0) else 0)
        ax.set_xlim(-2, W + 2), ax.set_ylim(-2, H + 2), ax.set_aspect("equal")
        ax.set_title(f"{board} board, {W:g} x {H:g} mm, seen from above (USB edge at the bottom)"
                     + ("" if board == "main" else "; hatched = underside"), fontsize=9)
        ax.set_xlabel("mm from the -X edge"), ax.set_ylabel("mm from the -Y (USB) edge")
    fig.suptitle("Carrier board floorplan: nominal sizes, a fit study, not a layout.   blue = part, "
                 "orange = module standing above the board, purple = low part under a module, white = cut-out",
                 fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="rules only, write nothing")
    ap.add_argument("--nets", action="store_true", help="print the netlist")
    a = ap.parse_args()
    bad = check_all()
    for b in bad:
        print("FAIL", b)
    if a.nets:
        for n, pins in net_rows():
            print(f"{n:12s} {' '.join(pins)}")
    if bad:
        sys.exit(1)
    counts = {b: len(fitted(b)) for b in BUILDS}
    print(f"carrier board OK: {len(PARTS)} footprints ({counts['pro']} fitted on a Pro, {counts['sweep']} on a "
          f"Sweep), {len(net_rows())} nets")
    if not a.check and not a.nets:
        write_bom(HERE / "bom.csv"), write_nets(HERE / "nets.csv"), draw(HERE / "floorplan.png")
        print("wrote bom.csv, nets.csv, floorplan.png in", HERE)


if __name__ == "__main__":
    main()
