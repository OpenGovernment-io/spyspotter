# PlatformIO extra script for the scanner envs: refuse `-t uploadfs`.
# data/ holds the bridge's sound clips; writing that image to a scanner would wipe its LittleFS
# (the Mini/Logger detection log). Clips go on the bridge: pio run -e pro_bridge -t uploadfs
Import("env")  # noqa: F821  (provided by PlatformIO/SCons)


def _refuse(*_args, **_kwargs):
    print("uploadfs is for the bridge envs (pro_bridge, sweep_bridge): on a scanner it would erase the log.")
    env.Exit(1)  # noqa: F821


env.AddPreAction("uploadfs", _refuse)  # noqa: F821
env.AddPreAction("buildfs", _refuse)  # noqa: F821
