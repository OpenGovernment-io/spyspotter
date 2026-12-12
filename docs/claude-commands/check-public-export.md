Review `tools/spy.py export-public` / `export-osm` (and `exporters.public_clusters`) and any changes in this session against hard rule 5 in CLAUDE.md.
Confirm the output can never contain: the carrier's track, timestamps finer than a month, MACs or other
identifiers, any category outside FLOCK/ALPR/ACOUSTIC/CRIME_CENTER/ROADSIDE, or Rayhunter/IR/RF/ultrasonic
records. Run it against synthetic data in a temp SPY_HOME (or pass docs/examples/sample.jsonl plus extra SSDF lines) (including a TRACKER and a BODYCAM record) and
show the resulting GeoJSON properties. Report any leak with file and line.
