#pragma once
// Feature flags per prototype tier (docs/PROTOTYPES.md). Exactly one TIER_* is set by platformio.ini.
#if defined(TIER_MINI)
  #define TIER_NAME "mini"
  #define SINGLE_BOARD 1   // this board scans Wi-Fi AND BLE (time-shared)
  #define HAS_LEDS 1
  #define NUM_LEDS 1
  #define HAS_BUZZER 1
  #define LOG_TO_FLASH 1   // ring buffer in LittleFS, USB export
  #define SAMPLES_DEFAULT 0   // pinpoint samples off by default: the flash ring is small (settings.h)
#elif defined(TIER_DONGLE)
  // A bare XIAO ESP32-C5 on a phone's USB-C port: no added parts. The phone powers it, and the viewer page
  // gives it position and clock ({"cmd":"fix"}, lib/common/hostfix.h) and plays the alerts.
  #define TIER_NAME "dongle"
  #define SINGLE_BOARD 1
  #define NUM_LEDS 1
  #define HAS_USER_LED 1   // the board's own single-colour light
  #define LOG_TO_FLASH 1   // same ring buffer as the Mini: still logs on a power bank, with no phone
  #define HAS_BLE_LINK 1   // iPhone: the viewer talks to it over Bluetooth LE (no USB from a web page there)
  #define SAMPLES_DEFAULT 0   // pinpoint samples off by default: the flash ring is small (settings.h)
#elif defined(TIER_LOGGER)
  #define TIER_NAME "logger"
  #define SINGLE_BOARD 1
  #define HAS_LEDS 1
  #define NUM_LEDS 3
  #define HAS_BUZZER 1
  #define HAS_GPS 1
  #define HAS_SD 1
  #define HAS_OLED 1
#elif defined(TIER_PRO) || defined(TIER_SWEEP)
  #if defined(TIER_SWEEP)
    #define TIER_NAME "sweep"
  #else
    #define TIER_NAME "pro"
  #endif
  #define HAS_LINK 1       // scanner <-> bridge UART
  #define NUM_LEDS 3
  #define HAS_GPS 1
  #define HAS_SD 1
  #define HAS_OLED 1
  #define HAS_AUDIO 1      // on the bridge
  #define HAS_IR 1         // on the bridge (ADS1115 ch0)
  #define HAS_RAYHUNTER 1  // on the bridge
  #if defined(TIER_PRO)
    #define LEDS_ON_SCANNER 1
  #else
    #define LEDS_ON_BRIDGE 1
    #define HAS_RF_SWEEP 1 // AD8318 via ADS1115 ch1 (bridge)
    #define HAS_SUBGHZ 1   // CC1101 on the scanner's SPI bus, receive-only
    #define HAS_ULTRASONIC 1 // INMP441 on the bridge
  #endif
#else
  #error "Set one of TIER_MINI, TIER_DONGLE, TIER_LOGGER, TIER_PRO, TIER_SWEEP"
#endif

// Features a tier doesn't have are 0, so code can also test them in plain C++ (e.g. in the setup "hello").
#ifndef HAS_GPS
  #define HAS_GPS 0
#endif
#ifndef HAS_SD
  #define HAS_SD 0
#endif
#ifndef HAS_OLED
  #define HAS_OLED 0
#endif
#ifndef HAS_LINK
  #define HAS_LINK 0
#endif
#ifndef HAS_SUBGHZ
  #define HAS_SUBGHZ 0
#endif
#ifndef HAS_BLE_LINK
  #define HAS_BLE_LINK 0   // Dongle only for now (Daniel, 2026-11-18: no firmware work on the other models)
#endif
#ifndef HAS_RAYHUNTER
  #define HAS_RAYHUNTER 0
#endif
