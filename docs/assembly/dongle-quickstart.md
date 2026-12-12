# Spy Spotter Dongle: quick start

For a Dongle that came to you already put together, with its firmware installed. Five steps, about five
minutes. Building one yourself? Use the [full Dongle guide](dongle.md) instead.

The Dongle listens for the radio signals that surveillance devices give off, and your phone shows and
speaks what it finds. It only listens: it never sends anything out.

## What you need

- **The Dongle and its antenna.**
- **An Android phone with a USB-C socket and Chrome.** Other browsers on the phone (Firefox, Samsung
  Internet) will not work. A laptop with Chrome or Edge works the same way. For an iPhone or iPad, see
  [the note below](#iphone-or-ipad).
- **A USB-C to USB-C cable that carries data**, or a small USB-C plug-to-plug adapter. A charge-only cable
  will not work.

![How the Dongle goes together: the antenna screws onto the Dongle's end, and a USB-C cable joins the Dongle's other end to the phone, which has the viewer page open](img/dongle_parts.png)

## Five steps

1. **Screw the antenna on**, finger tight. Without it the Dongle hears almost nothing.
2. **On the phone, open Chrome** and go to **https://opengovernment.io/surveillance/viewer/**
3. **Plug the Dongle into the phone.** Its small light comes on for about a second: it has started.
4. **Pick Drive and tap Connect.** Chrome shows a list: pick the board (often called "USB JTAG/serial debug
   unit") and allow it. When the phone asks whether the site may use your location, say yes: each find then
   carries where you were. Your location goes down the cable to the Dongle and nowhere else.
5. **Tap Play test alert.** The phone says "Flock camera" and buzzes, and the Dongle's light flashes three
   times, again and again. It works.

That's all. Leave the page open and on screen, and carry on with your day. Real alerts only come near the
kinds of devices the Dongle listens for, so the first one may take a while.

## Next time

Open the viewer page, plug in, tap **Connect**. The page remembers the rest.

## What an alert tells you

The phone says what it found and shows it in the list and on the map. The Dongle's light and the phone's
buzzes count the same way:

| Flashes or buzzes | Means |
|---|---|
| 3 | fixed surveillance: a Flock or other license-plate camera, a gunshot microphone |
| 2 | a tracker that is following you, a card skimmer or camera glasses |
| a fast burst | a police body camera or other police equipment: people nearby |
| 1 | something else worth a look, such as a suspicious Wi-Fi network |

The light repeats for 30 seconds, then gives the same count once every 10 seconds for 10 minutes.

## Good to know

- **Keep the page open and on screen.** A phone stops a web page when the screen locks or you switch apps.
  The Dongle keeps listening and its light still works, but there is no sound and no location until you
  open the page again. The page keeps the screen on for you while it is open.
- **It uses the phone's battery.** Unplug it when you are not using it.
- **Keep metal away from the antenna** (keys, coins, the phone's metal back): metal blocks the radio.
- **Quiet does not mean clear.** A camera on a cable sends no radio signal, and the Dongle cannot hear it.
- **Nothing is shared unless you choose to.** What the Dongle hears stays on the Dongle and on this page.

## If something goes wrong

- **The Connect button is greyed out:** this browser can't talk to USB devices. Use Chrome, and update it
  from the Play Store.
- **The list is empty:** turn the plug over, or try another cable (yours may be charge-only). Some phones
  have a setting that switches USB accessories off, often called "OTG": turn it on.
- **It connects, but nothing appears in the list after a minute:** check that the antenna is screwed on.
- **No sound on the test alert:** turn the phone's media volume up, and check that the speaker button at the
  top of the page is lit. A phone on silent still buzzes.
- **The light flashes fast for 3 seconds when you plug in:** the self-test failed. Tap **Show log** on the
  page to see why.
- **The page says the firmware is old, or the Dongle never shows up at all:** install the firmware again,
  from Chrome on a computer or the Android phone: **https://opengovernment.io/surveillance/setup/**
  (pick **Dongle**, then **Install firmware**).

## iPhone or iPad

No browser on an iPhone or iPad can reach a USB device, so the Dongle talks to it over Bluetooth instead.
That has to be switched on once, from a computer or an Android phone, and it gives you a six-digit PIN.
If your Dongle came with a PIN, it is already on:

1. Install **Bluefy** from the App Store (a free browser that can use Bluetooth).
2. Plug the Dongle into the iPhone (it only takes power from it), or into a power bank.
3. In Bluefy, open **https://opengovernment.io/surveillance/viewer/**, pick **Drive** and tap **Connect**.
   Pick the device in the list (it has no name) and type the PIN when asked.

No PIN? Follow section 5.1 of the [full Dongle guide](dongle.md). An iPhone can't buzz from a web page, so
there you get the sound and the light only.

## When you want more

- **Staying in one place?** Pick **Sentinel** on the start screen: after 3 minutes of learning what is
  around, it alerts on every new device that turns up.
- **Find the device that alerted:** tap it in the list, then **Locate**. The beeps speed up as you get closer.
- **Change what alerts, or turn the light off:** the gear button at the top of the viewer.
- **Give it a name, or share your camera finds with the public map:**
  **https://opengovernment.io/surveillance/setup/** (sharing is off until you turn it on there).
- **Everything else**, including what each button does: the [full Dongle guide](dongle.md).
