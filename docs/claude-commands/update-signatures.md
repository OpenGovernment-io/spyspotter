Update the signature database from upstream. Clone (or pull) the repos listed in SOURCES in
tools/import_signatures.py into ../upstream as owner_repo. Check each repo's LICENSE for changes. Run
`python tools/import_signatures.py --upstream ../upstream` and report any commit drift. If upstream moved,
show a summary diff of signatures.json (added/removed/changed by category), then regenerate the header
with tools/gen_signatures.py and run the host tests. Do not bump pinned commits without my approval.
