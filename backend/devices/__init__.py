"""Devices: a person's own browser or computer, paired to MIZAN (docs/devices.md).

``store`` keeps the pairing codes and each person's paired devices, ``channel`` sends
one typed step to a connected device and waits for its answer, and ``socket`` is the
``/ws/devices`` connection a device keeps open. Nothing here imports the others'
users: a tool (``my_browser``, ``my_computer``) asks ``channel`` for a step.
"""
