"""Where a reading came from.

Readings carry a free-text `source` ("manual", "app", ...). Two values mean "read from the
phone's health store, which a watch writes into" and are special:

  health_connect   Android Health Connect (Samsung Health, Mi Fitness, Zepp, Garmin ... write here)
  healthkit        Apple HealthKit (Apple Watch writes here)

Rules that follow from that:
  * Sending one requires an active device connection, i.e. the user's explicit consent
    (see routers/devices.py).
  * For metrics that would otherwise be counted twice (STEPS and SLEEP below), a day that
    has device data uses only the device data in daily reports; typed-in values stay stored
    and visible in the timeline but do not change that day's number. The same rule is
    written into the daily_health_summary view (migration 0005): keep the two in step.
"""

DEVICE_SOURCES = ("health_connect", "healthkit")
PREFER_DEVICE_METRICS = ("activity.steps", "sleep.duration")


def is_device_source(source: str) -> bool:
    return source in DEVICE_SOURCES
