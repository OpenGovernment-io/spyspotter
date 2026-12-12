# Spy Spotter Logger: assembly guide

The Logger is the smallest model that works on its own, without a phone. It has one main board with a
plug for the battery, plus a GPS that knows where you are, a microSD card that keeps a log, a small screen, three coloured lights, a buzzer and a mute button.
It listens for the radio signals that surveillance devices give off (it never transmits anything itself).
Each time it hears one, it writes down what it heard and where you were. It is for one person building a
map of cameras without a server: take the SD card out and open the log on a computer.

> **Status (2026-11-19): nobody has built a Logger yet, and nothing has run on its main board (the
> FireBeetle 2 ESP32-C5-U) yet.** These steps come from the design files (the pin plan in
> `firmware/src/scanner/pins.h` and the case design in `hardware/case/case.py`) and the parts' data sheets
> (for the main board: DFRobot's DFR1287 schematic, dimension drawing and wiki). If you build the first one,
> please correct anything that turns out to be wrong.

| | |
|---|---|
| Main board | 1 x DFRobot FireBeetle 2 ESP32-C5-U (listens to Wi-Fi on 2.4 and 5 GHz, and to Bluetooth, taking turns; has a battery plug and charger) |
| Shows alerts with | a 0.96" screen, 3 coloured lights, a buzzer; a mute button |
| Keeps a log | every find, with its GPS position, on a microSD card |
| Case (outside) | 85 x 58 x 29 mm, three 3D-printed parts: base, shelf and lid |
| Firmware to install | `logger` |

## Words used in this guide

| Word | What it means |
|---|---|
| **FireBeetle 2 ESP32-C5-U** ("the FireBeetle") | The main board, made by DFRobot (part number DFR1287): a small computer with a radio, on a long narrow board (25.4 x 60 mm). It has a USB-C socket at one end, a socket for the antenna (U.FL) at the other, a battery plug, and two buttons, **RST** and **BOOT**. It charges the battery from its USB-C socket. |
| **Firmware** | The program that runs on the board. You install it from a web page. |
| **Pin** | The holes along the FireBeetle's two long edges, each with a label printed next to it (for example **D2**, **A2**, **SDA**, **TX**, **3V3**). You solder wires into them. This guide always uses the printed labels. |
| **Pad** | A flat metal spot on a board that you solder a wire to, for example the DIN pad on a light board. |
| **GND** ("ground") | The negative side of the circuit. Every part's GND wire joins the same GND. |
| **3V3** | A pin that gives out 3.3 volts. The FireBeetle has **two** pins labelled 3V3. Use the one on the **right-hand** side (the always-on one): every part of the Logger gets its power from it. The 3V3 pin on the left-hand side is switched off unless the firmware turns it on: **don't use it**. |
| **LiPo** | A flat rechargeable lithium battery, like the one in a phone. It has a red (+) and a black (-) wire. |
| **Battery plug (JST-PH 2.0)** | The small white 2-pin plug on the end of the battery's wires, with its two pins 2.0 mm apart. The FireBeetle's battery socket takes this kind. |
| **Switch cable** | A short ready-made extension cable with a JST-PH plug at one end, a JST-PH socket at the other, and a small click on / click off switch in the middle. It goes between the battery and the FireBeetle, so there is nothing to solder for power. |
| **Solder / soldering** | Joining a wire to a pin with melted metal (solder) using a hot soldering iron. |
| **Heat-shrink** | A small plastic tube you slide over a soldered joint. Heat it and it shrinks tight, so the joint can't touch anything. |
| **Kapton tape** | Thin orange tape that doesn't melt and doesn't conduct electricity. Used to stop parts touching. |
| **Multimeter** | A meter that measures volts and resistance. On its "beep" (continuity) setting it beeps when two points are connected. |
| **Short circuit** ("a short") | When + and GND touch directly. It can make the battery very hot. Always check for one before connecting the battery. |
| **Breadboard** | A plastic board full of holes that holds parts and wires without soldering, for testing. |
| **U.FL connector** | A tiny round snap-on socket on the FireBeetle for the antenna cable. |
| **Antenna** | The thin flat sticker-like part on a cable that picks up radio signals. |
| **Resistor** | A small part that limits current. Its value is in ohms (Ω); "1 k" means 1,000 ohms, "10 k" means 10,000 ohms. It can go either way round. |
| **Capacitor** | A small part that smooths the power. The optional 100 nF one here can go either way round. |
| **Transistor, diode** | Small parts used only if your buzzer is the "magnetic" kind. They must go the right way round (see the drawing). |
| **GPS** | A small module that listens to satellites and works out where you are. The Logger's is the Beitian BE-180. It has a square ceramic "patch" antenna on top that must face the sky. |
| **Fix** | When the GPS has heard enough satellites to know your position. The first fix can take a few minutes. |
| **TX / RX** | "Transmit" and "receive": the two wires a board and the GPS use to talk. One side's TX always goes to the other side's RX. |
| **Baud rate** | How fast the GPS sends its data, for example 9600 or 38400. The board must expect the same speed, or it gets nonsense. |
| **microSD card** | A tiny memory card, like the one in a phone or camera. The log is written to it. |
| **microSD module** | A small board with a slot for the microSD card, which the FireBeetle talks to. |
| **FAT32** | A way of formatting (preparing) a memory card. Most computers can format a card as FAT32. |
| **OLED** | The small screen (0.96 inches across). It shows what the Logger is doing. |
| **I2C** | A way for boards to talk over two wires, called SDA (data) and SCL (clock). The screen uses it. |
| **SPI** | Another way for boards to talk, over four wires: SCK (clock), MOSI and MISO (data each way) and CS ("chip select"). The SD module uses it. |
| **STL file** | A 3D model file. You load it into a 3D printer's software to print the case. |
| **PETG** | A strong 3D-printing plastic. |
| **Shelf** | A flat printed plate that sits inside the base, halfway up. The battery goes under it; the boards sit on top of it. |
| **Ledge** | A narrow step all round the inside of the base walls. The shelf rests on it. |
| **Battery bay** | The space under the shelf, where the battery lies on the floor of the base. |
| **Holder, bracket** | Small walls printed inside the case that hold each part in place. "Corner brackets" hold a part at its four corners. |
| **Cradle** | The holder on the shelf that the FireBeetle slides into. It has a **back stop** behind it so plugging in a cable can't push the board in. |
| **Rim** | The low wall on the shelf that the GPS sits inside. |
| **Ring** | The round holder under the lid that the buzzer presses into. |
| **Panel button** | A push button that fits through a round hole in a case wall and is held there by a nut on its thread. |
| **Screw post** ("boss") | The four round posts in the corners that the lid screws go into. |
| **Strapping pin** | A pin the board reads at the moment it switches on, to decide how to start. On the FireBeetle these include **D3**, **D6**, **D9** (the BOOT button's pin), **D11** and **MI**. The Logger leaves D3, D6 and D9 free and uses D11 and MI carefully (see step 2.2). |

**Which way is which.** The drawings use -X, +X, -Y and +Y for the four walls. Put the case base on the
table with the open side up and turn it so the **USB-C opening is on your left** and the **SD card slot is
in the wall furthest from you**. Then:
**left wall (USB-C opening) = -X**, **right wall (round hole for the on/off switch, nearer you, and the
7 mm mute button hole, further back) = +X**, **the wall nearest you (no openings, except the antenna hole
on the `--sma` base) = -Y**, **the far wall (SD card slot) = +Y**.

## 1. What you need

### Parts
| Part | How many | Notes |
|---|---|---|
| DFRobot FireBeetle 2 ESP32-C5-U (DFR1287) | 1 | The main board. Get the **-U** version (it has a U.FL antenna socket); DFR1222 is the version with the antenna printed on the board |
| Dual-band (2.4 and 5 GHz) antenna with a U.FL plug | 1 | Recommended. The antenna that comes with the FireBeetle only covers 2.4 GHz. Without a dual-band one, the Logger hears 5 GHz signals much less well |
| Beitian BE-180 GPS | 1 | Its baud rate is not known yet: sellers say 9600 or 38400. The test in step 4 finds out |
| SSD1306 0.96" I2C OLED screen | 1 | The small screen |
| Mini microSD SPI module, **3.3 V** | 1 | Buy the 3.3 V kind, with no regulator or level shifter on it |
| microSD card, 8-32 GB | 1 | Formatted as FAT32 |
| WS2812 5050 LED breakout | 3 | The three coloured lights, each on a tiny board |
| Passive buzzer, 9-12 mm across | 1 | The case's standard holder is for a 9 mm buzzer. The common 12085 type (12 mm across, 8.5 mm tall) is bigger: measure yours and make the case on the case page (step 2.3). Either kind works (see step 3.3). A "magnetic" one also needs one NPN transistor (2N3904 or S8050), one 1 k resistor and one 1N4148 diode. A "piezo" one needs one 100 Ω resistor |
| 7 mm push button (panel mount), for example a PBS-110 | 1 | Mutes the buzzer. Some come with wires already attached |
| 503450 LiPo battery, 1000 mAh, with protection | 1 | It must end in a **JST-PH 2.0 mm 2-pin plug**, wired the same way round as the FireBeetle's socket (see step 3.1). Many batteries are sold with the plug wired the other way, or with a different plug (JST-SH 1.0 or Molex 1.25): check before you buy, and again before you plug it in |
| JST-PH 2-pin extension cable with on/off switch (Adafruit 3064) | 1 | The on/off switch. About 50 cm long; the spare cable is coiled inside the case |
| M2 x 8 mm self-tapping screws | 4 | To screw the lid on |
| PETG filament | about 25 g | For printing the case. **Never use metal-filled or carbon-filled filament**: it blocks radio and GPS signals |
| Optional: 330 Ω resistor, 100 nF capacitor | 1 each | For the first light (step 3.2) |
| Possibly: 10 k resistor | 1 | Only if your SD module has no pull-up on CS (step 2.2) |
| Possibly: two strips of header pins | 2 | Only for testing on a breadboard (step 4), if your FireBeetle came without them |

### Printed parts
Print three parts from the folder `hardware/case/stl/`:

- `logger_base.stl`: the bottom of the case. Print it open side up.
- `logger_shelf.stl`: the shelf. Print it lying flat.
- `logger_lid.stl`: the lid. The file is already turned face-down for printing.

If you will use an external screw-on antenna, print `logger_base_sma.stl` instead of `logger_base.stl`.
It has an extra round hole for the antenna socket. (Programmers can make it with
`python hardware/case/case.py --tier logger --sma`.)

### Tools and supplies

- Soldering iron with a fine tip, solder and flux
- Multimeter
- Thin silicone wire (28-30 AWG) in at least 4 colours, including red and black
- Heat-shrink tube, Kapton tape
- Thin double-sided tape, and a hot-glue gun
- A breadboard and jumper wires (for testing before you solder)
- A USB-C cable that carries data (some cheap cables only charge; if the computer doesn't notice the board,
  try another cable)
- A computer with the Chrome or Edge web browser
- A microSD card reader for the computer
- A small Phillips screwdriver
- Side cutters and wire strippers

## 2. Before you start

### 2.1 Skills you will use

- **Soldering a wire to a pin:** strip 2 mm of insulation off the wire. Touch the hot iron to the wire and
  melt a little solder onto it ("tinning"). Hold the tinned wire on the pin, touch the iron to both for
  1-2 seconds until the solder flows, then take the iron away and hold still until the solder sets.
- **Heat-shrink:** slide a 1-2 cm piece of tube onto the wire *before* you solder. After soldering, slide it
  over the joint and warm it with the side of the iron or a lighter held well below it until it shrinks.
- **Checking for a short with the multimeter:** turn the dial to the beep setting. Touch one probe to the
  + point and one to GND. A beep means they are connected: find and fix that before going on.
- **Measuring resistance:** turn the dial to the Ω setting and touch the probes to two points. The meter
  shows the resistance between them. Do this only with nothing powered.

### 2.2 Which pins the Logger uses, and a check on the SD module
The Logger uses these FireBeetle pins (step 3.2 says what goes on each): **D2, D11, D12, A2, SDA, SCL,
TX, RX, SCK, MI, MO**, plus **3V3** (the right-hand one) and **GND**. Some of the board's pins are
strapping pins (see the word list), so they need care:

- **D3, D6 and D9 are left free.** They are strapping pins, and D9 is also the BOOT button's pin. Don't
  connect anything to them.
- **D11** is the SD module's **CS** wire. The board reads D11 at start-up, and it must not be left
  "floating" (connected to nothing definite) at that moment. Most SD modules hold CS high with a built-in
  **pull-up** resistor, which is what keeps D11 safe.
- **MI** (the SD module's MISO wire) is a strapping pin too. The SD card leaves it alone while the card is
  not being used, which it isn't at start-up, so this is fine.
- Also leave free: **A1**, **D13** (the board's own light uses it), the **left-hand 3V3** pin (switched
  off by default) and **VIN**.

The board's real start-up mode is set by its own BOOT button.

**Check your SD module for a pull-up:**

1. Don't connect the SD module to anything yet.
2. Set the multimeter to measure resistance (Ω).
3. Touch one probe to the module's **CS** pin and the other to its **3V3** (or VCC) pin.
    - **It is fine if** the meter reads about 10 k (10,000 Ω).
    - **If it reads nothing** ("OL" or "1"), the module has no pull-up. Add a 10 k resistor from the
      FireBeetle's **D11** to its (right-hand) **3V3** pin when you wire it.

### 2.3 Measure your parts, then print the case
Inside the case, small printed holders keep each part in place. They are sized for typical parts, but parts
from different sellers can differ by a millimetre or two.

1. Measure these parts with a ruler (or calipers): the GPS, the SD module, the screen, one light board and
   the battery. The case expects about:
    - GPS: 18.5 x 18.5 mm
    - SD module: 20 x 18 mm
    - Screen board: 27.5 x 27.8 mm
    - Light board: 10 x 10 mm
    - Battery: 50.5 x 34.5 x 5 mm
    - Buzzer: 9 mm across, 5.5 mm tall
2. On the screen, also measure how far the centre of the visible screen is from the centre of its board.
   The case calls this the offset (`ofs`). If the screen sits off-centre on its board, the window in the
   lid needs to move to match.
3. If your parts are close to those sizes, print the ready-made files from `hardware/case/stl/`.
4. If they are different, open the case page **https://opengovernment.io/surveillance/case/?tier=logger**, type
   in your measurements and download STL files made to fit. Leave **Grow the case to fit** ticked. A 12 mm
   buzzer (the 12085 type, 8.5 mm tall) hangs down further from the lid, so the page makes the case 1 mm
   taller (68 x 44 x 29 mm) to keep it clear of the GPS below.
5. Print in PETG with 0.2 mm layers, 3 walls (perimeters), 20 % infill and no supports.

> **Optional, for programmers:** instead of the case page, change `PARTS` at the top of
> `hardware/case/case.py`, then run `python hardware/case/case.py --check` and
> `python hardware/case/case.py --tier logger`. Or save the case page's `parts.json` and run
> `python hardware/case/case.py --tier logger --parts parts.json --fit`.

The plan drawing
[`hardware/case/render/logger_layout.png`](../../hardware/case/render/logger_layout.png) shows from above where
each part sits: in the battery bay, on the shelf, and under the lid.

## 3. How it is wired

### 3.1 Power
The battery plugs into the switch cable, and the switch cable plugs into the FireBeetle's battery socket.
There are no battery wires to solder. The FireBeetle makes 3.3 volts from the battery (or from USB when a
cable is plugged in) and gives it out on its **3V3** pins. Everything else in the Logger (the GPS, the
screen, the SD module, the three lights and the buzzer circuit) gets its power from the **right-hand 3V3
pin**, the always-on one. Every part's GND goes to the FireBeetle's **GND**.

Don't use the 3V3 pin on the left-hand side: it is switched off unless the firmware turns it on. The board
has no pin that gives out the battery's own voltage, and nothing in the Logger needs one.

![Power wiring: battery -> switch cable -> the FireBeetle's battery plug; the FireBeetle's right-hand 3V3 pin feeds every part, and everything shares GND](img/power.svg)

**Battery safety: check the plug's polarity.** The battery's plug must fit the FireBeetle's socket *and* be
wired the same way round: the battery's **red (+)** wire must land on the side of the socket marked **+**
on the board. Many batteries come with the plug wired the other way. A battery plugged in the wrong way
round can damage the board, so check before you plug it in:

1. Plug the battery into the switch cable and click the switch **on**.
2. Set the multimeter to volts (DC). Touch the red probe to one metal contact in the plug at the far end of
   the switch cable (the end that goes into the FireBeetle) and the black probe to the other.
3. If the meter shows about **+3.7 V** (anywhere from 3.0 to 4.2 V), the red probe is on the + side. That
   contact must line up with the **+** mark beside the FireBeetle's battery socket.
4. If it doesn't line up, **don't plug it in.** Use a battery with the plug the right way round. (Moving the
   wires in the plug can be done, but only if you know how: the bare ends must never touch.)

Nobody has yet checked the plug on the 503450 battery this guide lists, or whether the switch cable keeps
the wires the same way round, so do this check every time, with the cable you will actually use.

### 3.2 Which wire goes to which pin
| FireBeetle pin (printed label) | Connect it to |
|---|---|
| D2 (right side) | the buzzer (through the parts in step 3.3) |
| A2 (left side) | one leg of the mute button. Its other leg goes to GND |
| D12 (left side) | the first light's DIN ("data in") pad |
| D11 (left side) | the SD module's CS |
| SDA (left side) | the screen's SDA |
| SCL (left side) | the screen's SCL |
| TX (right side) | the GPS's **RX**. The FireBeetle sends on TX, and the GPS receives |
| RX (right side) | the GPS's **TX**. The GPS sends, and the FireBeetle receives on RX |
| SCK (right side) | the SD module's SCK |
| MI (right side) | the SD module's MISO |
| MO (right side) | the SD module's MOSI |
| 3V3 (**right side**, always on) | the VCC of the GPS, the screen, the SD module and the three lights, and a magnetic buzzer (step 3.3) |
| GND | the GND of every part |
| D3, D6, D9, D13, A1, the left-side 3V3, VIN | nothing |

"Left" and "right" here mean with the board face up, the antenna end at the top and the USB-C socket at the
bottom. There is a second SDA / SCL pair on the right side. It is the same two pins (DFRobot's schematic
joins them), so either pair works; this guide uses the left-side pair.

**The three lights are chained.** Only the first light connects to the FireBeetle:

- D12 goes to light 1's **DIN**.
- Light 1's **DOUT** ("data out") goes to light 2's DIN.
- Light 2's DOUT goes to light 3's DIN.
- Every light's **VCC** goes to 3V3 (the right-hand pin), and every light's **GND** goes to GND.
- Optional but helpful: a 330 Ω resistor in the wire from D12 to light 1's DIN, and a 100 nF capacitor
  across light 1's VCC and GND pads.

The screen talks over I2C at address 0x3C, which is what most of these screens use.

![Logger wiring: which FireBeetle pin goes to the buzzer (D2), button (A2), lights (D12), screen (SDA, SCL), GPS (TX, RX) and SD module (D11, SCK, MI, MO); coloured tags show the 3V3 and GND connections](img/wiring_logger_c5.svg)

### 3.3 The buzzer: find out which kind you have
Set the multimeter to measure resistance (Ω) and touch its probes to the buzzer's two legs.

- **No reading at all** ("OL" or "1"): it is a **piezo** buzzer. Wire D2 to a 100 Ω resistor, the
  resistor to the buzzer's + leg, and the buzzer's other leg to GND.
- **A reading of about 16-42 Ω:** it is a **magnetic** buzzer. It needs more current than the pin can give,
  so a transistor switches it, following the right half of the drawing below:
    - D2 goes through a 1 k resistor to the transistor's middle leg (B, "base").
    - The transistor's E ("emitter") leg goes to GND.
    - The buzzer goes between 3V3 (the right-hand pin) and the transistor's C ("collector") leg.
    - The diode goes across the buzzer's two legs, with its **striped end towards 3V3**. It protects the
      transistor.
    - Check the transistor's data sheet for which leg is which: it differs between models.

![Buzzer wiring: a piezo buzzer through 100 ohm to GND, or a magnetic buzzer switched by an NPN transistor with a diode across it](img/buzzer.svg)

## 4. Test everything before you solder

Testing on a breadboard first means a wrong wire or a bad part is easy to fix.

1. Put the microSD card in the card reader and format it as **FAT32** on the computer. (This erases the
   card.)
2. Push the card into the SD module's slot.
3. The FireBeetle's pins are plain holes. To put it on a breadboard, it needs a strip of header pins in
   each long side (pins pointing down). If yours came without them, solder them on, or connect it with
   jumper wires that have small hook clips instead.
4. Push the FireBeetle, the light boards, the screen, the GPS and the SD module into the breadboard. Use
   jumper wires to connect them, the buzzer (and its resistor, or its transistor parts) and the button,
   exactly as in "3. How it is wired". Power goes from the right-hand **3V3** pin, as it will in the case. Leave the
   battery unplugged for now: the USB cable powers everything while testing.
5. Plug the FireBeetle into the computer with a USB-C cable in its own USB-C socket.
6. In Chrome or Edge, open **https://opengovernment.io/surveillance/setup/**.
7. Under **1 Which model do you have?**, click **Logger**.
8. Under **2 Install the firmware**, click **Install firmware**. Pick the port that appears (often called
   "USB JTAG/serial debug unit") and confirm. Wait until it says it has finished.
    - **If no port appears:** try another USB cable (it may be charge-only), or another USB socket.
    - **If the port appears but installing fails or never starts:** put the board into its install mode
      by hand. Hold its **BOOT** button, press and let go of **RST**, then let go of BOOT. Click
      **Install firmware** again. When it has finished, press **RST** once to start the new firmware.
9. Under **3 Choose your settings**, click **Connect** and pick the same port. Type a **Name** for this
   Logger (for example `det-01`; don't use your own name if you might share logs). Click **Save to device**.
10. Look at **4 Check it works**. It shows how each part is doing.
11. Check the **SD card** line.
    - **It worked if** it says **OK**.
    - **If it says "Not found":** check the card is FAT32 and pushed fully in. Then check the SD module's
      six wires (CS to D11, SCK to SCK, MISO to MI, MOSI to MO, VCC to the right-hand 3V3, GND).
12. Check the **GPS** line.
    - **It worked if** it says **Searching** or **Fix**. That means data is arriving from the GPS.
    - **If it says "No data":** the GPS's TX and RX wires are probably the wrong way round. Swap the wires
      on the FireBeetle's TX and RX and check again. Also check its VCC (right-hand 3V3) and GND.
13. Take the Logger (still plugged into a laptop) outdoors or to a window, so the GPS can see the sky. Wait
    for **Fix** and a number of satellites. The first fix can take a few minutes.
    - **It worked if** it shows **Fix**.
    - **If it never gets a fix**, even with a clear view of the sky, the baud rate is probably wrong. The
      firmware expects 38400; try 9600. This needs a programmer: change `GPS_BAUD` in
      `firmware/src/scanner/pins.h` and rebuild. When you find the right value, **write it into CLAUDE.md**
      ("Hardware facts"), because nobody has confirmed it yet.
14. Look at the screen.
    - **It worked if** it shows the status screen.
    - **If it stays dark:** check its four wires (SDA to SDA, SCL to SCL, VCC to the right-hand 3V3, GND).
15. Under **3 Choose your settings**, click **Play a test alert**.
    - **It worked if** all three lights come on and the buzzer beeps twice.
    - **No lights:** check light 1's wires (DIN to D12, VCC to the right-hand 3V3, GND).
    - **Only one or two lights:** check the DOUT-to-DIN wire into the first light that stays dark.
    - **No sound:** check the **Volume** setting isn't 0, then check the buzzer wiring against step 3.3.
16. Hold the mute button for about a second (at least 0.8 seconds), then let go. Click **Play a test
    alert** again.
    - **It worked if** the lights come on but the buzzer is silent. Hold the button again to turn sound
      back on.
    - **If nothing changes:** check the button's wires (one leg to A2, the other to GND), and that you held
      it long enough. A short press does nothing.
17. Unplug the USB cable. Check the battery's polarity (step 3.1), then plug the battery into the switch
    cable and the switch cable into the FireBeetle's battery socket. Click the switch on.
    - **It worked if** the screen comes on as it did on USB.
    - **If nothing happens:** click the switch again (it clicks on and off), and check that the battery is
      charged: plug the USB cable back in with the switch on to charge it.

Real detections only happen near the kinds of devices the Logger listens for, so you'll see those later,
out and about.

> **Optional, for programmers:** you can install with
> `cd firmware && python -m platformio run -e logger -t upload` and name it with
> `python tools/spy.py setup --port COM5 --name det-01`. A serial monitor (115200 baud) shows the board's
> messages: run `python -m platformio device monitor -b 115200` in the `firmware` folder and press the
> FireBeetle's RST button.
> You should see `Spy Spotter scanner up. Receive-only.` and no `#WARN SD card not found`. The line
> starting `rst:` should include `SPI_FAST_FLASH_BOOT`, which means it started normally. Sending
> `{"cmd":"status"}` shows the same checks as the setup page (the GPS's `chars` count must climb above 0;
> `battery_mv` is the battery voltage the board measures, in millivolts),
> and `{"cmd":"test","category":"FLOCK"}` plays a test alert.

## 5. Build it into the case

1. **Try everything in the case first, without soldering.** Turn the base so the USB-C opening is on your
   left and the SD card slot is in the far wall (see "Which way is which").
    - **Battery bay:** put the battery flat on the floor of the base, between its four corner brackets.
    - **Switch cable:** plug the battery into the cable's socket end. Coil the spare cable flat beside the
      battery in the bay, and bring the switch and the cable's other (plug) end up through the wire hole at
      the right-hand (+X) end of the shelf.
    - Lower the shelf onto the ledge, above the battery. It must sit flat on the ledge all the way round,
      without pinching the cable.
    - **FireBeetle:** it lies along the near half of the shelf. Slide it into its cradle USB-C end first, so
      the USB-C socket sits in the opening in the left (-X) wall. The back stop behind it stops a cable from
      pushing the board in.
    - **SD module:** put it between its corner brackets on the shelf, left of centre, with the card slot at
      the opening in the far (+Y) wall.
    - **GPS:** put it inside its rim in the back half of the shelf, to the right of the SD module, with the
      square ceramic patch facing **up**.
    - **Switch:** the switch cable's switch sits on the shelf against the right (+X) wall, with its button
      in the round hole nearer you, so it can be clicked through the hole from outside. Nobody has measured
      this switch yet: the hole is sized from a guess, so check that the button reaches it and can still
      click.
    - **Mute button:** push it through the 7 mm round hole in the right (+X) wall, further back than the
      switch hole.
    - **Under the lid:** turn the lid over. Put the screen between its corner brackets behind the window
      (left of centre). Put the three lights in the column of brackets at the left end, each under a small
      light hole. Press the buzzer into its ring at the right-hand end. (These are the places with the lid
      closed. Turn the lid over towards you, as in the lid picture below: left and right stay the same, but
      the buzzer, which sits at the back with the lid closed, is then nearer you.)
    - Take everything out again.

    ![The battery bay: the battery lies on the floor of the base in its corner brackets](img/logger_step_bay.png)

    ![The shelf in the base: the FireBeetle along the near half in its cradle at the USB-C opening in the left wall, the SD module at the card slot in the far wall, the GPS in its rim beside it](img/logger_step_shelf.png)

    ![The lid turned over: the screen, the three lights and the buzzer in their holders](img/logger_step_lid.png)

2. **Solder wires to the FireBeetle.** Solder one wire each into **D2, D11, D12, A2, SDA, SCL, TX, RX,
   SCK, MI and MO**, and wires into the right-hand **3V3** and into **GND** for the other parts' power
   (you can join several parts' wires at one joint, covered with heat-shrink). Use red for 3V3 and black
   for GND so you can tell them apart. Keep the wires to the GPS and the SD module short. If you soldered
   header pins on for the breadboard test, solder the wires to those pins and keep them short, so the board
   still sits in its cradle (nobody has checked the cradle with header pins fitted). Leave D3, D6, D9, D13,
   A1, the left-hand 3V3 and VIN empty.
3. **Fix the boards on the shelf.**
    - FireBeetle: a dab of hot glue at two of its corners, into the cradle. Keep glue off the buttons and
      the battery socket.
    - SD module: glue at two corners.
    - GPS: glue at two corners. **Never put glue on the ceramic patch.**
4. **Fit the antenna.** Line the antenna's tiny round plug up over the U.FL socket on the FireBeetle and press
   straight down until it clicks. Never pull on the thin cable; to remove it, lift the plug straight up.
5. **Put the parts in the lid.**
    - Fix the screen with glue at the edges of its board. **Never put glue on the glass.**
    - Fix the three lights and the buzzer in their holders with a small dab of glue each.
    - Solder their wires (step 3). Leave 2-3 cm of extra wire so the lid can lie open next to the base
      while you work.
6. **Connect the power.**
    - Put the battery in its brackets in the battery bay, with the switch cable plugged into it and the
      spare cable coiled flat beside it. The switch and the cable's plug end come up through the wire hole
      at the right-hand end of the shelf.
    - There are no battery wires to solder: the battery's power reaches the parts through the
      FireBeetle's right-hand 3V3 pin, which you wired in step 2.
    - **Check for a short:** with the battery still unplugged from the FireBeetle, put the multimeter on
      beep and touch one probe to the right-hand 3V3 pin and the other to GND. It must **not** beep.
    - Check the battery's polarity at the switch cable's plug again (step 3.1), then plug the switch cable
      into the FireBeetle's battery socket, with the switch **off**.
7. **Fit the switch and the button.**
    - Switch: set the switch cable's switch on the shelf against the right (+X) wall, button in the round
      hole nearer you and facing out, and hold it there with hot glue. Keep glue off the button so it
      still clicks.
    - Mute button: through the 7 mm hole further back in the right (+X) wall, held by its own nut on the
      outside.
8. **Place the antenna** flat against the inside of a side wall, using its sticky back. Keep it away from
   the GPS and the battery.
9. **Drop the shelf onto the ledge.**
10. **Check the SD card.** Push the card in through the slot in the far (+Y) wall, then take it out again.
    - **It worked if** it goes in and comes out freely.
    - **If not:** the SD module has moved. Lift the shelf and set the module back against the wall opening.
11. **Switch on and test again.** Click the switch on, connect the USB cable, open the setup page, click
    **Connect**, and look at **4 Check it works**. Then click **Play a test alert**. Everything should work
    as it did on the breadboard.
12. **Close the case.** Fit the lid so its lip goes inside the walls, checking no wire is pinched. Put in
    the four screws and turn them until snug. **Don't overtighten**: the plastic posts strip easily.

## 6. Using it

- **Charging:** plug a USB-C cable into the FireBeetle's USB-C socket **with the switch on**. (The switch
  sits between the battery and the board, so with it off the battery can't charge.) The board has its own
  charge light (what it shows while charging and when full is not checked yet). It charges at no more than 0.5 A, so a 1000 mAh battery takes at least two
  hours from empty.
- **Getting the log out:** switch off, take the SD card out, and put it in the computer's card reader. Open
  the log in the log viewer (the setup page links to it: **Open the log viewer**).
- **Changing settings without a computer cable:** on the setup page, use **No USB? Use the SD card**. Click
  **Fill in settings without a device**, fill in the settings, then **Download config.json**. Copy
  `config.json` to the top level of the SD card, put the card back and switch on. The Logger applies the
  settings, deletes the file and writes the result to `config-result.txt` on the card.
- **Limits:** the Logger has one radio and takes turns listening to Wi-Fi and Bluetooth, so it can miss very
  short signals, for example when you drive past a camera quickly.

> **Optional, for programmers:** with the card in the computer, `python tools/spy.py validate` checks the
> log and `python tools/spy.py convert` turns it into KML, GPX, CSV, GeoJSON or WiGLE files.

## 7. Record what you found

There are no photos of a real build yet. When you build one, please add photos of each stage to
`docs/assembly/img/photos/` and link them here next to the matching drawing.

After the first build, update this guide and CLAUDE.md ("Hardware facts", "Status") with: the GPS baud
rate that worked, any pin you had to move because of the strapping pins, your measured part sizes (put
them into `PARTS` in `case.py`), the size of the switch cable's switch and whether it fits its hole, which
way round your battery's plug was wired, holders that were too tight or loose, and how long the battery
lasted.
Don't quote a detection range until the range test in CLAUDE.md "Next steps" has been done.
