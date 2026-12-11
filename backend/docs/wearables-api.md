# Watch data: how the app talks to the API

Watches write into the phone's health store through their own app (Samsung Health, Mi Fitness,
Apple Health). The app reads from the store (Android **Health Connect**, iOS **HealthKit**) with
the user's permission and posts it here. The API never talks to a watch.

`source` is `health_connect` on Android and `healthkit` on iOS. Nothing else.

## 1. Ask for consent, then connect

Show the consent screen (what is read, why, that it can be turned off and erased). Only after
"Agree", ask the OS for permission, then tell the API:

```
PUT /api/devices/health_connect
{ "consent": true, "scopes": ["steps", "sleep", "resting_heart_rate"], "consent_version": "1" }
```

scopes: `steps`, `sleep`, `heart_rate`, `resting_heart_rate`, `spo2`. Ask the OS only for what you list.
`GET /api/devices` shows state and `last_sync_at`. Until connected, `POST /api/observations` with
this source returns **403 `device_not_connected`**.

## 2. Send readings (POST /api/observations, up to 1000 per call)

Use a **stable `reading_id`** so re-syncing updates instead of duplicating.

Steps, one total per local day (send again as the day grows; use the platform's aggregate, which
already removes phone-vs-watch duplicates):
```json
{ "reading_id": "steps:2026-11-16", "source": "health_connect", "timezone": "Europe/Amsterdam",
  "measured_at": "2026-11-16T00:00:00+01:00", "measured_until": "2026-11-16T23:59:00+01:00",
  "values": [{ "metric": "activity.steps", "value": 8421 }] }
```

Sleep, one reading per sleep session; `value` is hours asleep. It is dated by the **end** of the
session (the morning the person woke up), in the given timezone:
```json
{ "reading_id": "sleep:<session id from the store>", "source": "health_connect",
  "timezone": "Europe/Amsterdam",
  "measured_at": "2026-11-16T23:10:00+01:00", "measured_until": "2026-11-17T06:40:00+01:00",
  "values": [{ "metric": "sleep.duration", "value": 7.5 }] }
```

Heart rate: do **not** send every sample. Send one `heart.rate.resting` per day, or a nightly
average as `heart.rate`. SpO2: `spo2` (%), nightly average.

Limits: steps ≤ 200000, sleep ≤ 24 h, heart rate ≤ 300, resting ≤ 200, SpO2 ≤ 100;
`measured_until` cannot be before `measured_at`. Outside that the API answers 422.

## 3. What the daily numbers do

For **steps and sleep**, a day that has watch data uses only the watch data; typed-in values stay
stored and visible in the timeline but are not added on top. Other metrics keep averaging every reading.

## 4. Disconnect

`DELETE /api/devices/health_connect` stops imports. Add `?delete_data=true` to also erase everything
imported from that source (typed-in data is never touched). Offer both choices in the UI.

## Things the app must handle

- Data is **not real time**: the brand app syncs to the store when the watch connects over Bluetooth.
  Sync when the app opens and on a schedule; never promise live values.
- iOS hides whether a *read* permission was granted. "No data came" must be a friendly empty state, not an error.
- Health Connect: reading while the app is closed needs `READ_HEALTH_DATA_IN_BACKGROUND`; data older than
  30 days needs `READ_HEALTH_DATA_HISTORY`. Both are declared in the Play Console Health apps form, with a
  justification for every permission requested.
- Health Connect does not exist on iPhone, so a Xiaomi watch on an iPhone is not supported until tested.
