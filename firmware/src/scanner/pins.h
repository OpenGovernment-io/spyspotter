#pragma once
// Pin plans per tier (docs/PROTOTYPES.md).
//
// Logger / Pro / Sweep scanner (BOARD_FIREBEETLE, set in platformio.ini): DFRobot FireBeetle 2 ESP32-C5-U
// (DFR1287). It has a PH2.0 battery plug and charger, so nothing is soldered to battery pads. Pins are
// GPIO numbers; the comment after each is the board's printed label. Board-owned pins: IO0 switches the
// 3V3_C header pin (unused: everything runs from the always-on 3V3 pin), IO1 reads the battery through a
// 1 M / 1 M divider, IO15 = onboard LED, IO28 = BOOT button (D9), IO13/14 = USB. C5 strapping pins on
// its header: IO7 (D11, JTAG source, no pull: SD CS there, the module's pull-up holds it high), IO25
// (MISO: SDIO edge, the SD card leaves it alone while deselected), IO26/IO27 (D3/D6) and IO28: left free.
// Source: DFRobot's DFR1287 schematic + dimension drawing V1.0 (header order) and the Arduino-ESP32
// variant dfrobot_firebeetle2_esp32c5. Nothing here has run on a FireBeetle yet.
//
// Mini / Dongle / pro_scanner_s3 (BOARD_XIAO): XIAO D-pins. C5 strapping pins on the XIAO header: D2 =
// GPIO25 (SDIO edge, floating default) and D3 = GPIO7 (JTAG source, no internal pull: never leave
// floating). Boot mode is GPIO28 (BOOT button), not on the header. The XIAO plan for Pro/Sweep is kept
// for the S3 scanner and the carrier board draft (hardware/pcb/carrier/carrier.py reads it).
#include "tier.h"

#if defined(BOARD_FIREBEETLE)
  #define PIN_BAT_ADC   1    // battery / 2 (board divider); readBatteryMv() in main.cpp
  #define BAT_DIVIDER   2
  #define PIN_I2C_SDA   9    // SDA
  #define PIN_I2C_SCL   10   // SCL
  #define PIN_GPS_TX    11   // TX  -> GPS RX
  #define PIN_GPS_RX    12   // RX  <- GPS TX
  #define PIN_SPI_SCK   23   // SCK
  #define PIN_SPI_MOSI  24   // MOSI (printed MO)
  #define PIN_SPI_MISO  25   // MISO (printed MI)
  #define PIN_SD_CS     7    // D11
  #if defined(TIER_LOGGER)
    #define PIN_BUZZER  8    // D2
    #define PIN_BUTTON  3    // A2
    #define PIN_LEDS    6    // D12
  #elif defined(TIER_PRO) || defined(TIER_SWEEP)
    #define PIN_LINK_TX 4    // A3 -> C3 D7
    #define PIN_LINK_RX 5    // A4 <- C3 D6
    #if defined(TIER_PRO)
      #define PIN_LEDS  6    // D12
    #else
      #define PIN_CC1101_CS 8   // D2: CC1101 shares the SPI bus with the SD card
    #endif
  #else
    #error "BOARD_FIREBEETLE is for the logger, pro and sweep scanners"
  #endif
#elif defined(TIER_MINI)
  #define PIN_BUZZER  D0
  #define PIN_BUTTON  D1
  #define PIN_LEDS    D4   // D2/D3 are strapping pins: left free
#elif defined(TIER_DONGLE)
  // Nothing on the header. The board's own light and BOOT button do the Mini's jobs. Don't hold BOOT while
  // plugging in: that starts the chip's firmware loader instead of the scanner.
  #define PIN_BUTTON   BOOT_PIN      // GPIO28
  #define PIN_USER_LED LED_BUILTIN   // GPIO27, yellow "L"
  #define USER_LED_ON  LOW           // unconfirmed: other XIAOs light theirs on LOW. If it shines while idle, flip this.
#elif defined(TIER_LOGGER)
  #define PIN_BUZZER  D0
  #define PIN_BUTTON  D1
  #define PIN_LEDS    D2
  #define PIN_SD_CS   D3
  #define PIN_I2C_SDA D4
  #define PIN_I2C_SCL D5
  #define PIN_GPS_TX  D6
  #define PIN_GPS_RX  D7
  #define PIN_SPI_SCK D8
  #define PIN_SPI_MISO D9
  #define PIN_SPI_MOSI D10
#else  // pro / sweep scanner
  #define PIN_LINK_TX D0   // -> C3 D7
  #define PIN_LINK_RX D1   // <- C3 D6
  #if defined(TIER_PRO)
    #define PIN_LEDS  D2
  #else
    #define PIN_CC1101_CS D2   // sweep: CC1101 shares the SPI bus with the SD card
  #endif
  #define PIN_SD_CS   D3
  #define PIN_I2C_SDA D4
  #define PIN_I2C_SCL D5
  #define PIN_GPS_TX  D6
  #define PIN_GPS_RX  D7
  #define PIN_SPI_SCK D8
  #define PIN_SPI_MISO D9
  #define PIN_SPI_MOSI D10
#endif

#define GPS_BAUD 38400   // BE-180: listings disagree (9600 vs 38400). Verify on first boot.
