# Spy Spotter Mini: assembly guide

**Archived (2026-11-18).** The Dongle replaced the Mini as the one-board model. This guide is kept for reference and still builds (`pio run -e mini`), but the website no longer offers the Mini: no guide page, no firmware on the setup page, no case on the case page.

The Mini is the simplest Spy Spotter. It is one small circuit board with one coloured light and a
buzzer, in a case about the size of a matchbox. It listens for the radio signals that surveillance
devices give off (it never transmits anything itself), and it lights up and beeps when it hears one. It
remembers the last 200 or so things it found, and you can copy that list to a computer over a USB cable.
It is good for handing out at trainings or leaving in a car.

> **Status (2026-11-14): nobody has built a Mini yet.** These steps come from the design files and the
> parts' data sheets. If you build the first one, please correct anything that turns out to be wrong.

| | |
|---|---|
| Main board | 1 x Seeed XIAO ESP32-C5 (listens to Wi-Fi on 2.4 and 5 GHz, and to Bluetooth, taking turns) |
| Shows alerts with | 1 coloured light, a buzzer |
| Keeps a log | about 4 MB in the board's own memory; copy it out over USB |
| Case (outside) | 49 x 43 x 18 mm, two 3D-printed parts |
| Firmware to install | `mini` |

## Words used in this guide

| Word | What it means |
|---|---|
| **XIAO ESP32-C5** ("the C5") | The main board: a small computer with a radio, about the size of a postage stamp. It has a USB-C socket at one end. |
| **Firmware** | The program that runs on the board. You install it from a web page. |
| **Pin** (D0, D1, D4 ...) | The little half-holes along the board's edges, each labelled. You solder wires to them. |
| **Pad** | A flat metal spot on a board that you solder a wire to. The battery pads are on the underside of the C5, printed **BAT** with a small **-** and **+**: this guide calls them BAT- and BAT+. |
| **GND** ("ground") | The negative side of the circuit. Every part's GND wire joins the same GND. |
| **VBAT** | The battery's positive (+) power *after* the on/off switch. When the switch is off, VBAT has no power. |
| **3V3** | A pin on the C5 that gives out 3.3 volts. |
| **LiPo** | A flat rechargeable lithium battery, like the one in a phone. It has a red (+) and a black (-) wire. |
| **Solder / soldering** | Joining a wire to a pin with melted metal (solder) using a hot soldering iron. |
| **Heat-shrink** | A small plastic tube you slide over a soldered joint. Heat it and it shrinks tight, so the joint can't touch anything. |
| **Kapton tape** | Thin orange tape that doesn't melt and doesn't conduct electricity. Used to stop parts touching. |
| **Multimeter** | A meter that measures volts and resistance. On its "beep" (continuity) setting it beeps when two points are connected. |
| **Short circuit** ("a short") | When + and GND touch directly. It can make the battery very hot. Always check for one before connecting the battery. |
| **Breadboard** | A plastic board full of holes that holds parts and wires without soldering, for testing. |
| **U.FL connector** | A tiny round snap-on socket on the C5 for the antenna cable. |
| **Antenna** | The thin flat sticker-like part on a cable that picks up radio signals. |
| **Resistor** | A small part that limits current. Its value is in ohms (Ω); "1 k" means 1,000 ohms. It can go either way round. |
| **Transistor, diode** | Small parts used only if your buzzer is the "magnetic" kind. They must go the right way round (see the drawing). |
| **STL file** | A 3D model file. You load it into a 3D printer's software to print the case. |
| **PETG** | A strong 3D-printing plastic. |
| **Holder, bracket** | Small walls printed inside the case that hold each part in place. |
| **Screw post** ("boss") | The four round posts in the corners that the lid screws go into. |
| **Strapping pin** | A pin the board reads at the moment it switches on, to decide how to start. Wiring something to it can stop the board starting, so the Mini leaves those pins (D2 and D3) empty. |

**Which way is which.** The drawings use -X, +X, -Y and +Y for the four walls. Put the case base on the
table with the open side up and turn it so the **USB-C opening is on your left**. Then:
**left wall = -X**, **right wall = +X**, **the wall nearest you = -Y**, **the far wall = +Y**.

## 1. What you need

### Parts
| Part | How many | Notes |
|---|---|---|
| Seeed XIAO ESP32-C5 | 1 | The main board |
| Dual-band (2.4 and 5 GHz) antenna with a U.FL plug | 1 | The antenna that comes with the C5 only covers 2.4 GHz. Without a dual-band one, the Mini hears 5 GHz signals much less well |
| WS2812 5050 LED breakout | 1 | The coloured light, on a tiny board |
| Passive buzzer, 9-12 mm across | 1 | The case's standard holder is for a 9 mm buzzer. The common 12085 type (12 mm across, 8.5 mm tall) is bigger: measure yours and make the case on the case page (step 2.3). Either kind works (see step 3.3). A "magnetic" one also needs one NPN transistor (2N3904 or S8050), one 1 k resistor and one 1N4148 diode. A "piezo" one needs one 100 Ω resistor |
| 503035 LiPo battery, 500 mAh, with protection | 1 | Optional: without it the Mini runs only while plugged into USB |
| SS12D00 slide switch | 1 | On/off switch |
| M2 x 8 mm self-tapping screws | 4 | To screw the lid on |
| PETG filament | about 15 g | For printing the case. **Never use metal-filled or carbon-filled filament**: it blocks radio signals |
| Optional: small push button (for example a 6 x 6 mm tactile button) | 1 | Mutes the buzzer. The case has no hole for it, so you would drill one |

### Printed parts
Print two parts from the folder `hardware/case/stl/`:

- `mini_base.stl`: the bottom of the case. Print it open side up.
- `mini_lid.stl`: the lid. The file is already turned face-down for printing.

If you will use an external screw-on antenna, print `mini_base_sma.stl` instead of `mini_base.stl`. It
has an extra round hole for the antenna socket.

### Tools and supplies

- Soldering iron with a fine tip, solder and flux
- Multimeter
- Thin silicone wire (28-30 AWG) in red, black and one other colour
- Heat-shrink tube, Kapton tape
- Double-sided foam tape about 1 mm thick, and a hot-glue gun
- A breadboard and jumper wires (for testing before you solder)
- A USB-C cable that carries data (some cheap cables only charge; if the computer doesn't notice the board,
  try another cable)
- A computer with the Chrome or Edge web browser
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

### 2.2 Which pins the Mini uses
The Mini uses three pins on the C5: **D0, D1 and D4**. Leave **D2 and D3 empty**. They are "strapping
pins" (see the word list): the board reads them as it starts up.

### 2.3 Measure your parts, then print the case
Inside the case, small printed walls (holders) hold each part. They are sized for typical parts, but parts
from different sellers can differ by a millimetre or two.

1. Measure your battery, your LED board and your buzzer with a ruler (or calipers). The case expects a
   battery of about 35 x 30 x 5 mm, an LED board of about 10 x 10 mm and a buzzer about 9 mm across and
   5.5 mm tall.
2. If yours are close to that, print the ready-made files from `hardware/case/stl/`.
3. If they are different, open the case page **https://opengovernment.io/surveillance/case/?tier=mini**, type in
   your measurements and download STL files made to fit. A 12 mm buzzer (the 12085 type) still fits the
   Mini's normal 49 x 43 x 18 mm case; the page just makes its holder bigger. (Programmers can instead change `PARTS` in
   `hardware/case/case.py`, run `python hardware/case/case.py --check` and then
   `python hardware/case/case.py --tier mini`.)
4. Print in PETG with 0.2 mm layers, 3 walls (perimeters), 20 % infill and no supports.

The plan drawing
[`hardware/case/render/mini_layout.png`](../../hardware/case/render/mini_layout.png) shows from above where
each part sits.

## 3. How it is wired

### 3.1 Power
The battery's red (+) wire goes to the middle leg of the slide switch. One of the switch's outer legs is
then **VBAT**: switched battery power. VBAT goes to the C5's **BAT+** pad and to the light's power (VCC).
The battery's black (-) wire is **GND**: it goes to the C5's **BAT-** pad and to the GND of every other part.

**Finding the battery pads on the C5.** The board does not print "BAT+" or "BAT-". Turn the C5 face down
with the USB connector pointing away from you. Near the end furthest from the USB connector there are two
small rectangular gold pads side by side under the word **BAT**, with a small **-** beside the left one and
a small **+** beside the right one (this is from Seeed's drawing of the board: go by the marks printed on
yours). This guide calls the - pad BAT- and the + pad BAT+. The larger square pad just above them and the
eight round pads nearer the USB connector are not battery pads.

![Power wiring: the battery's + goes through the slide switch to become VBAT; the battery's - is GND, shared by everything](img/power_mini.svg)

**Battery safety.** Some sellers wire the battery's plug the opposite way round. Before you connect the
battery, check with the multimeter (volts setting) which wire is + . If you cut the plug off to solder the
wires directly, cut and cover **one wire at a time**, so the two bare ends can never touch.

### 3.2 Which wire goes to which pin
| C5 pin | Connect it to |
|---|---|
| D0 | the buzzer (through the parts in step 3.3) |
| D1 | one leg of the mute button, if you fit one. Its other leg goes to GND. Holding the button for about 1 second turns the sound off or on again |
| D4 | the light's DIN ("data in") pad. A 330 Ω resistor in this wire is optional but helps |
| D2, D3 | nothing: leave empty |
| BAT+ / BAT- (pads under the board) | VBAT / GND |
| 3V3 | the light's VCC instead of VBAT, only if you have no battery |

The light is the WS2812 LED breakout from the parts list: one coloured LED on a tiny board (about 10 x 10 mm),
called the **light board** in this guide. Besides DIN, the light board has a **VCC** pad (connect to VBAT) and a
**GND** pad (connect to GND).

![Mini wiring: which C5 pin goes to the buzzer, the button and the light; coloured tags show power and GND connections](img/wiring_mini_c5.svg)

### 3.3 The buzzer: find out which kind you have
Set the multimeter to measure resistance (Ω) and touch its probes to the buzzer's two legs.

- **No reading at all** ("OL" or "1"): it is a **piezo** buzzer. Wire D0 to a 100 Ω resistor, the
  resistor to the buzzer's + leg, and the buzzer's other leg to GND.
- **A reading of about 16-42 Ω:** it is a **magnetic** buzzer. It needs more current than the pin can give,
  so a transistor switches it, following the right half of the drawing below:
    - D0 goes through a 1 k resistor to the transistor's middle leg (B, "base").
    - The transistor's E ("emitter") leg goes to GND.
    - The buzzer goes between VBAT and the transistor's C ("collector") leg.
    - The diode goes across the buzzer's two legs, with its **striped end towards VBAT**. It protects the
      transistor.
    - Check the transistor's data sheet for which leg is which: it differs between models.

![Buzzer wiring: a piezo buzzer through 100 ohm to GND, or a magnetic buzzer switched by an NPN transistor with a diode across it](img/buzzer.svg)

## 4. Test everything before you solder

Testing on a breadboard first means a wrong wire or a bad part is easy to fix.

1. Push the C5 and the light board into the breadboard. Use jumper wires to connect them, the buzzer (and
   its resistor, or its transistor parts) and the button, exactly as in step 3. Don't connect the battery
   yet: the USB cable powers everything while testing. So connect anything that will later go to VBAT (the
   light's VCC, and a magnetic buzzer) to the C5's **3V3** pin for now, and leave the BAT+ pad unconnected.
2. Plug the C5 into the computer with the USB-C cable.
3. In Chrome or Edge, open **https://opengovernment.io/surveillance/setup/**.
4. Under **1 Which model do you have?**, click **Mini**.
5. Under **2 Install the firmware**, click **Install firmware**. Pick the port that appears (often called
   "USB JTAG/serial debug unit") and confirm. Wait until it says it has finished (about a minute).
    - **If no port appears:** try another USB cable (it may be charge-only), or another USB socket.
6. Under **3 Choose your settings**, click **Connect** and pick the same port. Type a **Name** for this
   Mini (for example `mini-01`; don't use your own name if you might share logs). Click **Save to device**.
7. Click **Play a test alert**.
    - **It worked if** the light comes on and the buzzer beeps twice.
    - **No light:** check the light's three wires (DIN to D4, VCC, GND).
    - **No sound:** check the volume setting isn't 0, then check the buzzer wiring against step 3.3.
8. If you fitted the button, hold it for about a second, then click **Play a test alert** again.
    - **It worked if** the alert is now silent. Hold the button again to turn sound back on.

Real detections only happen near the kinds of devices the Mini listens for, so you'll see those later,
out and about.

> **Optional, for programmers:** a serial monitor shows the board's messages. Run
> `python -m platformio device monitor -b 115200` in the `firmware` folder and press the board's RESET
> button. You should see `Spy Spotter scanner up. Receive-only.` The line starting `rst:` should
> include `SPI_FAST_FLASH_BOOT`, which means it started normally.

## 5. Build it into the case

1. **Try everything in the case first, without soldering.**
    - Put the battery flat on the floor of the base, between the four little corner brackets.
    - Lay the C5 on top of the battery with its USB-C socket in the opening in the left (-X) wall.
    - Push the slide switch's lever out through the narrow slot in the far (+Y) wall, so the switch body
      sits in the little pocket behind the slot.
    - Put the lid on. Underneath it is a small U-shaped stop: it should drop in just behind the end of the
      C5 (the end away from the USB socket). That stop keeps the board from sliding when you plug a cable in.
    - Take everything out again.

    ![The base from above: the battery on the floor in its brackets, the C5 on top with its USB-C socket in the left wall opening](img/mini_step_bay.png)

    ![The lid turned over: the light and the buzzer in their holders](img/mini_step_lid.png)

2. **Solder wires to the C5.** Cut pieces of wire about 6 cm long. Solder one each to **D0**, **D4**, **D1**
   (only if you have a button), the **BAT+** pad underneath, and two to GND (one to the **BAT-** pad).
   Use red for BAT+ and black for GND so you can tell them apart.
3. **Fit the antenna.** Line the antenna's tiny round plug up over the U.FL socket on the C5 and press
   straight down until it clicks. Never pull on the thin cable; to remove it, lift the plug straight up.
4. **Put the light and buzzer in the lid.**
    - Turn the lid over. Press the light board between its four corner brackets, with the light itself
      facing the small hole in the lid.
    - Press the buzzer into the round ring under the cluster of small holes.
    - Put a small dab of hot glue on each to keep them there.
    - Solder their wires (step 3). Leave 2-3 cm of extra wire so the lid can lie open next to the base
      while you work.
5. **Wire the power.**
    - Solder the battery's red wire to the slide switch's middle leg.
    - Solder one of the switch's outer legs to the C5's BAT+ wire and to the light's VCC. This is VBAT.
    - Join the battery's black wire to the C5's BAT- wire and the other GND wires.
    - Slide heat-shrink over every joint and shrink it.
    - **Check for a short:** with the battery still unplugged, put the multimeter on beep and touch one
      probe to VBAT and the other to GND. It must **not** beep.
6. **Put it all in the base.**
    - Battery flat between its floor brackets.
    - A strip of Kapton tape over the top of the battery, so the board can't touch it.
    - A square of 1 mm foam tape on the battery, and the C5 pressed onto it with its USB-C socket in the
      left wall opening.
    - The switch in its pocket, lever through the slot, with a dab of glue.
7. **Place the antenna** flat against the inside of the right (+X) wall, using its sticky back. Keep it away
   from the battery.
8. **Switch on and test again.** Slide the switch on, connect the USB cable, open the setup page, click
   **Connect** and then **Play a test alert**. The light and buzzer should work as before.
9. **Close the case.** Fold the lid on, checking the U-shaped stop drops in behind the C5 and no wire is
   pinched. Put in the four screws and turn them until snug. **Don't overtighten**: the plastic posts strip
   easily.

## 6. Using it

- **Charging:** plug the USB-C cable in **with the switch on**. (The switch sits between the battery and the
  board, so with it off the battery can't charge.)
- **Getting the log out:** connect the USB cable and run `python tools/spy.py dump` on the computer, or
  type `dump` in a serial monitor.
- **Limits:** the Mini has one radio and takes turns listening to Wi-Fi and Bluetooth, so it can miss very
  short signals, for example when you drive past a camera quickly.

## 7. Record what you found

There are no photos of a real build yet. When you build one, please add photos of each stage to
`docs/assembly/img/photos/` and link them here next to the matching drawing.

After the first build, update this guide and CLAUDE.md ("Hardware facts", "Status") with: any pin you had
to move, your measured part sizes (put them into `PARTS` in `case.py`), holders that were too tight or
loose, and how long the battery lasted. Don't quote a detection range until the range test in CLAUDE.md
"Next steps" has been done.
