"""Userspace palm filter for the MacBookPro14,1 touchpad (applespi).

The filter is a pure function of the evdev event stream, so the same code
scores recordings offline (tools/replay.py) and will run in the live daemon.
"""
