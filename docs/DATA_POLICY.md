# Data policy

**On the device:** each detection is written as an SSDF record ([DATA_FORMAT.md](DATA_FORMAT.md)) to the microSD card (flash on the Mini and Dongle): time, GPS position, detection type, signal strength, and the broadcast identifiers of the detected equipment (`target`: MAC, network or device name).

**Every other device** (firmware 0.11.0): the device also logs the other Wi-Fi and Bluetooth devices it hears, one private `DEVICE` record per device per 10 minutes (address, name or network, signal strength, time and position), so the owner can see everything around them. That includes bystanders' phones, headphones and watches. These records never alert, are never published or uploaded by contributors, and phones' random Wi-Fi probe addresses are left out. Turn it off by unticking "Other nearby device" under Log on the settings page.

**A phone's location (Dongle, Mini):** these two have no GPS. If you tick "send my location to the device" on the viewer page, the page sends the phone's (or computer's) position and clock to the device over the USB cable every few seconds, and the device writes them into its own records, marked `location.source: "host"`. The box is off each time the page opens, the page sends this nowhere else, and the device stops using a position about 20 seconds after the page stops sending it.

**Upload:** batches are encrypted on the device with a public key (libsodium sealed box). The server stores only ciphertext; only the project's offline private key can read it. A nightly archive copy protects against deletion with a stolen upload password.

**Sending from the viewer page or a device** ([CONTRIBUTE.md](CONTRIBUTE.md)): the viewer page's "Send finds to the project" button and a Pro or Sweep with a contributor account send the same thing as the upload page, and nothing more: fixed-infrastructure records that have a position, sealed and signed. The page asks first each time. A device with an account keeps those records in a plain file on its SD card until they are sent, and holds the account key in its settings.

**Contributors** ([CONTRIBUTE.md](CONTRIBUTE.md)): anonymous accounts are a key pair made on the contributor's computer, with no e-mail or password. Only fixed-infrastructure records with a position are sent, sealed to the project key and signed by the account. The server keeps ciphertext and sees the uploader's IP address. The leaderboard publishes only a chosen name, a short fingerprint tag and a count of confirmed finds, never areas, routes or dates per contributor. Contributors can stay unlisted.

**Published (public map):** approximate locations (about 100 m) of fixed infrastructure only: Flock devices, other license plate readers, acoustic gunshot sensors, crime-center hubs and roadside tracking sensors, with first/last month seen. Published only after visual confirmation. The export tool refuses any other category.

**Never published:** the carrier's route, timestamps finer than a month, MAC addresses or other identifiers, anything about people's own devices (trackers, smart glasses, phones), mobile equipment (body cameras, police radios and vehicle gear, drones), cell-site simulator alerts, IR/RF/ultrasonic sensor readings, and anything inside excluded zones (e.g. around the carrier's home).

**Protecting the log** (firmware 0.7.0): with `seal_log` on, records are encrypted to the owner's public key as they are written, so a lost or seized device does not give up its location history; the device cannot read the log back either. Records are also hash-chained and signed by the device, so later edits show ([DATA_FORMAT.md](DATA_FORMAT.md)). The chain link is removed from records a contributor uploads.

**Baseline mode** records every nearby transmitter's address only as a hash in memory, gone at power-off. Only devices it reports as new are logged, as private `NEW_DEVICE` records that are never published. The same holds for the Zigbee and Thread devices it hears (firmware 0.8.0); up to 32 of their addresses are also kept in memory while it runs.

**Raw logs** include other people's devices that passed nearby (trackers, glasses). Set a retention period and delete raw logs after the public export is made.

**Exports and integrations** ([INTEGRATIONS.md](INTEGRATIONS.md)): CSV, GeoJSON, KML, GPX, WiGLE and rfparty files are private: they contain the route and identifiers. Uploading the WiGLE file to wigle.net publishes MACs; trim it to fixed infrastructure first. Live forwarding (ntfy, MQTT, webhook) leaves out location and identifiers unless the user adds `--share-location` / `--share-identifiers`. The OSM export holds fixed infrastructure only, is for manual review in JOSM, and must never be bulk-uploaded.
