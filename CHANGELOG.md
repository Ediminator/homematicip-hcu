# Changelog

All notable changes to the Homematic IP Local (HCU) integration will be documented in this file.

## 2.11.0 - 2027-01-01

### 🐛 Fixes

- **Correct water units for `HmIP-ESI-IND` and `HmIP-ESI` (#585):** `waterVolume` and `waterFlow` on `ENERGY_SENSORS_INTERFACE_INDUCTIVE_CHANNEL` and `ENERGY_SENSORS_INTERFACE_CHANNEL` are now shown in m³ and m³/h. The switch to L and L/min in `2.1.0`, made for the `HmIP-WSM` watering actuator (#404), had also applied to these channels, so readings were too small by a factor of 1000 (volume). The `HmIP-WSM` keeps L and L/min. See `BREAKINGCHANGES.md`.
- **No more water entities on gas and electricity meters (#585):** energy sensor interface channels only get *Water Volume* and *Water Flow* when the HCU reports `IOptionalFeatureWaterVolume` or `IOptionalFeatureWaterFlow` as supported, and no longer get a *Reset Water Volume* button. Existing surplus entities are removed at the next start.

### ✨ Improvements

- **Virtual HCU devices directly on the integration page (#584):** the HA Entity Bridge now uses config subentries. **Add virtual HCU device** is available on the integration page and in the ⋮ menu of the HCU, and every device is listed by name below its HCU, where it can be edited and deleted directly. Maintenance entities moved to a collapsible section, and App User entries explain right away that the bridge needs a Plugin User or DualBridge. Existing devices are migrated automatically with the same IDs, names, types and entities (config entry version 8). The *Home Assistant Entities → HCU* menu in the options is gone. See `BREAKINGCHANGES.md`.
- **Selectable unit for water flow (#585):** *Water Flow* sensors now use the device class `volume_flow_rate`, so the display unit can be changed in the entity settings.

## 2.10.0 - 2026-12-29

### ✨ Improvements

- **Support `HmIP-WUA` (`UNIVERSAL_ACTUATOR_CHANNEL`) for ventilation and dimming (#573, #575):** added `Platform.FAN` (`HcuFan` with 0 to 100% percentage control, `RestoreEntity` last-speed resume, and serialized commands) for channels configured as `VENTILATION_ACTUATOR`, mapped `DIMMING_ACTUATOR` channels to `HcuLight` (`ColorMode.BRIGHTNESS`, transitions, and companion *Ramp Time* entity), kept switching-group light detection role-aware, and skipped unsupported roles cleanly without losing generic channel entities.
- **Optional alarm code, checked on the server (#574):** a new *Alarm Code* page in the integration options sets a 4 to 12 digit code for the alarm panel. Disarming then needs the code, and arming too if *Code also needed to arm* is on. "Arm home" always needs it when it would lower the protection (from armed away, while arming or while triggered). Home Assistant checks the code inside the entity before anything is sent to the HCU, so a direct `alarm_control_panel.alarm_disarm` action or API call cannot skip it the way it can skip a code in a dashboard card or template panel. Only a salted PBKDF2-SHA256 hash is stored, and it is redacted in diagnostics. After 5 wrong codes the panel is locked for 5 minutes, then 15 and 60 minutes for further rounds; the counters survive a restart or reload, and a call without a code is refused without being counted. Every wrong code fires `hcu_integration_alarm_code_invalid` with the entity, the user and whether the panel is now locked. Changing the code takes effect at once, without a reload. While a code is set, `hcu_integration.send_api_command` is admin-only for calls made by a user (automations are not affected), since a raw command could switch the alarm zones and skip the code. The Homematic IP app and HmIP keypads talk to the HCU directly and are not affected.
- **Support access-authorized switch door openers such as `HmIP-PCBS` and `HmIP-PCBS-BAT` (#562, #569):** map `SWITCH_CHANNEL` entities configured as `DOOR_OPENER_ACTUATOR` (or advertising `IFeatureAccessAuthorizationActuatorChannel`) to `HcuDoorPullLatchButton` (`/hmip/device/control/pullLatch`) plus a deduplicated `HcuDevicePin` text entity, support both PIN-protected and PIN-less access authorization profiles, remove stale `switch.*` registry entries on upgrade, map `switchVisualization: "DOOR_OPENER"` switches to `SwitchDeviceClass.SWITCH`, and silence `Unknown group type` startup warnings for HCU-internal access, profile, and rule groups.

### 🐛 Fixes

- **Preserve `HmIP-DRG-DALI` light and switching group states when the HCU reports `null` (#578, #581):** added `RestoreEntity` and in-memory last-known state caching to `HcuLight` (`is_on`, `brightness`, `color_temp_kelvin`, `hs_color`) and `HcuSwitchingGroupBase` (`HcuLightGroup` and `HcuSwitchGroup`) so lights no longer flip to `off` and switching groups no longer turn `unknown` after Home Assistant restarts, reloads, WebSocket reconnects, or partial `null` updates. Live non-null HCU updates always override cached values, while brand-new light entities with no prior Home Assistant state continue defaulting to `off` (#437).

### 🔧 Technical Improvements

- **CI, test cleanup, and updated lint/type toolchain (#576, #580):** cached the CI virtual environment across runs, trimmed redundant scheduled jobs and duplicate tests, fixed `ruff` `0.17.8` `F402` loop-variable shadowing in `api.py`, upgraded `ruff` to `0.17.8` and `mypy` to `2.5.0`, and capped `habluetooth<10` in `requirements_test.txt` (with a matching Dependabot ignore) while `pytest-homeassistant-custom-component==0.13.375` patches `habluetooth.util.recover_adapter`.

## 2.9.2 - 2026-12-12

### 🐛 Fixes

- **Home Assistant no longer freezes for minutes when the integration reloads (Home Assistant 2026.11+) (#570, #568):** device and group entities built their `DeviceInfo` with item assignment (`device_info["serial_number"]`, `["suggested_area"]`, `["name"]`) and by unpacking another `DeviceInfo` (`**`). Since Home Assistant 2026.11 `DeviceInfo` is a dataclass, and every such access walks the call stack to report the deprecated use. With about 2,000 entities that is roughly 7,700 accesses at ~25 ms each, which blocked the event loop for over three minutes on every reload: Home Assistant did not respond, and the HCU WebSocket timeouts it caused could start the next reload. Every `DeviceInfo` is now built in a single constructor call, which works on all supported Home Assistant releases.

## 2.9.1 - 2026-12-05

### ✨ Improvements

- **Support `UNIVERSAL_DIMMING_CHANNEL` for dimmers such as HmIP-UDI-PB2 (#563, #566):** mapped `UNIVERSAL_DIMMING_CHANNEL` to a dimmable `light` entity (`HcuLight` with `ColorMode.BRIGHTNESS` and transition support) plus its companion *Ramp Time* configuration entity (`HcuConfigRampTime`), and added it to `LIGHT_ACTUATOR_CHANNEL_TYPES` so Homematic IP switching groups containing universal dimmers appear in Home Assistant as dimmable light groups instead of on/off switch groups.

## 2.9.0 - 2026-12-04

### ⚠️ Changes (Alpha HA Entity Bridge)

- **Automatic sensor unit conversion (#555):** bridged sensors reporting in non-default units (for example °F, m/s, mph, kW, Wh, MWh, inches, miles, or seconds/minutes for sunshine duration) now convert automatically to the Connect API target units (°C, km/h, W, kWh, mm, km, integer hours). See `BREAKINGCHANGES.md`.
- **Shading percentage polarity and scaling (#555):** `WINDOW_COVERING` number entities using `%` or a maximum greater than `1.01` now scale and invert Home Assistant percentages (`100` = open, `0` = closed) to Connect API levels (`0.0` = open, `1.0` = closed). Direct `0..1.01` number entities keep their scale unchanged. See `BREAKINGCHANGES.md`.
- **`ENERGY_METER` requires `power` (#555):** new and edited `ENERGY_METER` bridged devices now require a `power` (`CurrentPower`) entity per Connect API 6.6.5. Legacy saved devices missing a required feature are skipped from `DISCOVER_RESPONSE` with a one-time warning instead of risking rejection of the whole discovery payload, and remain editable in the options flow. See `BREAKINGCHANGES.md`.

### ✨ Improvements

- **HCU control for thermostats, window coverings, and heat pumps (#556, #564):** the HA Entity Bridge now handles `CONTROL_REQUEST` commands for `THERMOSTAT` (`setPointTemperature`), `WINDOW_COVERING` (`shutterLevel`, `slatsLevel`), and `HEAT_PUMP` (`climateOperationMode`, `presenceMode`, `heatingTemperatureOffset`, `coolingTemperatureOffset`, `hotWaterBoost`), and marks all three types as controllable. On HCU firmware `1.8.10`, thermostat and window covering controls work live in the Homematic IP app, while plugin heat pumps are accepted for discovery and status display (the app does not yet show interactive controls for them).
- **Direct `climate`, `cover`, and `input_select` entity support (#556):** you can now pick `climate` entities directly for thermostat target temperature, actual temperature, and humidity, `cover` entities directly for shutter and slat levels (with open/close fallback for covers without position control), and `input_select` entities for operation and presence modes alongside existing `number`, `input_number`, `select`, `switch`, and `input_boolean` helpers.
- **Complete bridge form help texts and updated documentation (#557, #564):** added English and German `data_description` help texts for every field in *Edit HA Entity Device* and *Remove HA Entity Devices*, updated *Add HA Entity Device* descriptions for unit conversions, enum values, and controllable features, documented HCU `1.8.10` `HEAT_PUMP` app behavior and permanent exclusion steps, and clarified that `HmIP-WRCR` is a battery-powered rotary wall transmitter rather than an internal-relay actuator (#184).

### 🐛 Fixes

- **Inclusion, exclusion, and automatic unreachable state (#554):**
  - `INCLUSION_EVENT` now answers with a single unsolicited `STATUS_RESPONSE` carrying current states for all known included devices so newly included or restarted bridged devices report accurately right away.
  - `EXCLUSION_EVENT` removes excluded devices from active status reporting and clears stale repair issues until re-included, while keeping pending `onTime` auto-off timers running fail-safe.
  - `maintenance` is declared on every bridged device and `maintenance.unreach` automatically flips to `true` while required entities are unavailable or missing, then clears to `false` on recovery.
- **PM1 feature type accepted by HCU `1.8.10` (#564):** changed `HA_FEATURE_PM1` from `particulateMassOne` (the typo in Connect API 1.0.1 section 6.7.19's example) to `particulateMassConcentrationOne` (section 6.6.6), fixing `DISCOVER_RESPONSE` rejections whenever a PM1 sensor was bridged.
- **Skip spurious reloads on HA Entity Bridge device and group events (#564):** in DualBridge and App User modes, assigning, renaming, or removing a bridged virtual device in the Homematic IP app no longer triggers an integration reload on the follow-up `DEVICE_REMOVED`, `DEVICE_CHANGED`, room `GROUP_CHANGED` (bridge-only channel updates), bridge-only `GROUP_REMOVED`, or reconnect removal diff, keeping `_excluded_hcu_ids` intact while real and mixed device/group changes still reload as before.
- **Special values, range clamping, enums, `ColorTemperature` bounds, and `NaN` safety (#555):**
  - Handles Connect API special control values cleanly: `dimming` `1.01` (ignore) and `1.005` (restore last brightness, including separate `on_off` + `brightness` entities), `colorTemperature` `10050`/`10100` (no-op) and `10150`/`10200` (`FEATURE_NOT_SUPPORTED`), and `color` `360`/`361` hue and `1.005`/`1.01` saturation.
  - Clamps sensor and target values to Connect API ranges, validates enum values case-insensitively (`AUTO`/`COOLING`/`HEATING`, `AWAY`/`DEFAULT`/`HOME`/`NORMAL`/`VACATION`, `DARKER`/`LIGHTER`), exposes `minimalColorTemperature` and `maximumColorTemperature` on color-temperature lights, wraps hue via `% 360` in both the bridge and native HCU lights, and drops booleans and non-finite floats (`NaN`/`inf`) safely.

### 🔧 Technical Improvements

- **Expanded HA Entity Bridge test suite and updated linter (#554, #555, #556, #557, #560, #561, #564):** expanded the test suite to `3,188` passing tests (`0` missed statements, `99.29%` combined statement and branch coverage) covering live-verified HCU `1.8.10` DualBridge bridge flows, and updated `ruff` to `0.17.6`.

## 2.8.1 - 2026-11-19

### 🐛 Fixes

- **Fix user message actions on unique-plugin-ID entries (#558):** `create_user_message_request` now sends the entry's configured `pluginId` (required by Connect API 2.3) instead of always sending the plain `PLUGIN_ID`, fixing `NOT_ALLOWED` rejections on entries paired with a unique plugin ID (developer mode or `2.2.0-beta2`..`2.2.0`). `delete_user_message_request` sends the entry's own `pluginId` first, runs the legacy plain-ID delete as a best-effort `DEBUG`-logged fallback (caching `NOT_ALLOWED` so subsequent deletes send only one frame), and preserves own-ID errors over fallback errors.
- **Keep `delete_user_message_request` idempotent for already-absent messages (#558):** deleting a user message that is no longer present on the HCU (`success: false` with no error code or message) now succeeds without breaking automations, while malformed responses, errors carrying a code or message, timeouts, disconnects, and `create_user_message_request` failures continue raising errors.
- **Accurate `NOT_ALLOWED` error text and logging for user messages (#558):** `create_user_message_request` and `delete_user_message_request` now render `NOT_ALLOWED` as *"the HCU did not allow this request for the plugin (NOT_ALLOWED)"* (German: *"die HCU hat diese Anfrage für das Plugin nicht zugelassen (NOT_ALLOWED)"*) instead of telling DualBridge/Plugin users to switch to App User or DualBridge mode, and `delete_user_message_request` now logs errors consistently with `create_user_message_request`.

## 2.8.0 - 2026-11-16

### ⚠️ Changes

- **Connectivity sensor reports *Disconnected* on unreachable battery devices (#539):** when a device reports `unreach: true` while the HCU itself is connected, its *Connectivity* binary sensor now stays available and turns `off` (*Disconnected*) instead of `unavailable` (all other entities of that device still turn `unavailable`). Update automations that previously triggered on `to: "unavailable"` for the connectivity sensor to trigger on `to: "off"` instead. See `BREAKINGCHANGES.md`.
- **Upfront input validation on all 11 actions (#538):** action calls with unknown, missing, or out-of-range fields now fail Home Assistant schema validation before anything is sent to the HCU.
- **User message actions wait for the HCU response and report errors (#549):** `create_user_message_request` and `delete_user_message_request` now wait up to 10 seconds per request for `CREATE_USER_MESSAGE_RESPONSE`, `DELETE_USER_MESSAGE_RESPONSE`, or `ERROR_RESPONSE` instead of returning right after sending. Rejected or timed-out calls, as well as calls on App-User-only entries (`user_message_requires_plugin_user`), now raise translated errors.
- **Silent no-ops now raise translated errors (#546):** pressing a door latch button without a stored client ID or PIN profile authorization, and setting a room temperature while cooling is active and blocked for that room, now raise translated errors instead of silently returning. Add `continue_on_error: true` in scripts or automations if subsequent steps should still run.

### ✨ Improvements

- **Re-authentication prompt when the HCU rejects a saved token (#543):** when the HCU answers a saved token with an explicit credential rejection (`401`/`403` handshake, REST `401`/`403`, or `INVALID_AUTHORIZATION`), Home Assistant now opens a *Re-authentication required* dialog (`reauth_confirm`) that renews credentials while preserving devices, entity IDs, `unique_id`, and options. Transient network drops, timeouts, `5xx`, and `CLIENT_ACCESS_DENIED` continue retrying automatically without opening the dialog.
- **Optional HCU selector on home-wide actions (#545):** `set_rule_state`, `activate_vacation_mode`, `activate_eco_mode`, `deactivate_absence_mode`, `send_api_command`, `set_cooling_mode`, `create_user_message_request`, and `delete_user_message_request` now accept an optional `config_entry_id` field (**HCU** picker in the UI). When omitted with two or more loaded HCUs, the first loaded HCU is used and a `WARNING` logs which entry ran.
- **Translated entity command errors and optimistic-state rollback (#546):** failed climate, cover, light, and watering commands now show translated errors instead of generic `"unknown error"` messages and roll back optimistic UI state cleanly (including overlapping cover commands and concurrent climate group updates).
- **Field help texts in setup, reconfigure, and options dialogs (#548):** added English and German `data_description` helper texts across 13 setup, reconfigure, and vacation-mode fields and removed 4 unused `auth_port` and `websocket_port` strings.
- **Marketplace category and Home Assistant 2026.11 install guide (#540):** added `categories` and `loggers` to `manifest.json`, cleaned up `hacs.json`, and updated `README.md` with Marketplace and pre-release steps.

### 🐛 Fixes

- **Do not resend non-idempotent commands after transport timeouts (#536):** in Plugin User mode, impulse actions (such as garage doors, door latches, chimes, and party mode), timed switch/watering/dimmer commands, and siren test-signal starts are sent at most once when the WebSocket reply times out or drops, while siren stop commands remain retryable.
- **Abort reconfigure when the new host belongs to a different HCU (#537):** changing the HCU IP or hostname in **Reconfigure** now verifies the remote HCU identity via a passive check client and aborts with `different_hcu` or `cannot_verify_hcu` instead of overwriting the entry and deleting existing devices.
- **Keep WebSocket events arriving during REST state snapshots (#544):** in App User and DualBridge modes, state updates arriving on the WebSocket while `getCurrentState` is loading over REST are buffered and replayed in arrival order onto the snapshot so recent device changes are not overwritten.
- **Forward user message responses in DualBridge mode (#549):** DualBridge's port `9001` listener now processes `CREATE_USER_MESSAGE_RESPONSE` and `DELETE_USER_MESSAGE_RESPONSE` frames and cleans up pending user-message futures on disconnect.
- **Readable coordinator logs and repair reasons on empty-message exceptions (#552):** exceptions whose message is empty (such as `TimeoutError()`) now log their exception class name instead of a blank reason across WebSocket disconnect/retry logs, reconnect state refreshes, setup failure repair issues, and `UpdateFailed` errors.

### 🔧 Technical Improvements

- **Static schema typing for Home Assistant 2026.8+ (#550):** aligned `config_flow.py` and `device_trigger.py` static annotations with `probatio.Schema` and `DeviceAutomationTriggerProtocol` while preserving runtime `voluptuous` compatibility for Home Assistant `2026.8` and `2026.9`, shrinking `mypy-baseline.txt` from 20 entries to 1.
- **Branch coverage gate and regression suite (#547, #551):** enabled `[tool.coverage.run] branch = true` in CI, expanded the test suite to `1,991` passing tests (`0` missed statements, `99.22%+` combined statement and branch coverage), and updated `ruff` to `0.17.4`.

## 2.7.2 - 2026-11-13

### ⚠️ Changes

- **Siren entity only in App User and DualBridge mode (#516, #534):** the HCU sounds alarm sirens only through its test signal requests, and it rejects those requests from plugins. Plugin User entries therefore no longer get a `siren` entity (it never made a sound there); switch the entry to DualBridge via **Reconfigure** to get the siren. See `BREAKINGCHANGES.md`.

### 🐛 Fixes

- **Alarm sirens sound from Home Assistant (#516, #534):** `siren.turn_on` now plays the acoustic and optical signal of the alarm group through the HCU's test signal requests instead of switching the group silently, and `siren.turn_off` stops both.
  - `tone` selects one of the acoustic signals; without it, the signal configured on the group in the Homematic IP app is used.
  - `duration` (seconds) sets when Home Assistant sends the stop signal; without it, the group's alarm duration is used (three minutes if none is set). Because the HCU plays its built-in preview signal rather than a full intrusion alarm, the acoustic tone usually ends on its own after a few seconds while the optical signal keeps flashing until stopped.
  - The stop time and whether an optical signal was started survive a Home Assistant restart or integration reload, and a failed automatic stop is retried up to six times.
  - If **User rights** is enabled in the Homematic IP app, the Home Assistant app user needs the **Normal user** or **Administrator** role (`Settings -> User management -> User overview`).
- **One reload after an HCU address change (#533):** setting up an already configured HCU at a new address now lets the entry's update listener schedule the reload instead of reloading twice and logging a Home Assistant 2026.12 deprecation warning.

## 2.7.1 - 2026-11-11

### ⚠️ Changes

- **Entities are unavailable while the HCU connection is down (#525):** during an HCU restart, a firmware update or a network outage, the entities of the integration now show as unavailable instead of their last value, as the documentation already described. After the reconnect they come back as soon as the complete state is loaded again, with the values that changed in the meantime. Automations that trigger on `unavailable`, or on a change away from it, now fire during outages. The *Use Internal On-time* switches and *Ramp Time* numbers stay available: they are settings stored in Home Assistant, not HCU state.

### ✨ Improvements

- **Port 9001 is checked during setup (#520):** Plugin User and DualBridge setup now check that the HCU accepts connections on port 9001 before the integration is added. If it does not, a new step explains how to turn on *Expose the Connect API WebSocket* in the HCU web interface, and to turn it off and on again with an HCU restart if it is already on, and then checks again. Before, setup reported success and the integration kept failing to connect.

### 🐛 Fixes

- **Motion and person detection on HmIP cameras (#501, #502, #504):** the HmIP-CO reports motion in `motionDetectedByCamera`, so its *Motion* sensor stayed unknown. It now gets a *Camera Motion* sensor instead, and cameras with AI person detection such as the HmIP-CODB-A get a *Person Detected* sensor. Battery motion detectors keep their *Motion* sensor, also when it is briefly unknown after an HCU restart. The unused *Motion* entity of an existing HmIP-CO is removed from Home Assistant.
- **SGTIN as printed on the label (#520):** App User and DualBridge setup ignore dashes, spaces and lower-case letters in the SGTIN. Before, an SGTIN typed with the dashes from the label was accepted by the HCU, but the system button press was never confirmed and setup timed out after 60 seconds. A value that cannot be an SGTIN now gets an error right away. The first dialog also says to click OK before pressing the system button, because the connection request is only sent on OK.
- **`play_sound` without volume or duration (#527):** the action failed when volume or duration was left empty, for example in the action editor. It now uses the documented defaults (volume 1.0, duration 5 seconds).
- **Device and area targets in actions (#527):** `play_sound`, `activate_party_mode` and `switch_on_with_time` now accept devices, areas, floors and labels as targets. Of the entities found that way, only entities of this integration that support the action are used. Before, these targets always failed with "no entity specified".
- **HA Entity Bridge reports failed commands (#526):** when the HCU or the Homematic IP app controls a bridged Home Assistant device and the command fails, the HCU is now told so, with an error code (`CONTROL_REQUEST_FAILED`, `UNKNOWN_DEVICE` or `FEATURE_NOT_SUPPORTED`) in the format of Connect API 6.3.3. Before, every command was reported as successful.
- **No PINs or tokens in debug logs (#528):** lock PINs, activation keys and tokens are masked as `**REDACTED**` in debug logs, so logs can be shared in issues safely. The requests sent to the HCU are unchanged.

### 🔧 Technical Improvements

- **Release zip for HACS (#524, #529):** each release gets a `hcu_integration.zip` that HACS and the Home Assistant Marketplace install, and the README shows download and installation badges. The release workflow checks that the tag, the `manifest.json` version and the zip match before the zip is uploaded, and `hacs.json` hides the default branch, which has no zip.
- **Test dependencies updated (#530):** `pytest-homeassistant-custom-component` 0.13.375, ruff 0.17.3 and mypy 2.4.1.

## 2.7.0 - 2026-11-06

### ✨ Improvements

- **Thermostat temperature offset:** radiator and wall thermostats get a `number` entity *Temperature Offset* (-3.5 to +3.5 °C, step 0.5), the correction the thermostat adds to its measured temperature. Until now it could only be set in the Homematic IP app. It lets an automation align a thermostat with an external thermometer.
- **Siren:** each alarm group with an alarm siren such as the HmIP-ASIR (for example "Indoor Sirene") gets a `siren` entity. It turns the group's alarm signal on or off, optionally for a duration that Home Assistant ends by turning the siren off again. Tone, light and the maximum duration are set on the group in the Homematic IP app. Smoke detectors in the group do not sound when the siren is turned on: the HCU only sounds them during a real intrusion alarm (see the alarm docs).
- **Operation lock:** devices with an operation lock, such as radiator thermostats, get a config switch *Operation Lock* that locks the buttons on the device (child lock).
- **Valve state:** radiator thermostats get a diagnostic sensor *Valve State* that shows the valve's adaption state, for example *Adaption done* or *Adjustment range too big*. Until now these errors were only visible in the Homematic IP app.
- **Room settings:** each room (heating group) gets config numbers for *Boost Duration*, *Window Open Temperature*, *Minimum Temperature* and *Maximum Temperature*, which could only be set in the Homematic IP app so far.
- **Clearer HCU error messages and `DEVICE_BUSY` retry:** Connect API `errorCode` responses on both the Plugin WebSocket and App User REST channel are now parsed and shown as translated Home Assistant errors in English and German (for example unreachable device, busy device, firmware update in progress, cooling or alarm conflicts, invalid PIN or permissions, and rejected requests). Commands that fail with transient `DEVICE_BUSY` are automatically retried once after a short delay.
- **Garage door drive light:** a garage door module whose door channel has the role `GARAGE_DOOR_WITH_LIGHT` (for example HmIP-MOD-HO with a Hörmann drive) gets a `light` entity *Light* next to the cover. It switches the drive light on and off, as in the Homematic IP app (#508).

### 🐛 Fixes

- **App User SGTIN validation during setup (#506):** fresh App User and DualBridge setup now requires the 24-character HCU SGTIN upfront and reports a field-specific error when the SGTIN is missing or rejected by `/hmip/auth/connectionRequest`, instead of sending an empty SGTIN and showing a generic connection failure.
- **Lock error classification:** `INVALID_REQUEST` responses on door locks and openers are no longer misreported as missing user access permissions.
- **Rejected requests in Plugin User mode fail at once (#516):** when the HCU rejects a request on the Plugin WebSocket (for example `NOT_ALLOWED` for a path plugins may not use), the command now fails right away with a translated error. Before, it waited for three timeouts of 10 seconds each and logged an empty reason.
- **Alarm signal test selects (#516):** the acoustic and optical test signal selects are only created in App User and DualBridge mode, because the HCU rejects these requests from plugins, and only for alarm groups with an alarm siren. Alarm groups with only smoke detectors no longer get a siren or test signal entities that did nothing.
- **Device class for brand and flush-mount shutter actuators:** HmIP-BROLL (`BRAND_SHUTTER`) and HmIP-FROLL (`FULL_FLUSH_SHUTTER`) covers had no device class; they are now shown as shutters, as with the cloud integration. HmIP-FBL (`FULL_FLUSH_BLIND`) is a blind like HmIP-BBL, or a shutter without slats. Voice assistants such as Alexa now get the right device type.
- **Name of the HmIP-ESI usage counter:** a counter of type `ENERGY_COUNTER_USAGE_SINGLE_TARIFF` (single-tariff usage, for example with the ES-IEC sensor) was called "Energy Counter One" / "Energiezähler 1", while the feed-in counter on the same channel got a descriptive name. It is now called "Energy Usage" / "Energieverbrauch". The entity ID stays the same; only an entity you have not renamed shows the new name.
- **Diagnostic entities disabled by default on HmIP-FALMOT and DIN rail devices (#507):** on device types whose unused channels are disabled by default (for example HmIP-FALMOT-C12, HmIP-DRSI4 or HmIP-MOD-OC8), every entity on a used channel was enabled, including diagnostics that are disabled by default on all other devices (*Operation Days*, *RSSI Peer*, *Device Overheated*, *Duty Cycle Limit* and others). They now keep their own default. Entities that already exist in Home Assistant keep their current enabled or disabled state.

## 2.6.2 - 2026-11-05

### 🐛 Fixes

- **No deprecation warnings for thermostats on Home Assistant 2026.11:** Home Assistant 2026.11 renamed the temperature members of climate entities (`native_temperature_unit`, `native_current_temperature`, `native_target_temperature`); the old names stop working in 2027.11. The heating groups now use the new names, so the three warnings at startup are gone. Older Home Assistant releases keep working.
- **Indoor siren test signals on Home Assistant 2026.11:** the two selects for the acoustic and optical test signal of the indoor siren were not created ("Error adding entity None for domain select", `'DeviceInfo' object has no attribute 'copy'`). Since 2026.11 Home Assistant's `DeviceInfo` no longer has `copy()`; the integration no longer calls it.

## 2.6.1 - 2026-10-22

### ⚠️ Changes

- **Failed commands report an error:** when the HCU rejects a command or cannot be reached, switching, dimming, valves, buttons, selects, climate presets and party mode, alarm arming and locks now show an error and stop the automation or script, as Home Assistant expects. Before, the failure was only logged and the action finished as if it had worked. Add `continue_on_error: true` to an action if your automation should keep running.

### ✨ Improvements

- **Vacation mode on thermostats:** while the home-wide vacation mode is active, every room thermostat shows the preset `away`. The HVAC mode stays `auto`, because the HCU keeps the rooms in automatic mode and only lowers the temperature.
- **New HCU address:** when Home Assistant finds a configured HCU on the network at a new IP address, it shows a discovery card. After you confirm it, the integration uses the new address and reconnects; nothing has to be reconfigured. The confirmation is needed because the saved credentials are sent to the new address. An HCU added by IP address is recognized once it was found at that address.
- **Delete devices that are gone from the HCU:** a device that no longer exists on the HCU can be deleted from its device page in Home Assistant (⋮ → Delete). Devices that still exist on the HCU cannot be deleted there.

### 🐛 Fixes

- **Sound files for `play_sound`:** the documented examples (`SOUND_01`, `ALARM_01`) are not accepted by the HCU. The action now offers the valid values (`INTERNAL_SOUNDFILE`, `RANDOM_SOUNDFILE`, `SOUNDFILE_001` to `SOUNDFILE_252`) and rejects other values with a clear error before anything is sent.
- **State after a reconnect:** after the connection to the HCU was lost and restored, changes made in the meantime stayed invisible in Home Assistant until the device changed again. The integration now loads the complete state again after every reconnect, adds devices paired in the meantime (and channels assigned to a room in the meantime), and handles devices removed in the meantime.
- **New devices and groups:** the HCU's `DEVICE_ADDED` and `GROUP_ADDED` events are now handled, so new devices no longer depend on a later change event.
- **Alarm panel:** arming or disarming no longer shows the state `unknown` for a moment when the HCU confirms the new state.
- **Event order:** events that arrive together are handled in the order the HCU sets (by their index), as the Connect API requires.
- **Entities you enabled stay enabled:** some diagnostic entities (for example the smoke detector test timestamps and counters, dirt level and operating days) could be disabled again after an update or restart, although you had enabled them. The integration guessed from the entity registry whether you had changed the entity. This one-time cleanup from 1.21.3 is removed: the integration no longer disables entities in your registry. New entities of these types are still disabled by default.

### 📖 Documentation

- **Known limitations updated:** heating profile names, the Eco preset on room thermostats, and the siren reference are now described as they work today.

## 2.6.0 - 2026-10-21

### ⚠️ Changes

- **Quality scale:** the integration now meets the Home Assistant **Gold** rules, and `manifest.json` declares `gold`. See BREAKINGCHANGES.md for German installations.

### ✨ Improvements

- **Translated entity names:** entity names are translated (English and German), and icons come from `icons.json`. English names do not change. See BREAKINGCHANGES.md for German installations.
- **Diagnostic entities:** "Radio Traffic", the HCU "Duty Cycle" sensor and the raw acceleration values (X, Y, Z, event counter, angle) are shown as diagnostic entities. The HCU sensors ignored their category so far. All of them stay disabled by default.
- **Translated error messages:** errors from actions are shown in the language of Home Assistant (English and German).
- **New devices appear automatically:** devices and groups paired on the HCU, and channels assigned to a room later, get their entities without reloading the integration.
- **Smoke detector inclusion timestamp:** `inclusionTimestamp` on `SMOKE_DETECTOR_CHANNEL` (`HmIP-SWSD` / `HmIP-SWSD-2`) is now exposed as a disabled-by-default diagnostic timestamp sensor (#484).

### 🐛 Fixes

- **Party mode end time:** `end_time` in `hcu_integration.activate_party_mode` was sent to the HCU unchanged, so the documented format `2026-12-24 23:00` was rejected by the HCU. It is now converted to the HCU format, like in `activate_vacation_mode`; the HCU format `2026_12_24 23:00` keeps working. Giving both `end_time` and `duration` is now an error instead of silently using `end_time`, and an end time with a UTC offset is converted to local time for both actions.
- **Smoke detector timestamp and diagnostic entities:** `HcuTimestampSensor` is now registered in discovery so `lastSmokeTestTimestamp`, `lastCommunicationTestTimestamp`, and `inclusionTimestamp` entities are created, `HcuTimestampSensor.native_value` returns a timezone-aware `datetime` object as required by `SensorDeviceClass.TIMESTAMP`, and user-enabled diagnostic entities are no longer re-disabled on reload (#484).

### 📖 Documentation

- **New documentation structure:** the README is shorter, and new pages under `docs/` cover supported devices, entities and actions, automation examples, how the integration works, known limitations and troubleshooting.

## 2.5.0 - 2026-10-19

### ⚠️ Changes

- **Quality scale:** the integration now meets all applicable Home Assistant **Silver** rules, and `manifest.json` declares `silver`.

### 🐛 Fixes

- **Delayed reload after a device change:** if the integration was unloaded or reloaded within 10 seconds of a device change, the pending reload still ran afterwards and could load the integration again. It is now cancelled on unload.
- **Robustness:** a group without a name and malformed events from the HCU no longer stop discovery or event processing.

### 🛠️ Development

- **Parallel updates:** every platform declares `PARALLEL_UPDATES = 0`, as the Home Assistant quality scale (Silver) expects. The HCU pushes state changes, so nothing is polled; behavior does not change.
- **Test coverage:** tests now cover 99% of the integration (up from 65%), and CI fails if coverage drops below 95%.

## 2.4.0 - 2026-10-19

> See [BREAKINGCHANGES.md](BREAKINGCHANGES.md) for changes that may require updating automations or dashboards.

### ⚠️ Changes

- **Entity names follow Home Assistant's naming scheme** (device name + entity name), and the legacy entity name prefix is removed. Entity IDs stay the same. Details in BREAKINGCHANGES.md.
- **Home Assistant 2026.8.0 or newer is required.** The integration already relied on device registry features added in 2026.8; README and HACS metadata now state this, so HACS no longer offers it to older versions.
- **Quality scale:** the integration now meets all applicable Home Assistant **Bronze** rules, and `manifest.json` declares `bronze` (it previously claimed `silver`, which is the next goal).

### 🐛 Fixes

- **Devices with several channels:** channels without a label are numbered again, e.g. "Garden Actuator Switch 1" and "Garden Actuator Switch 2". Before, every channel showed only the device name. This affects switches, lights, covers, locks, sirens, watering valves and button events. Devices with a single channel keep the plain device name.
- **Setup with an HCU that is already configured:** adding the same HCU again with an activation key now stops with "already configured" instead of showing "unknown error".

### 📖 Documentation

- **Removing the integration:** the README now explains how to remove the integration from Home Assistant and HACS, and what to clean up on the HCU.

### 🛠️ Development

- **Config flow tests:** the setup, reconfigure, re-authentication and options flows are fully covered by tests.
- **Coordinator module:** `HcuCoordinator` moved from `__init__.py` to `coordinator.py`, as the Home Assistant quality scale expects.
- **Runtime data:** the coordinator is stored on the config entry (`entry.runtime_data`) instead of `hass.data`, as the Home Assistant quality scale expects.

## 2.3.1 - 2026-10-18

### 🐛 Fixes

- **HA Entity Bridge (alpha) options:** editing a bridged device no longer fails with an error if that device was removed in the meantime; the device list is shown again.
- **Device classes:** switches and covers only use a device class that belongs to their platform. Before, a switch channel on a blind actuator could get the cover class `blind`, and a cover on a plug could get the switch class `outlet`.

### 🛠️ Development

- **Stricter lint rules:** ruff now also checks return statements, exception handling, Home Assistant's security rules and catch-all `except Exception` blocks, the same rule set Home Assistant core uses. The App User WebSocket only falls back to the next port on network errors; other errors are no longer hidden.

## 2.3.0 - 2026-10-18

> See [BREAKINGCHANGES.md](BREAKINGCHANGES.md) for changes that may require updating automations.

### 🚀 New Features & Enhancements

- **Party preset on thermostats:** The `party` preset can be selected again on a heating group. It activates party mode for that room only, at the configured comfort temperature, for 4 hours. Choosing a schedule profile ends it.
- **Comfort temperature when turning heating back on:** Switching a heating group from `off` to `heat` now sets the configured comfort temperature instead of leaving the setpoint at the minimum.
- **Intrusion and safety alarms told apart:** two new binary sensors on the HCU device, "Intrusion alarm" and "Safety alarm", show which alarm is active. The alarm panel still shows `triggered` for both. A new "Acknowledge safety alarm" button acknowledges a safety alarm (water, smoke) without disarming the system. Only created when the security system is set up. (#447)
- **Missing translations and icons:** Added translations for door sensors and firmware update entities, and icons for the identify and door opener buttons and the tilted window sensor.

### 🐛 Fixes

- **Setup failures retry cleanly:** If the HCU cannot be reached during setup, the integration now closes its connections and lets Home Assistant retry, instead of leaving listeners behind.
- **Connection loss logging:** A lost connection is logged once as a warning, retries are logged at debug level, and the reconnect is logged once.
- **Firmware update entities:** Fixed the supported features value of update entities.
- **Device PIN changes no longer reload the integration.**
- **Repair flows:** Fixed an error when a repair issue had no stored data.
- **Cover groups with tilt:** Tilt commands for blind groups now send the current position of the group, as required by the Connect API.
- **HA Entity Bridge (alpha):** Listens only to the bridged entities instead of every state change, uses Kelvin for color temperature (required since Home Assistant removed mireds), and cancels pending auto-off timers when the device is turned off (from the HCU or in Home Assistant), retriggered, or the bridge stops.
- **Diagnostics:** Additional identifiers (client IDs, access point ID, zeroconf name, device PINs) are now redacted, and device serial numbers (SGTINs) are replaced with stable placeholders such as `device_001` everywhere in the file. Devices are looked up within the config entry, which avoids a deprecation warning on Home Assistant 2026.10.
- **Actions with a single entity:** `play_sound`, `activate_party_mode` and `switch_on_with_time` accept `entity_id` as a single string again instead of failing, and report a clear error when no entity is targeted.
- **Climate:** Thermostats update right away when home-wide Eco mode is turned on or off, and show the party temperature as soon as party mode is activated.
- **Alarm panel:** no longer fails to update when a security zone points to a group the integration has not received (yet); that zone counts as inactive.
- **Diagnostics:** now include the functional home settings (for example the intrusion and safety alarm flags of the security system), with identifiers, the app client name and the alarm phone numbers redacted. Location and weather data stay out.
- **Removed the `set_display_content` action description:** it was listed in `services.yaml` but never implemented, so calling it always failed with "action not found". Nothing that worked before changes. Writing to the e-paper display of the HmIP-WRCD is not documented in the Connect API (v1.0.1) and has not been tested on an HCU yet; it can be added back once it is verified on real hardware.

### 🛠️ Development

- **Tests run against the real Home Assistant:** the stub package `tests/mock_hass` is replaced by `pytest-homeassistant-custom-component` (`requirements_test.txt`, Python 3.14).
- **Pull request checks:** every PR now runs Ruff (lint and format), Mypy (fails only on errors not in `mypy-baseline.txt`) and Pytest, next to HACS and Hassfest. Download statistics are published to a separate `stats` branch and are no longer stored on `main`.
- **Tooling:** ruff and mypy settings live in `pyproject.toml`; line endings are normalized to LF; `scripts/hcu_probe.py` no longer contains a default IP address.

## 2.2.12 - 2026-09-28

### 🚀 New Features & Enhancements

- **Cover entities for HmIP-DRBLI4 (`MULTI_MODE_INPUT_BLIND_CHANNEL`)** — Added support for the 4-channel DIN rail blind actuator HmIP-DRBLI4 (`DIN_RAIL_BLIND_4`).
  - Maps `MULTI_MODE_INPUT_BLIND_CHANNEL` to native `HcuCover` entities for individual channel control.
  - Supports full position (`shutterLevel`) and tilt/slats control (`slatsLevel`).
  - Respects channel operating mode via `blindModeActive`: channels configured in blind mode expose tilt features (`BLIND`), while channels in roller shutter mode omit tilt features (`SHUTTER`).
  - Dynamically updates tilt capabilities and device class in real time upon coordinator state updates when channel mode changes.
  - Automatically triggers integration reload on `blindModeActive` changes, with partial update guards to prevent spurious reloads.
  - Unconfigured channels (no room/group assigned) are automatically skipped. (resolves #444, #445)

## 2.2.11 - 2026-09-25

### 🚀 New Features & Enhancements

- **Discover switching groups as light entities when controlling lights only** — Groups of type `EXTENDED_LINKED_SWITCHING`, `LINKED_SWITCHING`, `SWITCHING`, and `SWITCHING_PROFILE` whose member actuators are all lights (dimmers or switches configured with `switchVisualization: LIGHT` in the Homematic IP app) are now automatically discovered as native `light` entities (`HcuLightGroup`) instead of `switch` entities.
  - Non-actuator channels in the group (such as wall switch buttons `SINGLE_KEY_CHANNEL`, motion sensors, or maintenance channels) are recognized as triggers/inputs and do not prevent light group classification.
  - Groups containing outlets (`switchVisualization: OUTLET`), standard switches, or mixed consumers continue to be discovered as switch entities (`HcuSwitchGroup`).
  - Diagnostic on-time sensors for `EXTENDED_LINKED_SWITCHING` groups continue to be provided on the sensor platform.
  - Automatic entity registry migration cleanly replaces the old switch entity with the new light entity when groups or member visualization settings change. (resolves #38)

## 2.2.10 - 2026-09-24

### 🐛 Fixes

- **Suppress `HEAT_DEMAND_RULE_WITH_LEAD_ROOM` warning** — Added `HEAT_DEMAND_RULE_WITH_LEAD_ROOM` to `SYSTEM_RULE_GROUPS` to properly filter out internal Homematic IP heating demand rule groups configured with a lead/reference room ("Führungsraum") during entity discovery, silencing log warning spam. (#440)

## 2.2.9 - 2026-09-23

### 🐛 Fixes

- **Suppress `HEAT_DEMAND_RULE` warning** — Added `HEAT_DEMAND_RULE` to `SYSTEM_RULE_GROUPS` to properly filter out internal Homematic IP heating demand rule groups (e.g. from `HmIP-WHS2` heating demand negotiation) during entity discovery, silencing log warning spam. (fixes #440)

## 2.2.8 - 2026-09-21

### 🚀 New Features & Enhancements

- **Garage door ventilation position support (`PARTIAL_OPEN`)** — Added support for opening garage doors to the ventilation position on supported drives (e.g. Hörmann `HmIP-MOD-HO`).
  - Gated by `ventilationPositionSupported` on the `DOOR_CHANNEL`.
  - Exposes `OPEN_TILT` and `STOP_TILT` cover features.
  - Implements position reporting (`current_cover_position = 10`, `current_cover_tilt_position = 100`) so Home Assistant leaves both Open and Close controls active while ventilated, allowing direct door opening without having to close it first.
  - *Special thanks to @patrickfl for contributing this feature, testing it on live hardware, and iterating on the UX!* (#435)

### 🐛 Fixes & Multi-Channel Entity Naming (fixes #366)

- **Multi-channel feature entity disambiguation** — For devices with multiple channels of the same type without custom labels assigned in the Homematic IP app (e.g. `HmIP-PSM-2` power/energy sensors, multi-gang remotes), secondary channels (> 1) now have their channel index appended (e.g. `Power Consumption 2`). Channel 0 (maintenance) and channel 1 (primary) are unaffected, preserving existing entity names on single-channel devices.
- **Main entity translation support** — Unlabeled main entities (`HcuLight`, `HcuButtonEvent`) no longer overwrite `_attr_name` with the device fallback, enabling Home Assistant's translation engine to resolve names via `translation_key` with channel placeholders (`Light`, `Light 2`, `Taste`, `Taste 2`).
- **Multi-channel fallback for switches, covers, locks, sirens, and watering valves** — When unlabeled on multi-channel devices, fallback names now include the channel index (e.g. `Switch 2`, `Cover 2`, `Lock 2`, `Siren 2`, `Watering 2`).
- **Add missing window sensor translations** — Added `binary_sensor.hcu_window` state translations ("Open"/"Closed", "Geöffnet"/"Geschlossen") to `en.json` and `de.json`.

## 2.2.7 - 2026-09-17

### 🐛 Fixes & Home Assistant 2026.9+ Compatibility

- **Resolve `UnitOfRatio` deprecation warning** — Replaced deprecated `CONCENTRATION_PARTS_PER_MILLION` with `UnitOfRatio.PARTS_PER_MILLION` for CO₂ sensor definitions, ensuring forward compatibility with upcoming Home Assistant releases.
- **Resolve `via_device` deprecation warning** — Entities now supply `via_device_id` pointing to the parent HCU device registry entry ID, eliminating deprecation warnings in HA 2026.9+ while maintaining backwards compatibility fallback to `via_device`.
- **Suppress unsupported system rule group warnings** — Added `SYSTEM_RULE_GROUPS` to filter out internal Homematic IP logic rule groups (`HEATING_CHANGEOVER`, `HEATING_DEHUMIDIFIER`, `HEATING_EXTERNAL_CLOCK`, `HEATING_FAILURE_ALERT_RULE_GROUP`, `HEATING_HUMIDITY_LIMITER`, `HEATING_TEMPERATURE_LIMITER`, `HUMIDITY_WARNING_RULE_GROUP`, `INBOX`) during entity discovery, silencing log warning spam.

## 2.2.6 - 2026-09-14

### 🐛 Bug: light entities showed unknown state when `on` channel attribute was null

When Homematic IP notification light or dimming light channels report `"on": null` in the API state payload (e.g. for HCU onboard LED indicator or freshly initialized channels), `dict.get("on", False)` evaluated to `None` instead of `False`. Because Home Assistant's `LightEntity` treats `is_on == None` as `STATE_UNKNOWN`, the light entity stayed permanently in the `unknown` state even though the device was active and functional.

- `HcuLight.is_on` and `HcuNotificationLight.is_on` now evaluate `bool(self._channel.get("on"))`, ensuring `None` safely maps to `False` (off) instead of leaving the light in an unknown state.

## 2.2.5 - 2026-09-01

### 🐛 Bug: cover briefly showed the wrong opening/closing direction

Right after a shutter/blind started moving, the HCU itself briefly reports the wrong `lastShadingDirection` (the previous move's direction) before correcting it a moment later — so `is_opening`/`is_closing` showed the opposite direction for a moment, showing up as a wrong entry in the logbook/history. This is incorrect data coming from the HCU, not something the integration can fix at the source, so the following is a workaround rather than a real fix. (#433)

- Commands sent from Home Assistant now set the direction locally the instant they're issued, instead of waiting on the HCU's (briefly wrong) report.
- For moves triggered elsewhere (native app, wall switch), where we have no direction of our own to fall back on, the direction is now held back for ~3s after the move starts rather than risk showing the HCU's incorrect value.

## 2.2.4 - 2026-08-31

### 🐛 Bug: `service_not_found` repair issues on every start/reload

Integration services (e.g. `hcu_integration.send_api_command`) were registered **after** entities were forwarded to their platforms in `async_setup_entry`, and unregistered **before** platforms were unloaded in `async_unload_entry`. This opened a race window on every Home Assistant start and every integration reload during which HCU entities were already available (and firing state changes) while the services did not exist yet — or anymore. Automations reacting to HCU entity state changes and calling an HCU service could reliably hit `service_not_found` repair issues, one per affected automation, on every restart. (#431)

- Services are now registered once in `async_setup` (before any config entry is set up) and never unregistered, so they exist for the entire lifetime of Home Assistant regardless of config entry setup/reload/unload timing.
- Since services can now be called while no HCU config entry is loaded (e.g. the brief window during a config entry reload), the service handlers that talk to the HCU client directly (`send_api_command`, `user_message`, `user_message_delete`) now handle that case explicitly instead of raising an unhandled error.

## 2.2.3 - 2026-08-27

### 🐛 Bug: HA Entity Bridge devices never appeared in the Homematic IP app inbox

Several HA Entity Bridge feature types (contact sensors, CO₂, smoke, presence/motion, battery, colored lights, and a few others) used incorrect names instead of the exact values from the Connect API's `Feature` schema — e.g. contact sensors were sent as `open` instead of the documented `contactSensorState`.

The HCU seems to validate a `DISCOVER_RESPONSE` as a whole: a single unrecognized feature type silently invalidated the *entire* response, so bridging a contact sensor together with any other device meant **nothing** showed up in the app's inbox — not even the otherwise-correct devices sent alongside it. (#306)

- All feature types and value fields now match the official Connect API schema, including correct RGB↔HSV handling for colored lights.
- The Add/Edit device form is simplified: `Motion` and `Door`/`Window` are no longer offered as separate fields next to `Occupancy`/`Contact sensor`, since each pair maps to the same underlying feature — filling in both could have triggered the same failure. The former `Door` field is now the generic `Contact sensor` (internal key `contact_sensor`), since it always covered window contacts too. Existing devices keep working and are migrated to the new keys the next time they're edited and saved; duplicate feature types are also dropped defensively as a safety net either way.

## 2.2.2 - 2026-08-26

### ✨ New Features

- **Door contact support (`DOOR_SENSOR` channelRole)** — Added a dedicated `HcuDoorBinarySensor` for channels reporting the `DOOR_SENSOR` channelRole. Previously only `WINDOW_SENSOR` had a mapping, so door contacts configured with this role had no entity created at all. The new binary sensor gets `device_class: door`, is named "Door", and shows dedicated open/closed door icons instead of window icons. (#429)
- **New sensors for ELV-SH-DUSI** — Added `distance` and `calculatedHeight` as sensors for the ultrasonic distance sensor interface, plus `referenceHeight` (the configured calibration value) as a diagnostic sensor. Previously these channel fields had no mapping, so they only showed up in the diagnostics export instead of as regular entities. (#427)

## 2.2.1 - 2026-08-08

### 🐛 Bug: user messages might not be deletable

If you reconfigured your integration under 2.2.0, please delete all user messages via the `hcu_integration.delete_user_message_request` action.

Update the integration and perform a reconfiguration for your integration.

Everyone else who doesn't use user messages is not affected.

## 2.2.0 - 2026-08-03

### 📦 Now available directly in HACS 🥳🥳🥳

This integration is now an official HACS default integration — it shows up directly in the HACS store search, no need to add it as a custom repository first.

### 🧪 New Feature: HA Entity Bridge (Experimental)

> [!WARNING]
> This feature is still under active development and highly use-case dependent, which makes it hard to test exhaustively. It requires the **Plugin User** (or **DualBridge**) connection mode. Known issues are tracked in [#306](https://github.com/Ediminator/homematicip-hcu/issues/306) — please report anything unexpected there.

Exposes selected Home Assistant entities *back* to the HCU as virtual devices, so they show up and can be controlled in the Homematic IP app — the reverse direction of what this integration normally does. Useful for bringing non-Homematic IP devices (e.g. Zigbee, WLAN) into Homematic IP automations and dashboards. See the [README](README.md#-ha-entity-bridge-alpha) for a setup example.

- **19 supported device types** — Light, Switch, Thermostat, Window Covering, Heat Pump, Vehicle, Battery, EV Charger, Grid Connection Point, HVAC, Switch Input, Climate/Weather Sensor, Energy Meter, Particulate Matter Sensor, Occupancy Sensor, Contact Sensor, Smoke Alarm, Water Sensor, and Inverter.
- **Device-type selection** — Adding a device first asks for the device type, then only shows the entity fields relevant to that type.
- **Maintenance composite feature** — Optional `low_bat`/`sabotage`/`unreach` binary sensors combine into a single HCU `maintenance` feature object, available for every device type.
- **on_time auto-off timer** — Switch/Light devices support an optional `on_time` entity (or a value in the CONTROL_REQUEST itself) to automatically turn the device off again after a configured delay.
- **Real model/firmware info** — If a bridged entity belongs to an actual HA device, its real model and firmware/software version are reported to the HCU instead of a generic placeholder.
- **Unique plugin ID per installation** — Each setup (or Plugin User re-pairing) gets its own plugin ID, so multiple HA instances can connect to the same HCU without colliding.

---

## 2.1.4 - 2026-07-30

### 🔧 Fixes & Improvements

- **Missing "Ignore" option on zeroconf discovery** — The zeroconf discovery flow never set a `unique_id`, so Home Assistant's "Ignore" option (which requires a `unique_id`) was unavailable for a discovered HCU, and concurrent discovery flows for the same device could not be deduplicated. The flow now sets its `unique_id` from the device's mDNS hostname. (#419)
- **HCU MAC address(es) in device info** — The HCU's MAC address is now resolved from the local ARP table (the Homematic IP API itself does not expose it) and stored on the device registry entry, so it shows up in the device's info page like other network devices. For a HCU reachable over multiple network interfaces (e.g. WLAN and Ethernet), zeroconf is re-queried for all currently known addresses and a MAC connection is registered for each.

## 2.1.3 - 2026-07-23

### 🔧 Fixes & Improvements

- **Alarm control panel broken after HmIP 1.79 update** — HmIP's 1.79 HCU firmware renamed the security zone groups used by `setExtendedZonesActivation` (`INTERNAL`/`EXTERNAL` → `PRESENCE`/`ABSENCE`), which caused arm/disarm requests to fail with `UNKNOWN_GROUP`. The integration now detects which zone names the HCU currently reports and uses those, so it works on firmware before and after the rename. On 1.79+ firmware, arming home/away now activates only the single matching zone instead of both at once, matching the new mutually-exclusive PRESENCE/ABSENCE model. (#417)

## 2.1.2 - 2026-07-12

### 🔧 Fixes & Improvements

- **App User command serialization** — Commands sent via the App User (REST) are now serialized, so commands to multiple devices/groups fired at the same time (e.g. via a Home Assistant group helper) are sent one after another instead of arriving at the HCU in parallel. This addresses a state desync where a device silently failed to execute a command while Home Assistant still showed the commanded state as successful. (#411, #414)

## 2.1.1 - 2026-07-09

### 🔧 Fixes & Improvements

- **Cover group tilt position** — `async_set_cover_tilt_position` now also sends `slatsLevel` alongside `secondaryShadingLevel` when controlling a cover group's tilt.
- **On-time sensor for Extended Linked Switching groups** — New diagnostic sensor (disabled by default) exposing the configured on-time of `EXTENDED_LINKED_SWITCHING` groups. (#410)
- **Advanced API debug logging** — Additional debug log output for outgoing/incoming WebSocket messages and REST request bodies, gated behind the existing "Advanced Debugging" option. (#412)
- Added MIT License.

## 2.1.0 - 2026-06-27

### 🧹 Browser Cache Note

Some of these changes are cached by your browser. After updating, please hard refresh / reload the page to ensure all changes are applied.

### ⚠️ Breaking Changes

> [!CAUTION]
> After updating to this version, a downgrade back to **2.0.0 requires re-adding the integration** from scratch, as the config entry format is not backwards-compatible. Alternatively, restore a backup.

- **Entity Prefix option removed** — The "Entity Prefix" field has been removed from setup and options flow. Existing prefixes already stored in your config entry are preserved and continue to work for now. In a future version, prefix support will be removed from the integration entirely. Use **Settings → Areas** to assign devices to areas for natural naming (e.g. `sensor.house_1_living_room_temperature`).
- **Lock PIN removed from options flow** — The global Lock PIN field has been removed from the integration configuration. Per-device Access Authorization PINs (Device Code) remain available. A config entry migration (v4) removes any previously stored global PIN from existing entries.
- **Watering actuator entities changed from switch to valve** — `WATERING_ACTUATOR` and `WATERING_CONTROLLER` channels are now exposed as **valve** entities instead of switches. The entity IDs change from `switch.<name>` to `valve.<name>`. Any automations, scripts, or dashboards that reference the old `switch.*` entity IDs must be updated. The old switch entities will appear as unavailable after the update and can be removed from the entity registry.

### 🔌 New Connection Modes (App User & DualBridge)

The integration now supports three connection modes, selectable during setup or via **Reconfigure**:

- **DualBridge** ⭐ (recommended) — Runs App User and Plugin User in parallel. App User handles state and device commands; Plugin User enables plugin-specific features (user messages, discover/control responses). Both users are set up in a single flow.
- **App User** — Authenticates via the system button on the HCU. No Developer Mode required. Uses the local app API of the HCU for full state access and device configuration.
- **Plugin User** — Unchanged from previous versions. Activates via an activation key from HCU WebUI → Developer Mode.

### ✨ New Features

- **App User Setup: Automatic System Button Detection** — The integration now automatically waits for the system button press on the HCU and proceeds once detected (60-second timeout with clear error message). Applies to both initial setup and reconfiguration.
- **Zeroconf discovery** — The integration now automatically discovers the HCU on the local network.
- **Auto-reload on device/group changes** — The integration automatically reloads when devices or groups are added, removed, or renamed. Controlled by the new **"Auto-reload on device changes"** toggle in **Global Settings** (enabled by default).
- **Developer Mode submenu** — The options flow now has a dedicated **Developer Mode** entry. The existing "Advanced Debugging" and "Advanced Attributes" toggles have been moved there.
- **Reconfigure flow redesigned** — Two-step flow: first select connection mode, then choose which tokens to renew. A new **"Keep existing auth tokens"** toggle lets you retain credentials when switching modes. Current connection status is shown per user type. Upgrading from Plugin-only to DualBridge no longer requires re-entering the plugin activation key if the token is kept.
- **Ramp Time** — New config number entity per dimming actor channel. When set > 0, the duration is automatically passed as `rampTime` on every turn-on/off. Explicit `transition` values take precedence. Disabled by default.
- **Power-up Switch State** — New select entity per actuator channel (App User / DualBridge only). Configures whether a channel defaults to Off or On after a power cycle.
- **Unconfigured channels filter is now active** — The "Disable unconfigured channels" option is now actually applied during entity discovery.
- **USER_MESSAGE_ACK_EVENT** — When a user acknowledges a message in the Homematic IP app, the integration fires `hcu_integration_user_message_ack` with `user_message_id` and `ack_type` (`OK`, `YES`, or `NO`). (#376)
- **Alarm Signal Test Selects** — Two new select entities per `ALARM_SWITCHING` group (e.g. indoor siren): one for acoustic test signals (18 signal types) and one for optical test signals (8 signal types). After selecting a signal the entity resets to *disabled* immediately so the device is not interrupted by a second API call.
- **Watering Actuator as Valve** — `WATERING_ACTUATOR` and `WATERING_CONTROLLER` channels are now exposed as a proper **valve** entity (`open`/`close` instead of `on`/`off`) with device class `water`. The *Use Internal On-Time* companion switch is now also supported for watering channels and reads the `wateringOnTime` field from the device. (#404)
- Added support for device type `BRAND_SWITCH_MEASURING_INTERNATIONAL` (HmIP-BSM-I).

### 🔧 Improvements

- **Repair issue on startup failure** — If the integration cannot connect at startup, a repair issue appears in **Settings → Repairs** with the connection mode and specific error. Clicking Fix reloads the integration.
- **Entity translations** — "Internal On-time", "Power-up Switch State", and "Use Internal On-time" entities now use Home Assistant's translation system with channel-index prefixes on multi-channel devices.
- **Manufacturer filter redesigned** — The "Hide manufacturers" option in setup and options flow now uses the same dropdown style as "Hide groups". The dropdown is hidden entirely when no third-party manufacturers are present on the HCU.
- **UI text fixes** — Removed misleading System PIN hint, corrected confirm button label to **"OK"**, and replaced all references to "blue button" with the correct term **"system button"** / **"Systemtaste"**.

### 🐛 Bug Fixes

- Fixed entities not being created when their current value is `null` — affected devices that haven't reported back after an HCU restart.
- Fixed switches briefly flashing with lightning bolt icons when toggled — removed `assumed_state` from optimistic state updates.
- Fixed switches showing two lightning bolt buttons (ON/OFF mode) after an HCU reboot — channels that report `null` state are now treated as `off` until the device reports back.
- Fixed watering valve entities showing a static water-drop icon instead of the correct state-based open/closed icons.
- Fixed watering valve keeping both Open/Close buttons active after a command — `assumed_state` is now cleared when the HCU confirms the new state.
- Fixed `onTime` and `wateringOnTime` sensors incorrectly using `state_class: total_increasing`, causing values to appear as a monotonically-increasing counter.
- Fixed `ALARM_SWITCHING` groups not appearing in the **Hide groups** dropdown.
- Fixed duplicate entity name ("Alarmsirene Alarmsirene") on `ALARM_SIREN_CHANNEL` / `ALARM_SIREN_INDOOR` / `ALARM_SIREN_OUTDOOR` devices — the redundant `HcuSiren` entity has been removed. (#380)
- Fixed reconfiguration not automatically reloading the integration when it was previously in an error state (`SETUP_ERROR`/`SETUP_RETRY`).
- Fixed connection status in reconfigure and options flow incorrectly showing "connected" when a token was missing.
- Fixed DualBridge not connecting to the App User WebSocket (port 8888) at startup.
- Fixed door lock access check using wrong `client_id` for App User and DualBridge.
- Fixed reauth flow showing the host/port step unnecessarily.
- Fixed duplicate `unique_id` collision between `windowState` sensor and binary sensor on rotary handle devices.
- Fixed `HcuUnreachBinarySensor` showing `unknown` instead of `unreachable` when `unreach` is `null`.

---

## 2.1.0-beta6 - 2026-06

### ✨ Improvements

- **Manufacturer filter redesigned** — The "Hide manufacturers" option in setup and options flow now uses the same dropdown style as the "Hide groups" option. The default is no manufacturers hidden (import all). The dropdown is hidden entirely when no third-party manufacturers are present on the HCU.

### 🐛 Bug Fixes

- Fixed switches briefly flashing with lightning bolt icons when toggled — removed `assumed_state` from optimistic state updates.
- Fixed switches showing two lightning bolt buttons (ON/OFF mode) after an HCU reboot — channels that report `null` state are now treated as `off` until the device reports back.
- Fixed watering valve entities showing a static water-drop icon instead of the correct state-based open/closed icons.
- Fixed `onTime` and `wateringOnTime` sensors incorrectly using `state_class: total_increasing`, causing values to appear as a monotonically-increasing counter.
- Fixed `ALARM_SWITCHING` groups not appearing in the **Hide groups** dropdown.
- Fixed watering valve keeping both Open/Close buttons active after a command — `assumed_state` is now cleared when the HCU confirms the new state via coordinator update.

---

## 2.1.0-beta5 - 2026-06

### 🐛 Bug Fixes

- Fixed switches briefly flashing with lightning bolt icons when toggled — removed `assumed_state` from optimistic state updates.
- Fixed watering valve entities showing a static water-drop icon instead of the correct state-based open/closed icons.
- Fixed `onTime` and `wateringOnTime` sensors incorrectly using `state_class: total_increasing`, causing values to appear as a monotonically-increasing counter.
- Fixed `dev: true` and other config entry options being silently wiped when closing the **Connection Status** or **Vacation** steps in the options flow.

---

## 2.1.0-beta4 - 2026-06

### ✨ New Features

- **Alarm Signal Test Selects** — Two new select entities per `ALARM_SWITCHING` group (e.g. indoor siren): one for acoustic test signals (18 signal types) and one for optical test signals (8 signal types). After selecting a signal the entity resets to *disabled* immediately so the device is not interrupted by a second API call.
- **Watering Actuator as Valve** — `WATERING_ACTUATOR` and `WATERING_CONTROLLER` channels are now exposed as a proper **valve** entity (`open`/`close` instead of `on`/`off`) with device class `water`. The *Use Internal On-Time* companion switch is now also supported for watering channels and reads the `wateringOnTime` field from the device. (#404)

### 🐛 Bug Fixes

- Fixed duplicate entity name ("Alarmsirene Alarmsirene") on `ALARM_SIREN_CHANNEL` / `ALARM_SIREN_INDOOR` / `ALARM_SIREN_OUTDOOR` devices — the redundant `HcuSiren` entity has been removed. (#380)
- Fixed `ALARM_SWITCHING` safety groups (label suffix `_SAFETY`) incorrectly creating entities — they are now silently skipped during discovery.
- Fixed indoor siren device name shown as raw API label `SIREN` — it is now displayed as **Indoor Sirene** in the HA device registry.

---

## 2.1.0-beta3 - 2026-06

### 🧹 Browser Cache Note

Some of these changes are cached by your browser. After updating, please hard refresh / reload the page to ensure all changes are applied.

### ✨ Improvements

- **App User Setup: Automatic System Button Detection** — The manual confirmation step ("Have you pressed the button?") has been removed. The integration now automatically waits for the system button press on the HCU and proceeds once detected. If the button is not pressed within 60 seconds, the flow is aborted with a clear error message. Applies to both initial setup and reconfiguration.
- **Device Name on Registration** — App User and Plugin User are now registered using the Home Assistant instance name (e.g. *"Home"*). For Plugin User, the current timestamp is appended to keep multiple registrations distinguishable (e.g. *"Home - 15.06.2026 14:20"*).

### 🐛 Bug Fixes

- Fixed reconfiguration not automatically reloading the integration when it was previously in an error state (`SETUP_ERROR`/`SETUP_RETRY`).
- Several small UI text fixes in the App User setup and reconfigure flow: removed the misleading System PIN hint, corrected the confirm button label to **"OK"**, and replaced all references to "blue button" with the correct term **"system button"** / **"Systemtaste"**.

---

## 2.1.0-beta2 - 2026-06

### ✨ New Features

- **Auto-reload on device/group changes** — The integration now automatically reloads when devices or groups are added, removed, or renamed. Controlled by the new **"Auto-reload on device changes"** toggle in **Global Settings** (enabled by default).
- **Developer Mode submenu** — The options flow now has a dedicated **Developer Mode** entry in the menu. The existing "Advanced Debugging" and "Advanced Attributes" toggles have been moved there to keep the global settings screen clean.
- **Reconfigure flow redesigned** — The reconfigure flow now uses a two-step approach: first select the connection mode (DualBridge / App User / Plugin User), then choose which tokens to renew. A new **"Keep existing auth tokens"** toggle (disabled by default) lets you retain credentials when switching modes. The current connection status (connected / not connected / not configured) is shown for each user type. Upgrading from Plugin-only to DualBridge no longer requires re-entering the plugin activation key if the token is kept.
- **Unconfigured channels filter is now active** — The "Disable unconfigured channels" option (channels not assigned to a room in the Homematic IP app) is now actually applied during entity discovery. Previously the option was saved but never read.
- **IOptionalFeature support** — Feature entities are now only created when the corresponding `IOptionalFeature` flag is present and enabled in the device channel's `supportedOptionalFeatures`. Affected features: `lowBat`, `gasVolume`, `currentGasFlow`, `energyCounterOne`, `energyCounterTwo`, `energyCounterThree`, `currentPowerConsumption`. With this new logic, all required entities are created correctly and will be updated to their actual values as soon as the device reports back. If you notice phantom entities appearing as a result of this change, please open an issue.
- Added support for device type `BRAND_SWITCH_MEASURING_INTERNATIONAL` (HmIP-BSM-I).

### 🐛 Bug Fixes

- Fixed `HcuUnreachBinarySensor` showing `unknown` instead of `unreachable` when the `unreach` value is `null`.
- Fixed connection status in reconfigure and options flow incorrectly showing "connected" when the App or Plugin token was missing from the config entry.

### ⚠️ Breaking Changes

- **Lock PIN removed from options flow** — The global Lock PIN field has been removed from the integration configuration. Per-device Access Authorization PINs (Device Code) remain available. A config entry migration (v4) removes any previously stored global PIN from existing entries.

---

## 2.1.0-beta1 - 2026-06

> [!WARNING]
> Please make sure to review the breaking changes introduced in **v2.0.0** before updating. See the [2.0.0 release notes](#2.0.0---2026-05-26) below.

### ⚠️ Breaking Changes

> [!CAUTION]
> After updating to this version, a downgrade back to **2.0.0 requires re-adding the integration** from scratch, as the config entry format is not backwards-compatible. Alternatively, restore a backup. This release has been thoroughly tested — downgrading should not be necessary under normal circumstances.

- **Global PIN removed:** The optional System PIN field has been fully removed from the App User authentication flow. As announced in v2.0.0, the Global PIN is no longer supported. Use the per-device Access Authorization PIN (Device Code) exclusively. Existing installations are not affected — the PIN was never stored in the config entry and no migration is required.
- **Entity prefix option removed:** The "Entity Prefix" field has been removed from the setup and options flow — new prefixes can no longer be configured. Existing prefixes already stored in your config entry are preserved and continue to work. Home Assistant automatically includes the area name in entity IDs, so assigning your devices to an area gives you a natural prefix for disambiguation (e.g. devices in an area named "House 1" will have entity IDs like `sensor.house_1_living_room_temperature`). Use **Settings → Areas** to organize and prefix your devices going forward.

### ✨ New Features

- Added support for `USER_MESSAGE_ACK_EVENT`: when a user acknowledges a message in the Homematic IP app, the integration fires a Home Assistant bus event `hcu_integration_user_message_ack` with `user_message_id` and `ack_type` (`OK`, `YES`, or `NO`). (#376)
- Added Zeroconf discovery support for the Homematic IP Local (HCU) Integration
- Added **"Ramp Time"** config number entity per dimming actor channel. When set to a value greater than `0`, the configured duration (in seconds, range `0.1–16383`) is automatically passed as `rampTime` to the HCU API on every turn-on and turn-off — without requiring an explicit `transition` value in the service call. An explicit `transition` value always takes precedence. The entity is disabled by default and state is persisted across HA restarts.
- Added **"Power-up Switch State"** select entity per actuator channel for App User and DualBridge connection modes. Allows configuring whether a channel should default to **Off** or **On** after a power cycle via the HCU REST API (`/hmip/device/configuration/setPowerUpSwitchState`). The entity is disabled by default and only available with App User or DualBridge authentication.

### 🔌 New Connection Modes (App User & DualBridge)

The integration now supports three connection modes, selectable during setup or via **Reconfigure**:

- **DualBridge** ⭐ (recommended) — Runs App User and Plugin User in parallel. App User handles state and device commands; Plugin User enables plugin-specific features (user messages, discover/control responses). Both users are set up in a single flow.
- **App User** — Authenticates via the system button on the HCU. No Developer Mode required. Uses REST (`/hmip/home/getCurrentState`) for state and a dedicated WebSocket on port 8888 for real-time events. Supports device configuration.
- **Plugin User** — Unchanged from previous versions. Activates via an activation key from HCU WebUI → Developer Mode.

### 🔧 Improvements

- **Repair issue on startup failure** — If the integration cannot connect at startup a repair issue appears in **Settings → Repairs** showing the connection mode and the specific error. Clicking Fix reloads the integration.
- **Entity translations** — The entities "Internal On-time" (`onTime`), "Power-up Switch State" (`powerUpSwitchState`) and "Use Internal On-time" (`HcuConfigUseInternalOnTime`) now use Home Assistant's translation system. On devices with multiple channels of the same type, entities are prefixed with the channel index (e.g. `CH1 Interne Einschaltdauer`) for disambiguation. On single-channel devices the prefix is omitted.

### 🐛 Bug Fixes

- Fixed entities not being created when their current value is `null`. Devices that have not yet reported back after an HCU restart show `null` for their features — these entities are now always created and will update to their correct values once the device checks in.
- Fixed door lock access check using wrong client ID (`plugin_client_id`) for App User and DualBridge auth types — now correctly uses `app_client_id`.
- Fixed DualBridge not connecting to the App User WebSocket (port 8888) at startup.
- Fixed reauth flow showing the host/port step unnecessarily — now goes directly to auth type selection.
- Fixed config entry migration missing default values for new fields (`app_token`, `app_client_id`, `hcu_sgtin`).
- Fixed duplicate WebSocket listener task being created in both branches of the startup condition.
- Fixed duplicate `unique_id` collision between `windowState` sensor and binary sensor on rotary handle devices — sensor now uses suffix `_state`.
- Fixed `OperationNotAllowed` crash when reloading after reconfigure while the entry is in `MIGRATION_ERROR` state — data is saved, flow completes with `reconfigure_successful`.
- Fixed downgrade from a future config entry version (e.g. v3 → v2) causing a permanent `MIGRATION_ERROR` — a warning is logged and the entry is pinned back to v2.
- Fixed `response.content_length == 0` not catching `None` (absent Content-Length header) — chunked REST responses with empty body no longer crash.
- Fixed `listen_plugin()` `finally` block in DualBridge mode incorrectly clearing `_pending_requests`, which could abort in-flight commands on the primary WebSocket.
- Fixed raw `aiohttp.ClientError` propagating out of REST calls — now wrapped as `HcuApiError` for uniform error handling across all callers.
- Fixed `hass.data[DOMAIN]` direct access in options flow raising `KeyError` when the integration has not loaded — replaced with `.get(DOMAIN, {})`.
- Fixed `state.get("home", {})` returning `None` when the key exists but its value is `None` — replaced with `(state.get("home") or {})` throughout to prevent `AttributeError` on chained calls.

---
## 2.0.0 - 2026-05-26

> [!NOTE]
> Please take your time with this update. Due to the breaking changes listed below, carefully review all your automations before updating.

### ⚠️ Breaking Changes

- The Doorbell sensor now uses the event type `ring` on `hcu_integration_event` (#40)
- The button event types (`ring`, `press`, `press_short`, `press_long`, `press_long_start` or `press_long_stop`) are now lowercase and no longer prefixed with `key_`
- The `channel` field in the event data of `hcu_integration_event` has been renamed to `subtype`. Update your automations accordingly.
- On devices where individual buttons can be combined into a button pair, button presses were reported on the wrong channel. This has been corrected via a workaround. If you are affected, update your automations accordingly. (#261)
- Switches are now displayed as outlet, switch or light depending on the setting in the Homematic IP app. (#38)
  Note: Existing switch entities configured as "Light" may no longer appear under the switch platform. Please check your automations and dashboards after updating.
  
### 🐛 Bug Fixes 

- Fixed serial number assignment for devices with non-standard model type casing (e.g. HMIP-PS, HMIP-SWDO).

### ✨ New Features

- The internal logic has been completely redesigned for a more stable and flexible structure. (#175)
  - Introduced Channel Role as an additional basis for entity creation
  - Doorbell sensor is now properly integrated and working as expected
- Added device trigger support, making it easier to use button presses directly as triggers in automations. More in README.md
- Device Channels that have not been configured in the Homematic IP app are no longer displayed. (#255)
- Added **"Use Internal On Time"** config switch entity per channel. When enabled, turning on a switch or light channel passes the `onTime` configured in the Homematic IP app for the internal button, causing the device to turn itself off automatically after the set duration. This makes it possible to use the configured on-time via HomeKit as well — useful for example for staircase lighting (e.g. HmIP-DRSI1) or water valves on devices like the (e.g. HmIP-MOD-OC8). The entity is disabled by default and only appears on channels where an `onTime` value is configured. State is persisted across HA restarts.
- Added **set_cooling_mode** action to simplify enabling and disabling cooling mode in the HCU

### HmIP-FDC & Lock

- Full support for HmIP-FDC: the integration now finds and uses the correct `ACCESS_AUTHORIZATION_CHANNEL` to trigger the pull latch, respecting the HCU's access-authorization model
- The integration's `clientId` is now saved during setup and used for authorization checks; refresh it via **Settings → Integrations → HCU → Configure**
- Reconfigure flow is now two steps: first update host/ports, then renew the activation token — the `clientId` is refreshed automatically
- PIN failures and missing access-authorization entries are now reported as actionable issues in **Settings → Repairs** instead of triggering a full re-authentication
- **New PIN logic** for all access profile devices. Each access profile device now has its own Access Authorization PIN (authorizationPin).
  **Important**: The Global PIN will be removed in a future version. It is strongly recommended to migrate all existing implementations to use the Device Code exclusively.

**In this release**, the groundwork has been laid to submit this integration as **HACS default**. The required validation checks have been addressed, bringing the integration in line with the quality standards expected of default integrations.

---
## 1.21.12 - 2026-04-30

### ✨ New Features

- add Diagnostic Sensor for internalLinkConfiguration onTime
  
---
## 1.21.11 - 2026-04-29

### ✨ New Features

- Climate entities now correctly display cooling mode in Home Assistant
- add soilTemperature, soilMoisture, soilMoistureRawValue

### 🐛 Bug Fixes

- Prepare HmIP-FDC with the correct api command
  
---
## 1.21.10 - 2026-04-12

### ✨ New Features

****DOOR_LOCK_DRIVE_PRO****
- Prepare for DOOR_LOCK_DRIVE_PRO
  
**USER MESSAGE SERVICE**
- rebuild User Message Service for userfriendly UI

### 🐛 Bug Fixes

- error log #325

---
## 1.21.9 - 2026-04-10

### ✨ New Features

**USER MESSAGE SERVICE**
- rebuild User Message Service for userfriendly UI
  
**WATERING ACTUATOR CHANNEL**
- add wateringAmountTarget, waterFlow, waterVolume, waterVolumeSinceOpen and resetWaterVolume for WATERING_ACTUATOR_CHANNEL
- add WATERING_ACTUATOR_CHANNEL to hcu_integration.switch_on_with_time

### 🐛 Bug Fixes

- The suggested_area of the device is now correctly applied.

**Files Changed:**
- `custom_components/hcu_integration/translation/de.py` — add new translations for new fields in User Message Service
- `custom_components/hcu_integration/translation/en.py` — add new translations for new fields in User Message Service
- `custom_components/hcu_integration/api.py` — add set_watering_switch_state, reset_water_volume and add variable for User Message Service
- `custom_components/hcu_integration/button.py` — add class HcuResetWaterVolume
- `custom_components/hcu_integration/const.py` — add all sensors and API_PATHS for WATERING_ACTUATOR_CHANNEL 
- `custom_components/hcu_integration/discvoery.py` — add logic to add HcuResetWaterVolume
- `custom_components/hcu_integration/entity.py` — fix meta to suggested_area for devices
- `custom_components/hcu_integration/services.py` — rebuild User Message Service for userfriendly UI
- `custom_components/hcu_integration/services.yaml` — add new fields for User Message Service for userfriendly UI
- `custom_components/hcu_integration/switch.py` — add async_turn_on_with_time

---
## 1.21.8 - 2026-04-03

### 🐛 Bug Fixes

**Cover Improvements**
add close_cover_tilt, open_cover_tilt, stop_cover_tilt to cover devices and cover groups

**Disable logging for empty groups**
add groups to ALLOWED_EMPTY_GROUPS
SECURITY_ZONE, META, INDOOR_CLIMATE, ENERGY, SECURITY, ACCESS_CONTROL, ENVIRONMENT, SECURITY_BACKUP_ALARM_SWITCHING

**Files Changed:**
- `custom_components/hcu_integration/const.py` — add groups to ALLOWED_EMPTY_GROUPS.
- `custom_components/hcu_integration/cover.py` — Cover Improvement
- `custom_components/hcu_integration/discovery.py` — Disable logging for empty groups.

---
## 1.21.7 - 2026-04-03

### ✨ New Features

**Apple HomeKit Door Unlatch Bypass (Issue #30)**

Added a dedicated `HcuDoorUnlatchButton` for HmIP-DLD door locks. Because Apple HomeKit natively refuses to support an "Open Latch" button for Lock accessories, this update creates a separate Home Assistant button entity alongside your lock. You can now easily export this dummy button into HomeKit to pull your door latch!

### 🐛 Bug Fixes

**Enhanced Authentication Diagnostics for Plugin Users**

Fixed confusing error logs when Home Assistant cannot authenticate with the HCU for specific locks. The integration now catches `CLIENT_INVALID_AUTHORIZATION` errors and prints a crystal clear **1-to-5 step troubleshooting flow** to the logs, forcing users to delete stale profiles and verify they are on HCU Firmware 1.6.16+.

**Centralized Lock Error Handling**

Refactored lock error handling into a shared `handle_lock_api_error()` utility in `util.py`. API side-effects (like triggering re-authentication) were moved specifically to the entity platforms (`lock.py`, `button.py`) to align with Home Assistant architectural patterns. Extracted all lock and motor state strings and error patterns to named constants.

**Advanced Entity Discovery Registry**

Implemented a more flexible, registry-based discovery mechanism in `discovery.py`. Secondary entities (like the HomeKit Unlatch button) are now discovered through an `extra_entities` mapping in `const.py`, removing hardcoded platform-specific logic and improving codebase maintainability.

**Files Changed:**
- `custom_components/hcu_integration/button.py` — Removed redundant error handling; updated unlatch button re-auth logic.
- `custom_components/hcu_integration/lock.py` — Updated re-auth logic for API authentication errors.
- `custom_components/hcu_integration/util.py` — Refactored to separate error identification from side-effects.
- `custom_components/hcu_integration/discovery.py` — Implemented registry-based discovery for extra entities.
- `custom_components/hcu_integration/const.py` — Added extra entity mapping for door lock channels.
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.21.7.

---
## 1.21.6 - 2026-04-03

### ✨ New Features

**HCU Plugin Configuration Dashboard**

This release fixes the ""blank plugin user"" issue where clicking the gear icon for the Home Assistant integration on the HCU webview would open an empty page. The configuration page now displays a useful informational dashboard:

- **Status Dashboard:** Shows real-time integration status (READY/ERROR), version number, and total connected device count directly on the HCU.
- **Resource Links:** Provides clickable shortcuts to your Home Assistant dashboard, official documentation, and the issue tracker.
- **Spec Compliance:** Correctly implements the `friendlyName` parameter in `PluginStateResponse` as required by the Connect API reference implementations.

**Files Changed:**
- `custom_components/hcu_integration/api.py` — Implemented dashboard logic and spec-compliant responses.
- `custom_components/hcu_integration/const.py` — Added plugin metadata constants and version bump.
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.21.6.

---
## 1.21.5 - 2026-03-31

### ✨ New Features

- Add Create and Delete User Message from HA to HCU. See Documenation for Details.

---
## 1.21.4 - 2026-03-26

### ✨ New Features

- Closing and Opening State for shutter actuators

---
## 1.21.3 - 2026-03-14

### ✨ New Features

**Diagnostic Entity Clutter Cleanup & Native Valve Position (Issue #296)**

This release significantly cleans up the entity list by disabling obscure diagnostic sensors by default and re-enabling critical thermodynamic data. 

**What Changed:**
- **Diagnostic Silence:** 11 obscure diagnostic entities (e.g., `dirtLevel`, `chamberDegraded`, `operationDays`) are now **disabled by default** for new installations.
- **Retroactive Cleanup:** For existing users, the integration will now automatically disable these 11 entities in the Home Assistant registry IF they were previously enabled by default and HAVEN'T been manually modified by the user. This ensures a cleaner UI without overriding your manual configurations.
- **Valve Position Enabled:** The `valvePosition` sensor is now enabled by default for all climate devices, providing immediate visibility into heating demand without manual activation.
- **Robust Feature Parsing:** Refactored the internal entity registry cleanup logic to be more resilient and performant, ensuring accurate identification of entities even as Homematic IP expands its feature set.

**Files Changed:**
- `custom_components/hcu_integration/const.py` — Updated default enabled status for diagnostic and valve sensors.
- `custom_components/hcu_integration/discovery.py` — Implemented proactive registry cleanup and robust feature extraction.
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.21.3.

---
## 1.21.2 - 2026-03-14

### 🐛 Bug Fixes

**Fix Missing Entities for RF Devices on Startup (Issue/PR #298)**

Fixed an issue where battery (`lowBat`), window state (`windowState`), and connectivity (`unreach`) entities were completely missing for HmIP-SWDM and other RF devices if their value reported as `null` during integration startup.

**What Changed:**
- **Mandatory RF Features:** Introduced a whitelist for core features (`windowState`, `unreach`) that should always be created even when initially `null`.
- **Optional Features Guard:** Restored the `supportedOptionalFeatures` check so features like `lowBat` are correctly discovered when initially `null`.
- **Accurate Sensor States:** Refactored `HcuBinarySensor` classes so that `null` values map to an `unknown` state in Home Assistant, instead of defaulting to `False` (e.g., showing a device as "Connected" when its unreach state is actually unknown).
- **Code Maintainability:** Extracted complex logic into a `_should_skip_null_feature` helper function.

**Files Changed:**
- `custom_components/hcu_integration/discovery.py` — Hardware support guard logic extraction and fix.
- `custom_components/hcu_integration/const.py` — Added `MANDATORY_RF_FEATURES` whitelist.
- `custom_components/hcu_integration/binary_sensor.py` — Refactored null value handling for boolean sensors.
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.21.2.

---
## 1.21.1 - 2026-03-10

### 🐛 Bug Fixes

**Restore Legacy Group Discovery (Issue #294)**

Resolved a regression introduced in version 1.20.0 that incorrectly filtered out user-created groups assigned to rooms (e.g., "Extended Linked Switching Groups"). This restoration ensures all groups are discovered correctly by removing hardcoded room-group filters. Users can continue to hide unwanted group types using the existing "Hide Groups" configuration option.

**What Changed:**
- Removed hardcoded filtering logic in `discovery.py` that skipped groups with `metaGroupId`.
- Removed `ROOM_BASED_SWITCHING_GROUP_TYPES` constant from `const.py`.
- Cleaned up obsolete log messages and counters related to room group filtering in `discovery.py`.
- Verified that all group types are now correctly discovered and respect the "Hide Groups" configuration.

**Files Changed:**
- `custom_components/hcu_integration/discovery.py` — Removed room group filtering.
- `custom_components/hcu_integration/const.py` — Removed unused constant.
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.21.1.

---
## 1.21.0 - 2026-03-09

### 🐛 Bug Fixes

**Fix False Press Events During Startup and Reload (Issue #183, PR #288)**

Fixed a race condition where button devices (especially HmIP-FCI6) triggered false `PRESS_SHORT` events during Home Assistant startup or integration reload.

**Root Cause:**
The WebSocket listener starts receiving events *before* the initial system state is fetched via `get_system_state()`. Events arriving during this window are processed against an empty device state, causing `_detect_timestamp_based_button_presses()` to treat every initial timestamp as a "change" and fire false button press events.

**What Changed:**
- Added `_initial_state_loaded` flag to `HcuCoordinator` — set to `False` during initialization, `True` after `get_system_state()` completes
- `_handle_event_message()` now ignores all `HMIP_SYSTEM_EVENT` messages until the flag is set
- On integration reload, a fresh `HcuCoordinator` is created, so the guard is automatically re-applied

**Impact:**
- ✅ No more false button press events during startup or reload
- ✅ No impact on normal event processing after initialization
- ✅ Existing `MULTI_MODE_INPUT_CHANNEL` exclusion (v1.18.7) continues to prevent false events during normal operation

### 📝 Files Changed

- `custom_components/hcu_integration/__init__.py` — Startup safeguard for event processing
- `tests/test_issue_183.py` — Tests for the startup safeguard and channel exclusion
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.21.0

---
## 1.20.0 - 2026-03-08

### ✨ New Features

**Prepared Advanced Group Types (HEATING_COOLING_DEMAND, HOT_WATER)**

Added support for three previously ignored Homematic IP group types. These groups are **conditionally exposed** — they only appear when physical devices are actually assigned to them, preventing empty entities from cluttering the UI.

- `HEATING_COOLING_DEMAND_BOILER` → `binary_sensor` (heat demand indicator)
- `HEATING_COOLING_DEMAND_PUMP` → `binary_sensor` (heat demand indicator)
- `HOT_WATER` → `switch` (hot water profile control)

> **💡 Why do I see "Heating Cooling Demand" entities?**
> Your HCU automatically assigns thermostat radiator valves to these groups. The HCU aggregates all valve positions across your home to calculate a single answer: *"Does the boiler need to fire right now?"*
> 
> Even without a physical Homematic IP boiler actuator (like HmIP-WHS2), you can use this binary sensor in Home Assistant to:
> - **Control a third-party relay** (e.g., a Shelly or Zigbee plug) connected to your boiler
> - **Build energy dashboards** tracking when your boiler is demanded vs idle
> - **Create automations** like *"If heatDemand has been off for 30 minutes, reduce boiler standby temperature"*
> 
> The `HOT_WATER` entity will only appear when you configure a hot water profile with a physical actuator in the Homematic IP app.

New entity classes added:
- `HcuGroupBinarySensor` — Base class for group-level binary sensors
- `HcuHeatDemandBinarySensorGroup` — Boiler/pump heat demand indicator

**Human-Readable Group Labels**

Group labels that use ALL_CAPS_UNDERSCORED naming (e.g., `HOT_WATER`) are now automatically formatted to title case (`Hot Water`) in both entity names and device registry entries.

### 🐛 Bug Fixes

**Fix Zombie Group Devices Not Being Cleaned Up**

Fixed a bug where orphaned group devices persisted in the Home Assistant device registry even after they were no longer discovered.

- **Root Cause:** `valid_device_ids.add(group_id)` was called *before* the `metaGroupId` skip check, marking filtered groups as "valid" and preventing the cleanup logic from removing them.
- **Fix:** Moved `valid_device_ids.add(group_id)` to after all skip checks, so the existing registry cleanup correctly identifies and removes orphaned group devices.

### 🔧 Improvements

**Room-Based Switching Groups Now Filtered**

Auto-created room groups (`SWITCHING`, `LIGHT`, `EXTENDED_LINKED_SWITCHING` with `metaGroupId`) are now skipped during discovery to reduce UI clutter. User-created Direct Connection groups (which do not have a `metaGroupId`) continue to be discovered normally.

> **Note:** This reverses the behavior introduced in v1.18.2/v1.18.3 (Issue #146), which allowed all `metaGroupId` groups. Users who need room-based switching groups can request a configuration option in a future release.

### 📝 Files Changed

- `custom_components/hcu_integration/discovery.py` — Advanced group mappings, conditional exposure, room-group filtering, zombie cleanup fix
- `custom_components/hcu_integration/entity.py` — Label formatting for entity names and device registry
- `custom_components/hcu_integration/binary_sensor.py` — New group binary sensor classes
- `custom_components/hcu_integration/manifest.json` — Version bump to 1.20.0

---
## 1.19.11 - 2026-03-07

### ✨ New Features
- Exposed 11 new diagnostic data points for HmIP-SWSD-2 smoke detectors (dirt levels, degradation, operations days, heat indicators, test timestamps).
- Added `HcuTimestampSensor` mapping millisecond UNIX timestamps natively into Home Assistant datetime values.

### 🐛 Bug Fixes
- Restored `meta` and `switchVisualization` state attributes that were accidentally hidden behind the advanced debugging configuration flag in the previous update.
- Improved robustness of the API timestamp parsing to prevent datetime overflow exceptions in case of faulty smoke detector data.

## 1.19.10 - 2026-02-09

### 🐛 Bug Fixes
- Fixed an error during setup #275

## 1.19.9 - 2026-02-04

### ✨ New Features
- show groups as service
- add firmware readonly entities for devices

### ✅ Update Note
This release has been **thoroughly tested**. However, it is always recommended to **create a backup before updating**.

### 🧹 Browser Cache Note
Some of these changes are cached by your browser. After updating, please hard refresh / reload the page to ensure all changes are applied.

## 1.19.8 - 2026-02-02

### ✨ New Features
- Added HmIP-DRDI3
- Prepared group **EXTENDED_LINKED_GARAGE_DOOR**.

### ✅ Update Note
This release has been **thoroughly tested**. However, it is always recommended to **create a backup before updating**.

### 🧹 Browser Cache Note
Some of these changes are cached by your browser. After updating, please hard refresh / reload the page to ensure all changes are applied.

## 1.19.7 - 2026-01-27

### ✨ New Features
- Added **meta group** and **switchVisualization** as extra state attributes.
- Going forward, newly discovered devices will be automatically assigned to the corresponding Home Assistant area — **if the Homematic IP areas already exist in Home Assistant.**
- Move Connectivity, Low Battery, Duty Cycle, and RSSI sensors to the **Diagnostic category**.
- Prepared groups **EXTENDED_LINKED_NOTIFICATION** and **EXTENDED_LINKED_WATERING**.
- Added logic **to clean up unused / orphaned entities** from the entity registry.

### ✅ Update Note
This release has been **thoroughly tested**. However, it is always recommended to **create a backup before updating**.

### 🧹 Browser Cache Note
Some of these changes are cached by your browser. After updating, please hard refresh / reload the page to ensure all changes are applied.

## 1.19.6 - 2026-01-23

### ⚠️ BREAKING CHANGES
- **Eco mode can no longer be set via heating groups**  
  (#268) Eco mode has been disabled for heating groups. To enable Eco mode globally, use the service hcu_integration.activate_eco_mode.

### ✨ New Features
- Add translations for events and buttons.
- add extra attribute window_state to the HcuClimate entity.

### ✅ Update Note
This release has been **thoroughly tested**. However, it is always recommended to **create a backup before updating**.

### 🧹 Browser Cache Note
Some of these changes are cached by your browser. After updating, please hard refresh / reload the page to ensure all changes are applied.

## 1.19.5 - 2026-01-13

### ⚠️ BREAKING CHANGES
- **WINDOW state supported only for `ROTARY_HANDLE_CHANNEL` (HmIP-SRH) (#175)**  
  For all other devices, these entities will be removed. Non-available entities must be deleted manually via **Settings -> Devices & Services -> Entities**.  
  Tip: Filter by **integration** and the status **"not available"** to make cleanup easier. You can also delete multiple entities/devices at once.

### 🐛 Bug Fixes
- **Add `shutterLevel` to move the tilt cover-groups (#216)**

### ✨ New Features
- Add **Identify** button for DIN rail devices with new logic that evaluates the optional functions of the devices.
- Add configuration option to **disable groups**.
- Add configuration option **Advanced Debugging** to view the raw `HMIP_EVENT_DATA`.
- Add translations for **window states**.
- Add state icons for **tilt window**.
- Add additional translations for configuration.

### ✅ Update Note
This release has been **thoroughly tested**. However, it is always recommended to **create a backup before updating**.
  
## 1.19.4 - 2026-01-05

### ✨ New Features

- Add extra attribute is_group:False to none group entities
- Add extra attribute device_id, channel_index, and functional_channel_type in all entities
- Add extra attribute group type in all group entities
- Add #254 air pressure for ELV-SH-CAP
- Add #254 air quality for HmIP-SFD
- add "ELV-" serial numbers to device info

## 1.19.3 - 2026-01-03

### 🐛 Bug Fixes

- **Add effects in lowercase to prepare for hacs default**
- **rollback heating preset mode logic to prevent showing cooling profiles from issue #170 and open API Issue in #229**
- **add secondaryshadinglevel on shading groups**

### ✨ New Features

- add icons for services, effects and climate profiles
  
## 1.19.2 - 2025-12-29

### 🐛 Bug Fixes

- **Fix Issue Climate Visualisation (Issue #164)**
- **Heating Profiles Control (Issue #170)**
- **Add translations for service turn on with time and light effects**

### ✨ New Features

- serial number in device info incl. HCU
- Add HMIP-MP3P
- Add SimpleColor for HCU TOPLIGHT and HmIPW-WRC6
- Add Attribut is_group in groups
- Add impulse button for HmIP-WGC
- Add service send_api_command
- prepare for default HACS integration

## 1.19.1 - 2025-12-16

### 🐛 Bug Fixes

**Fix Zombie Groups and Registry Cleanup (Issue #185)**

Fixed an issue where "zombie" groups (empty groups or groups deleted in HCU) persisted in the Home Assistant device registry as orphaned entities.

- **Automated Registry Cleanup**: Implemented a robust cleanup mechanism that automatically removes devices and groups from the Home Assistant registry if they are no longer reported by the HCU API.
- **Initialization Fix**: Fixed a bug where the `config_entry` was not correctly accessible in the `HcuCoordinator`, which could cause issues during entity setup.
- **Improved Group Logic**: Refined the logic for identifying valid groups to ensure only functional groups are discovered.

## 1.19.0 - 2025-12-15

### ✨ New Features

**Initial Configuration OEM Selection**

Added a new step to the initial configuration flow that allows users to select which third-party OEMs (like Philips Hue) to import *before* the integration is fully set up.
- **Improved UX**: Uses a clean multi-select list instead of individual boolean toggles, improving readability (e.g., "Philips Hue" instead of "import_Philips%20Hue").
- Users can now filter out unwanted third-party bridges immediately.
- The same selection logic is available in "Configure" options after setup to change these settings later.

### 🐛 Bug Fixes

**Correct 3rd Party Device Identification (Issue #177)**

Fixed incorrect identification of third-party devices (like Philips Hue) which were previously defaulting to "eQ-3" manufacturer.
- Devices now correctly report their actual manufacturer (e.g., "Philips Hue").
- Enhanced detection logic prioritizes explicit OEM fields and specific Hue model identifiers.
- Fixed handling of manufacturer names with spaces or special characters in the Options flow.

### 🔧 Improvements

**Robust Device Removal**

- Improved logic for removing devices when their OEM is disabled in options.
- Device removal now works reliably even if the HCU is temporarily unreachable, using robust fallback identification.
- Refactored internal logic for cleaner code and better maintainability.
## 1.18.7 - 2025-12-13

### 🐛 Bug Fixes

**Fix False Button Press Events (Issue #183)**
- Fixed an issue where "ghost" button press events were triggered for multi-mode input channels during configuration updates or cyclic status reports.
- `MULTI_MODE_INPUT_CHANNEL` types are now correctly excluded from timestamp-based event detection and rely solely on explicit device channel events.

### ✨ New Features

**Expanded Button Device Support**
- Added explicit support for `HmIP-FCI6` (Contact Interface 6-channel) and `HmIPW-DRI16` (Wired Input Module 16-channel) to generic button event discovery.
- These devices will now properly create event entities for button presses.

## 1.18.6 - 2025-12-13

### 🐛 Bug Fixes

**Fix Shutter Group Classification**
- Fixed an issue where cover groups containing only shutter devices (e.g. HmIP-BROLL) were incorrectly classified as `BLIND` because `secondaryShadingLevel` (tilt) was present but `None` in the API response.
- These groups are now correctly classified as `SHUTTER` with appropriate features.

### 🔧 Improvements

**Refactor Test Assertions**
- Simplified feature assertions in `test_cover.py` to use strict equality checks, addressing code review feedback.

## 1.18.5 - 2025-12-13

### 🐛 Bug Fixes

**Fix Cover Entity Behavior and Test Improvements**

Addresses comprehensive feedback for PR #210, improving `HcuCoverGroup` logic, rounding precision, validity checks, and test coverage.

**What Changed:**
- **Cover Groups:**
  - `HcuCoverGroup` now correctly uses `primaryShadingLevel` (position) and `secondaryShadingLevel` (tilt), fixing errors from using device-specific properties.
  - Added explicit support for `OPEN_TILT`, `CLOSE_TILT`, and `STOP_TILT` capabilities.
  - Dynamic `device_class` assignment: `BLIND` if tilt supported, otherwise `SHUTTER`.
- **Logic & Safety:**
  - Improved `round()` logic for position calculations to prevent off-by-one errors (e.g. 99.6% -> 100%).
  - Added robustness checks to `async_set_cover_tilt_position` to prevent crashes when current level is unknown.
  - Added proper logging configuration to `cover.py`.
- **Testing:**
  - Major refactoring of `tests/test_cover.py` to use `pytest.mark.parametrize` for cleaner, more robust tests.
  - Added specific test cases for group properties, device class detection, and tilt-level passing.

**Impact:**
- ✅ Reliable control and status reporting for Cover Groups.
- ✅ Correct `device_class` icons and behaviors in Home Assistant UI.
- ✅ More accurate position feedback.
- ✅ Enhanced error handling and stability.

---

## 1.18.4 - 2025-12-12

### 🐛 Bug Fixes

**Fix Cover Entities Regression (Issue #207)**

Fixed a critical regression where roller shutter devices (HmIP-BROLL, HmIP-FROLL) and cover groups became unavailable after updating to version 1.18.3.

**Root Cause:**
The `HcuCover` class was using non-existent methods and incorrect property references:
- Used `get_parameter_value("LEVEL")` instead of `self._channel.get("shutterLevel")`
- Used `async_set_device_parameter()` instead of `async_set_shutter_level()`
- Used `async_stop_device()` instead of `async_stop_cover()`
- `HcuCoverGroup` referenced `_group_data` instead of the correct `_group` property

**What Changed:**
- Fixed `HcuCover` to use correct channel data access (`shutterLevel`, `slatsLevel`)
- Fixed `HcuCover` to use correct API methods for shutter control
- Fixed `HcuCoverGroup` to use correct `_group` property
- Corrected position conversion between HomematicIP (0.0=open, 1.0=closed) and Home Assistant (0=closed, 100=open)
- Added `round()` for more accurate position conversions

**Impact:**
- ✅ Roller shutter devices (HmIP-BROLL, HmIP-FROLL) now work correctly
- ✅ Cover groups (SHUTTER, EXTENDED_LINKED_SHUTTER) now work correctly
- ✅ Position reporting and control functions properly

---

## 1.18.3 - 2025-12-11

### 🐛 Bug Fixes

**Fix Missing Direct Connection Groups (Issue #146)**

Fix missing entities for `EXTENDED_LINKED_SWITCHING` (Light) and `EXTENDED_LINKED_SHUTTER` (Cover) groups (Issue #146).

Ensure "Direct Connections" (user-created groups) are discovered even if they have a `metaGroupId`.

---

## 1.18.2 - 2025-12-10

### 🐛 Bug Fixes

**Fix Missing Direct Connection Groups (Issue #146)**

Fixed an issue where user-created "Direct Connection" groups (Direktverknüpfungen) of type `SWITCHING` or `LIGHT` were missing from Home Assistant.

**Root Cause:**
These groups were incorrectly filtered out by logic intended to suppress redundant auto-created "Room Groups", which share the same `metaGroupId` property as Direct Connections.

**What Changed:**
- The filter excluding `SWITCHING` and `LIGHT` groups with `metaGroupId` has been removed.
- Direct Connection groups are now correctly discovered and created as entities.
- **Note:** This may also expose auto-created Room Groups as entities, which were previously suppressed.

**Impact:**
- ✅ User-created Direct Connection groups are now available in Home Assistant.

---

## 1.18.1 - 2025-12-01

### 🐛 Bug Fixes

**Fix Redundant Duty Cycle Sensors for HCU (Issue #120)**

Fixed an issue where redundant "Duty Cycle Level" sensors were created for the main HCU device, duplicating the information already provided by the "HCU Duty Cycle" entity.

**What Changed:**
- The `dutyCycleLevel` sensor (created from device channel data) is now suppressed for the main HCU device.
- The `dutyCycle` sensor (created from the Home object data) remains the primary source for this information for the HCU.
- Access Points (HmIP-HAP) and other devices will continue to have their individual `dutyCycleLevel` sensors.

**Impact:**
- ✅ Cleaner entity list with no duplicate duty cycle sensors for the HCU.
- ✅ Resolves user confusion regarding two identical sensors.

---

## 1.18.0 - 2025-12-01

### 🏗️ Architecture Refactoring

**Extracted Service Handlers to Dedicated Module**

Improved code organization and maintainability by extracting all service handlers from `__init__.py` into a new `services.py` module.

#### What Changed

1. **New `services.py` Module**
   - All 7 service handlers moved to dedicated module
   - `async_handle_play_sound()`
   - `async_handle_set_rule_state()`
   - `async_handle_activate_party_mode()`
   - `async_handle_activate_vacation_mode()`
   - `async_handle_activate_eco_mode()`
   - `async_handle_deactivate_absence_mode()`
   - `async_handle_switch_on_with_time()`
   - Added `async_register_services()` and `async_unregister_services()` functions
   - Single source of truth for `INTEGRATION_SERVICES` list

2. **Slimmed Down `__init__.py`**
   - Reduced from ~550+ lines to ~385 lines
   - `async_setup_entry()` reduced from ~200 lines to ~40 lines
   - Removed 9 nested function definitions
   - Cleaner imports and better separation of concerns
   - `HcuCoordinator` class now focused solely on WebSocket/event handling

#### Benefits

- ✅ Better code organization following Home Assistant best practices
- ✅ Service handlers are now testable in isolation
- ✅ Easier to maintain and extend
- ✅ Reduced complexity in main integration file

### 🐛 Bug Fixes

**Fix Entity State Updates Not Being Received (Critical)**

Fixed a critical bug introduced during refactoring where entities (alarm panel, sensors, switches, etc.) would not receive state updates from the HCU after commands were sent.

**Root Cause:**
The event message path was incorrectly simplified during refactoring. Events from the HCU WebSocket are nested at `body.eventTransaction.events`, not `body.events`.

**What Was Broken:**
- Alarm control panel stuck in "Arming" state after activation
- All entity states not updating from HCU push events
- Only initial state was displayed, no real-time updates

**What Was Fixed:**
```python
# Before (broken)
events = body.get("events", {})

# After (correct)
events = body.get("eventTransaction", {}).get("events", {})
```

**Impact:**
- ✅ All entities now receive real-time state updates
- ✅ Alarm panel correctly shows Armed/Disarmed states
- ✅ All device state changes reflected immediately in Home Assistant

### 🔧 Code Quality Improvements

- Removed unused imports from `__init__.py`
- Standardized type hints across service module
- Improved logging messages for conciseness
- Removed redundant `self.entry` attribute (using `self.config_entry` from base class)

### 📝 Files Changed

- `custom_components/hcu_integration/__init__.py` - Major refactoring, slimmed down
- `custom_components/hcu_integration/services.py` - **NEW FILE** - Service handlers module

---

## 1.17.6 - 2025-11-29

### 🐛 Bug Fixes

**Fix Connectivity Entities Misassignment (Issue #120)**
- Fixed an issue where `HmIP-WLAN-HAP` devices were not being correctly excluded from the HCU device group.
- This caused connectivity entities (like `unreach`) to be assigned to the main HCU device instead of the WLAN Access Point.
- Added `HmIP-WLAN-HAP` to the list of excluded device prefixes.

## 1.17.5 - 2025-11-29

### 🐛 Bug Fixes

**Fix OnTime Selection Regression (Issue #161)**
- Fixed a regression where the `switch_on_with_time` service was not correctly selecting the "WithTime" API endpoint.
- Switches now correctly turn on for the specified duration.

---

## 1.17.4 - 2025-11-28

### ✨ New Features

**Climate Valve Visualization (#164)**
- Added `valve_position` attribute to climate entities.
- Returns the **maximum** valve position of all devices in the heating group, representing peak demand.

**HmIP-STV Support (#163)**
- Added support for Tilt/Vibration sensors (HmIP-STV).
- Mapped `ACCELERATION_SENSOR_CHANNEL` to `HcuGenericSensor` feature to ensure correct entity creation.

**OnTime Selection for Switches (#161)**
- Added `hcu_integration.switch_on_with_time` service.
- Allows turning on switches for a specific duration (in seconds).
- Supports `on_time` parameter in `HcuApiClient`.

### 🐛 Bug Fixes

**Entity Prefix Fix (#158)**
- Fixed issue where `entity_prefix` was not correctly applied to Entity IDs.
- Logic now correctly handles prefixing for both main and child entities.

**Robustness Improvements**
- **Service Calls**: `switch_on_with_time` service now safely handles missing `entity_id` or `on_time` parameters with clear error logging.
- **Entity Naming**: Simplified and corrected logic for constructing entity names with prefixes, ensuring consistent naming conventions.

---

## 1.17.2 - 2025-11-17

### 🐛 Critical Bug Fixes

**Fix Button Events Completely Broken - Two Critical Issues (#134)**

Fixed TWO critical bugs that broke button events since v1.15.20, affecting devices like HmIP-BRC2, HmIP-WRC2, HmIP-WRC6-A, and HmIP-WKP.

**Bug #1: DEVICE_CHANNEL_EVENT Events Don't Update UI**

**Root Cause:**
The `process_events()` method in `api.py` only handles DEVICE_CHANGED, GROUP_CHANGED, and HOME_CHANGED events. It completely ignores DEVICE_CHANNEL_EVENT messages that modern button devices send for actual button presses.

**Result:**
- Button event entities receive button presses internally
- But coordinator never calls `async_set_updated_data()`
- Home Assistant never gets notified of state changes
- **Event entities don't update in UI until integration reload!**

**What Was Fixed:**
1. Modified `_handle_device_channel_events()` to return set of device IDs
2. Merge these IDs into `updated_ids` after processing events
3. Coordinator now properly notifies Home Assistant of DEVICE_CHANNEL_EVENT state changes

**Bug #2: False Button Presses from Configuration Changes**

**Root Cause:**
Devices like HmIP-BRC2 using `SINGLE_KEY_CHANNEL` were included in timestamp-based button detection. When users changed button configuration in HomematicIP app:
1. HCU sends DEVICE_CHANGED event with updated `lastStatusUpdate`
2. Timestamp detection sees the change
3. **False "button press" event fires and triggers automations!**

These devices send explicit DEVICE_CHANNEL_EVENT messages for real button presses - they should NOT use timestamp-based detection.

**What Was Fixed:**
1. Created `DEVICE_CHANNEL_EVENT_ONLY_TYPES` constant for channel types that exclusively use DEVICE_CHANNEL_EVENT
2. Added `SINGLE_KEY_CHANNEL` and `KEY_CHANNEL` to this list
3. Modified `_extract_event_channels()` to skip these channels in timestamp-based detection

**Bonus Fix: Missing Channel Type Mappings**

Also restored three channel type mappings that were accidentally removed in v1.17.0:
- `BRAND_REMOTE_CONTROL`
- `BRAND_WALL_MOUNTED_TRANSMITTER`
- `REMOTE_CONTROL_TRANSMITTER`

**Impact:**
- ✅ Button event entities now update immediately in UI (no more waiting for integration reload!)
- ✅ No more false button events from configuration changes
- ✅ Real button presses work correctly with proper event types (press_short, press_long, etc.)
- ✅ All button device channel types now properly supported
- ✅ Both modern entity-based events and legacy `hcu_integration_event` fire correctly

**How to Apply:**
1. Update to version 1.17.2
2. Restart Home Assistant
3. Test button presses - events should fire immediately and UI should update

**Files Changed:**
- `custom_components/hcu_integration/__init__.py` - Fixed DEVICE_CHANNEL_EVENT UI update issue and false positive detection
- `custom_components/hcu_integration/const.py` - Added DEVICE_CHANNEL_EVENT_ONLY_TYPES and missing channel mappings

**Reported by:** Community users in Issue #134 with detailed diagnostic logs
**Affects:** Versions 1.15.20 - 1.17.1 (all button devices, especially HmIP-BRC2/WRC2)
**Fixed in:** Version 1.17.2
## 1.17.1 - 2025-11-17

### 🐛 Critical Bug Fix

**Fix Button Events Completely Broken - Restore Missing Channel Type Mappings**

Fixed a critical regression introduced in v1.17.0 where button events stopped working entirely for devices using certain channel types.

**Root Cause:**

In v1.17.0 (commit d4da009), a refactoring removed the dynamic channel type mapping loop and replaced it with explicit mappings. However, THREE critical channel types were removed from `EVENT_CHANNEL_TYPES` but were NEVER added to `HMIP_CHANNEL_TYPE_TO_ENTITY`:
- `BRAND_REMOTE_CONTROL`
- `BRAND_WALL_MOUNTED_TRANSMITTER`
- `REMOTE_CONTROL_TRANSMITTER`

This caused any device using these channel types to:
1. NOT have button event entities created during discovery
2. NOT fire any button events (neither modern entity-based events nor legacy hcu_integration_event)
3. Be completely non-functional for button presses

**What Was Fixed:**

1. **Restored Missing Channel Types**: Added all three missing channel types back to `EVENT_CHANNEL_TYPES`
2. **Added Explicit Mappings**: Created explicit `HcuButtonEvent` mappings for all three channel types in `HMIP_CHANNEL_TYPE_TO_ENTITY`
3. **Comprehensive Coverage**: Ensures all button devices work regardless of which channel type their firmware reports

**Impact:**
- ✅ Button events now work for ALL button devices
- ✅ Devices using BRAND_REMOTE_CONTROL, BRAND_WALL_MOUNTED_TRANSMITTER, or REMOTE_CONTROL_TRANSMITTER channel types are now functional
- ✅ Both modern entity-based events and legacy hcu_integration_event now fire correctly
- ✅ No breaking changes - existing working devices continue to work

**How to Apply:**
1. Update to version 1.17.1
2. Restart Home Assistant
3. Button events should immediately start working

**Files Changed:**
- `custom_components/hcu_integration/const.py` - Added missing channel type mappings

**Reported by:** Community users experiencing broken button events after v1.15.20
**Affects:** Version 1.17.0 (all button devices using the three missing channel types)
**Fixed in:** Version 1.17.1

---

## 1.17.0 - 2025-11-17

### 🐛 Critical Bug Fixes

**Fix Missing Button Events for Multiple Device Types - Issues #134, #98**

Fixed critical issues where button press events were not firing for several device types, preventing users from creating automations based on button presses.

**Devices Affected:**
- **HmIP-WRC2** (Wall Remote Control 2-button)
- **HmIP-BRC2** (Brand Wall Remote Control 2-button)
- **HmIP-WRC6-A** (Wall Remote Control 6-button)
- **HmIP-WKP** (Keypad)
- **HmIP-BSL** (Brand Switch with Notification Light)

**Root Causes:**

1. **Missing Channel Type Mappings (Issue #134)**: Six channel types used by button devices were missing from `HMIP_CHANNEL_TYPE_TO_ENTITY`, preventing event entity creation:
   - `KEY_CHANNEL` (HmIP-WRC2, HmIP-BRC2)
   - `WALL_MOUNTED_TRANSMITTER_CHANNEL` (HmIP-WRC6-A)
   - `KEY_REMOTE_CONTROL_CHANNEL` (HmIP-WKP)
   - `SWITCH_INPUT_CHANNEL`, `SINGLE_KEY_CHANNEL`, `MULTI_MODE_INPUT_CHANNEL`

2. **Multi-Function Channel Issue (Issue #98)**: HmIP-BSL uses `NOTIFICATION_LIGHT_CHANNEL` for dual purposes (LED backlight control AND button input). The integration only created light entities, missing the button event functionality.

**What Was Fixed:**

1. **Added Missing Channel Mappings**: All six button channel types now properly map to `HcuButtonEvent` entity class
2. **Multi-Function Channel Support**: Created `MULTI_FUNCTION_CHANNEL_DEVICES` constant to identify channels serving multiple purposes
3. **Dual Entity Creation**: HmIP-BSL now creates BOTH light entities (for LED control) AND button event entities (for button presses)
4. **Enhanced Logging**: Added debug logging showing device type, channel index, and functions when creating multi-function channel entities

**Impact:**
- ✅ Button events now fire for all affected devices
- ✅ All button press types work: `PRESS_SHORT`, `PRESS_LONG`, `PRESS_LONG_START`, `PRESS_LONG_STOP`
- ✅ HmIP-BSL buttons functional alongside LED backlight control
- ✅ Users can now create automations for previously non-functional buttons

**Fix Multicolor Issues for HmIP-BSL and Similar Devices - Issue #112**

Fixed color control issues where setting certain colors (particularly ORANGE) would fail with API errors.

**Root Cause:**

The HCU API only officially supports 8 colors for `simpleRGBColorState` devices:
- BLACK, BLUE, GREEN, TURQUOISE, RED, PURPLE, YELLOW, WHITE

Despite ORANGE being defined in device specifications, the HCU API does not accept it and returns errors when attempting to set it.

**What Was Fixed:**

1. **Removed ORANGE Color Support**:
   - Removed `HMIP_COLOR_ORANGE` constant and all references
   - Removed ORANGE from `HMIP_RGB_COLOR_MAP`
   - Updated color mappings in both `HcuLight` and `HcuNotificationLight` classes

2. **Remapped Orange Hue Range**:
   - Hues 0-30° now map to RED (closer to red on color wheel)
   - Hues 30-90° now map to YELLOW (expanded to include orange range)
   - Users selecting orange colors will get the closest supported alternative

3. **Unified Color Conversion Logic**:
   - Extracted duplicated `_hs_to_simple_rgb()` methods into shared module-level helper
   - Unified hue boundaries between `HcuLight` and `HcuNotificationLight` for consistency
   - Both classes now use identical color mapping algorithm

**Impact:**
- ✅ Color changes no longer fail with API errors
- ✅ Consistent color behavior across all simple RGB devices
- ✅ Orange hue selections gracefully map to RED or YELLOW
- ✅ Better maintainability through shared color conversion logic

### ✨ Improvements

**Enhanced Group Discovery Diagnostics - Issue #146**

Added comprehensive logging to help diagnose missing group entities and understand group discovery behavior.

**What Was Added:**

1. **Discovery Statistics**:
   - Counts groups successfully created
   - Tracks auto-created meta groups that are skipped
   - Reports unknown group types that couldn't be mapped

2. **Detailed Per-Group Logging**:
   - Debug logs show each created group with type, label, and ID
   - Warning logs alert for unknown group types with user-friendly messages
   - Info summary shows discovery statistics

3. **Meta Group Filtering**:
   - Auto-created SWITCHING and LIGHT meta groups are intentionally skipped (reduces entity clutter)
   - Debug logs explain why each meta group is skipped
   - User-created functional groups still discovered normally

4. **Robustness Improvements**:
   - Added defensive null-checking for group IDs
   - Prevents silent failures when HCU API omits group ID field
   - Debug logging when groups are skipped due to missing data

**Example Log Output:**
```
Group discovery summary: 12 created, 8 skipped (meta groups), 0 unknown types
```

**Impact:**
- ✅ Users can easily diagnose why groups aren't appearing
- ✅ Clear guidance to report missing group type support
- ✅ Better visibility into integration's group discovery process
- ✅ Reduced entity clutter from unwanted auto-generated groups

**Enhanced Error Logging with Device Context - PR Review Feedback**

Improved error messages during entity discovery to include device ID and channel index for easier debugging.

**What Was Enhanced:**

All entity creation error messages now include:
- **Device ID**: Identifies which specific device encountered the error
- **Channel Index**: Pinpoints the exact channel that failed
- **Feature/Type Info**: Shows what was being created when error occurred

**Before:**
```
Failed to create entity for feature windowState (HcuWindowStateSensor): ...
```

**After:**
```
Failed to create entity for device 3014F711A000123456789ABC, channel 1, feature windowState (HcuWindowStateSensor): ...
```

**Impact:**
- ✅ Dramatically easier to identify problem devices when users report issues
- ✅ Channel-specific errors can be diagnosed without guesswork
- ✅ Helps developers quickly locate and fix device-specific compatibility issues

### 🔧 Code Quality & Maintainability

**Refactored Color Conversion Logic**

- Extracted duplicated `_hs_to_simple_rgb()` method from both `HcuLight` and `HcuNotificationLight` classes
- Created shared `_convert_hs_to_simple_rgb()` module-level helper function
- Reduced code duplication by ~60 lines while maintaining identical behavior
- Comprehensive docstring with Args and Returns documentation
- Both light classes now delegate to the same helper for consistent color mapping

**Extracted Magic Numbers to Named Constants**

- Created `_LOW_SATURATION_THRESHOLD = 20` constant for color conversion
- Improves code clarity and makes threshold easily adjustable
- Documents that low saturation values are interpreted as white

**Improved Documentation Accuracy**

- Clarified color hue range descriptions in docstrings
- Removed misleading "60-degree divisions" reference
- More accurately describes varied hue range sizes (RED=45°, YELLOW=60°, PURPLE=75°)
- Updated comments to reflect actual HCU API support limitations

**Enhanced Defensive Programming**

- Added null-checking for group IDs during discovery
- Prevents crashes when HCU API omits expected fields
- Debug logging for skipped invalid groups

### 📝 Files Changed

- `custom_components/hcu_integration/const.py` - Added button channel mappings, removed ORANGE constant, added multi-function device config
- `custom_components/hcu_integration/discovery.py` - Multi-function channel support, enhanced group logging, defensive null-checks, improved error messages
- `custom_components/hcu_integration/light.py` - Removed ORANGE support, refactored color conversion, extracted constants, unified color boundaries

### 🙏 Acknowledgments

**Issues Addressed:**
- Issue #134 - Button events for WRC2/BRC2/WRC6-A/WKP (reported by community)
- Issue #98 - HmIP-BSL button events not firing
- Issue #112 - Multicolor/ORANGE color issues
- Issue #146 - Missing group entities diagnostics

**Code Review:**
- Special thanks to Gemini Code Assist for thorough code review feedback that led to significant improvements in code quality, maintainability, and error diagnostics

---

## 1.16.2 - 2025-11-15

### Fixes & Improvements

- **Backward Compatibility for Button Events**: Ensured that both modern, entity-based events and the legacy `hcu_integration_event` are fired for button presses. This maintains compatibility with existing user automations while introducing the new event system.
- **Refactored Event Handling Logic**: Simplified and improved the internal logic for detecting and handling button press events, increasing code readability and maintainability.

---

## 1.16.0 - 2025-11-15

### Features

- **Added Support for New Devices**:
  - `HmIP-WRC2`
  - `HmIP-BRC2`
  - `HmIP-WRC6-A`
- **Enhanced Button Events**: Events for newly supported devices include `press_short`, `press_long`, `press_long_start`, and `press_long_stop`.

### Fixes & Improvements

- **Refactored Event Handling**: Migrated button-like devices to a modern, entity-based event system for more consistent and reliable event handling.
- **Fixed Stateless Button Presses**: Corrected an issue where stateless button presses were not being correctly processed.

## 1.15.19 - 2025-11-13

### Fixes & Improvements

Fixed Light Control for Notification Devices (HmIP-BSL, etc.): Corrected an issue where setting the color or brightness on lights using the `NOTIFICATION_LIGHT_CHANNEL` (e.g., HmIP-BSL) would sometimes fail to visually turn the light on (the "invisible light" bug).

The HcuLight entity's `turn_on` and `turn_off` methods now explicitly manage the `opticalSignalBehaviour` state, ensuring the physical LED function is activated and deactivated correctly in conjunction with color/brightness settings.

API Improvement: Added support for the `/hmip/device/control/setSimpleRGBColorDimLevelWithTime` endpoint to enable future support for transitions/ramp times on simple RGB devices.

---

## Version 1.15.18 - 2025-11-13

### 🐛 Bug Fixes

**Fix API Endpoints and Remove Invalid Parameters - PR #129**

Fixed critical API integration issues identified through diagnostic file analysis and official HCU API documentation review.

#### Issues Addressed

1. **Incorrect RGB Color Control Endpoint**
   - **Problem**: Integration was calling `/setSimpleRGBColorState` endpoint which doesn't exist in the HCU API
   - **Fix**: Corrected endpoint to `/setSimpleRGBColorDimLevel` (matches API documentation section 6.8.1.26)
   - **Impact**: RGB color control for devices like HmIP-BSL now works correctly

2. **Invalid rampTime Parameter Usage**
   - **Problem**: Integration was sending `rampTime` parameter to endpoints that don't accept it:
     - `/setDimLevel` doesn't accept `rampTime`
     - `/setColorTemperatureDimLevel` doesn't accept `rampTime`
     - `/setHueSaturationDimLevel` doesn't accept `rampTime`
   - **Fix**: Implemented dynamic endpoint selection:
     - When `ramp_time` is provided: use `*WithTime` variant endpoints
     - When `ramp_time` is `None`: use base endpoints without the parameter
   - **Added Endpoints**:
     - `SET_DIM_LEVEL_WITH_TIME` → `/setDimLevelWithTime`
     - `SET_COLOR_TEMP_WITH_TIME` → `/setColorTemperatureDimLevelWithTime`
     - `SET_HUE_WITH_TIME` → `/setHueSaturationDimLevelWithTime`
   - **Impact**: Light transitions now work correctly without API errors

3. **Invalid onLevel Parameter**
   - **Problem**: Integration was sending `onLevel` parameter to switch commands
   - **Analysis**: Diagnostic file confirmed switches only support boolean `on` field, not `onLevel`
   - **Fix**: Removed `onLevel` parameter from:
     - `async_set_switch_state()` in `api.py`
     - `_call_switch_api()` in `switch.py`
     - `_call_switch_api()` (unused) in `siren.py`
   - **Impact**: Switch commands no longer send invalid parameters

#### Code Quality Improvements

1. **Extracted Helper Method**
   - Created `_get_api_path_with_ramp_time()` helper method following DRY principles
   - Eliminated code duplication across three light control methods
   - Centralized API path selection logic with clear documentation

2. **Organized Constants**
   - Sorted `API_PATHS` dictionary alphabetically for improved readability and maintainability

3. **Removed Dead Code**
   - Deleted unused `_call_switch_api()` method from `HcuSiren` class

#### Validated "Undocumented" Fields

Confirmed these fields are **valid** per diagnostic file analysis, despite not being in official documentation:
- `vaporAmount` - HmIP-BWTH Wall Thermostat (absolute humidity in g/m³)
- `valvePosition` - HmIP-FALMOT-C12 Floor Heating Controller (valve position percentage)
- `dutyCycleLevel` - HmIP-HCU1 Home Control Unit (duty cycle level percentage)

These fields are retained in the integration as they contain valid device data.

#### Technical Details

**Files Modified**:
- `custom_components/hcu_integration/const.py` - Added WithTime endpoints, sorted API_PATHS
- `custom_components/hcu_integration/api.py` - Fixed endpoint selection, removed invalid parameters, added helper method
- `custom_components/hcu_integration/light.py` - No changes (uses corrected API)
- `custom_components/hcu_integration/switch.py` - Removed onLevel parameter
- `custom_components/hcu_integration/siren.py` - Removed onLevel parameter and dead code

**Documentation References**:
- HCU API Documentation sections 6.8.1.7-9 (Dim Level)
- HCU API Documentation sections 6.8.1.8-9 (Color Temperature)
- HCU API Documentation sections 6.8.1.15-16 (Hue/Saturation)
- HCU API Documentation section 6.8.1.26 (RGB Color)

---

## Version 1.15.15 - 2025-11-13

### 🐛 Bug Fix

**Fix Home-Level Entities Being Assigned to HAP Instead of HCU - Issue #120**

Fixed a bug where home-level entities (duty cycle, radio traffic, alarm, vacation mode) were being incorrectly assigned to HAP (Home Assistant Proxy) devices instead of the actual HCU in multi-access-point setups.

#### Root Cause

The primary HCU selection logic in `api.py` had several issues:

1. **Incomplete Model Type List**: The `HCU_MODEL_TYPES` constant only included "HmIP-HCU-1" and "HmIP-HCU1-A", missing other HCU variants
2. **No HAP Exclusion**: HAP/DRAP devices weren't explicitly excluded from selection
3. **Strict Matching**: Only exact model type matches were accepted, not flexible pattern matching
4. **Fallback Issue**: When no exact match was found, the code fell back to `home.accessPointId`, which often points to a HAP device in multi-access-point configurations

This caused the integration to incorrectly assign home-level entities to the HAP device instead of the main HCU.

#### The Fix

Implemented a robust 3-tier primary HCU selection strategy in `api.py:_update_hcu_device_ids()`:

**Code Improvements**
- Removed dependency on incomplete `HCU_MODEL_TYPES` constant
- Defined `HAP_DRAP_PREFIXES` as module-level constant following PEP 8 conventions
- Updated both initial HCU collection and primary selection to use flexible pattern matching with `startswith("HmIP-HCU")`
- This ensures consistent matching logic throughout the entire method

**Strategy 1: Flexible HCU Pattern Matching**
- Match any device with `modelType` starting with `"HmIP-HCU"`
- This covers all known models ("HmIP-HCU-1", "HmIP-HCU1-A") and future variants
- Explicitly exclude `"HmIP-HAP"` and `"HmIP-DRAP"` prefixes using module-level constant

```python
# Module-level constant
HAP_DRAP_PREFIXES = ("HmIP-HAP", "HmIP-DRAP")

# Initial HCU collection using flexible pattern matching
hcu_ids = {
    device_id
    for device_id, device_data in self.state.get("devices", {}).items()
    if device_data.get("modelType", "").startswith("HmIP-HCU")
}

# Single-pass candidate selection
sorted_hcu_ids = sorted(hcu_ids)
primary_hcu_candidates = []
non_hap_candidates = []

for device_id in sorted_hcu_ids:
    model_type = devices.get(device_id, {}).get("modelType", "")

    if model_type.startswith(HAP_DRAP_PREFIXES):
        continue

    non_hap_candidates.append(device_id)

    if model_type.startswith("HmIP-HCU"):
        primary_hcu_candidates.append(device_id)
```

**Strategy 2: Validated accessPointId**
- Use `home.accessPointId` if it's NOT a HAP/DRAP model
- If `accessPointId` IS a HAP/DRAP, search for non-HAP alternatives
- Log warning when HAP/DRAP is detected and alternative is selected

**Strategy 3: Fallback with HAP Avoidance**
- Prefer any non-HAP/DRAP device from available access points
- Only use HAP/DRAP if absolutely no other options exist

#### Enhanced Logging

Added detailed logging to help diagnose device assignment:
- Debug logs show which selection strategy was used
- Warning logs alert when `home.accessPointId` points to HAP/DRAP
- Helps users understand device association in multi-AP setups

#### Impact

- ✅ Home-level entities now correctly link to HCU device, not HAP
- ✅ Works with any `HmIP-HCU-*` model variant (future-proof)
- ✅ Handles edge cases in multi-access-point setups
- ✅ Better diagnostics via enhanced logging
- ✅ Explicit HAP/DRAP exclusion prevents misassignment

**Reported by:** @holsteiner-kiel in Issue #120
**Affects:** Versions 1.15.14 and earlier with multi-access-point setups
**Fixed in:** Version 1.15.15

**Fix Entity Discovery Crash for Home-Level Sensors**

Fixed a crash during entity discovery when home-level sensor features (like `dutyCycle` or `carrierSense`) were found on device channels. The discovery code was incorrectly trying to instantiate `HcuHomeSensor` with device/channel arguments, causing a `TypeError`.

The fix generalizes the solution by skipping all features mapped to `HcuHomeSensor` class in the device-channel entity creation loop, as these sensors are handled separately in the home entity creation section with the correct signature.

```python
# Skip home-level sensors in device-channel loop
if mapping.get("class") == "HcuHomeSensor":
    continue
```

This prevents crashes for `dutyCycle`, `carrierSense`, and any future home-level sensors, making the discovery logic more robust.

**Fix HAP/DRAP Entities Being Linked to HCU Device**

Fixed an issue where entities from HAP (Home Assistant Proxy) and DRAP devices were incorrectly being linked to the main HCU device instead of appearing on their respective access point devices.

The root cause was that `hcu_part_device_ids` included all access point devices (HCU, HAP, DRAP). When the entity's `device_info` property checked if the device was "part of the HCU hardware complex", it would link HAP/DRAP entities to the HCU.

HAP and DRAP are separate physical devices, not parts of the HCU hardware. The fix excludes HAP/DRAP devices from `hcu_part_device_ids`:

```python
# Only include non-HAP/DRAP devices as part of HCU hardware complex
self._hcu_device_ids = set(non_hap_candidates)
```

Now HAP and DRAP devices appear as separate devices in Home Assistant with their own entities (like `dutyCycleLevel` sensors), while only the actual HCU device has home-level entities linked to it.

#### Files Changed

- `custom_components/hcu_integration/api.py` - Enhanced `_update_hcu_device_ids()` with 3-tier selection and HAP exclusion, exclude HAP/DRAP from hardware complex
- `custom_components/hcu_integration/discovery.py` - Skip home-level sensors in device-channel entity loop

---

## Version 1.15.14 - 2025-11-12

### 🐛 Critical Bug Fix

**Fix Radio Traffic Sensor Showing Incorrect Values Up to 2000% - Issue #112**

Fixed a critical bug where the Radio Traffic (carrierSense) sensor was displaying values multiplied by 100, causing readings to spike up to 2000% instead of the correct 20%.

#### Root Cause

The HCU API already transmits `carrierSense` values as percentages (e.g., 0.20 = 20%). The integration was incorrectly multiplying this value by 100 in `sensor.py`, resulting in:
- Actual HCU value: 0.20 (20%)
- Displayed value: 20.0% (0.20 × 100 = 20%)
- User report: Values spiking to 2000% (20% × 100)

#### The Fix

Removed the erroneous multiplication in `HcuHomeSensor.native_value` (`sensor.py:67-69`):

**Before (incorrect):**
```python
if self._feature == "carrierSense":
    return round(value * 100.0, 1)  # ❌ Wrong - already a percentage
```

**After (correct):**
```python
# carrierSense and dutyCycle are already in percentage from HCU
if self._feature in ("carrierSense", "dutyCycle"):
    return round(value, 1)  # ✅ Correct - just round to 1 decimal
```

#### Impact

- ✅ Radio Traffic sensor now shows correct percentage values
- ✅ No more 2000% spikes in readings
- ✅ Consistent with how HCU reports radio performance metrics
- ✅ Applies same fix to new duty cycle sensors

**Reported by:** Users in Issue #112
**Affects:** All previous versions with carrierSense sensor
**Fixed in:** Version 1.15.14

---

### ✨ New Features

**Add Duty Cycle Monitoring Entities - Issue #112**

Added comprehensive duty cycle monitoring capabilities to track radio transmission limits and network health.

#### Background

Homematic IP devices operate on sub-GHz radio frequencies with strict transmission duty cycle limits (typically 1% per hour) to comply with regulations. The HCU provides three types of duty cycle information:

1. **System-wide duty cycle** - Overall network transmission percentage
2. **Access point duty cycle levels** - Per-device metrics for HCU and additional access points (HmIP-HAP)
3. **Device duty cycle warnings** - Boolean flags when individual devices exceed their 1% limit

#### New Entities

**1. Overall Duty Cycle Sensor** (`home.dutyCycle`)
- **Type:** Percentage sensor
- **Location:** Home object (system-wide)
- **Purpose:** Monitor overall radio network transmission levels
- **Icon:** `mdi:radio-tower`
- **Default:** Disabled (enable in entity settings)
- **Value:** Rounded to 1 decimal place (e.g., 5.3%)

**2. Duty Cycle Level Sensor** (`dutyCycleLevel`)
- **Type:** Percentage sensor
- **Location:** Device channels (HCU and access points like HmIP-HAP)
- **Purpose:** Track duty cycle for each access point individually
- **Icon:** `mdi:radio-tower`
- **Default:** Disabled
- **Value:** Rounded to 1 decimal place (e.g., 13.5%)

**3. Duty Cycle Limit Binary Sensor** (`dutyCycle` boolean)
- **Type:** Binary sensor (Problem device class)
- **Location:** Device channels (most devices)
- **Purpose:** Warning flag when a specific device exceeds its 1% transmit limit
- **Default:** Disabled
- **Category:** Diagnostic
- **Value:** `on` = limit exceeded, `off` = normal operation

#### Technical Implementation

**Challenge: Dictionary Key Collision**

The HCU API uses the same field name `dutyCycle` for two different purposes:
- On `home` object: Percentage value (system-wide duty cycle)
- On device channels: Boolean flag (device limit warning)

This created a key collision in `HMIP_FEATURE_TO_ENTITY` where the second definition would overwrite the first.

**Solution:**
1. Created separate `DUTY_CYCLE_BINARY_SENSOR_MAPPING` constant in `const.py`
2. Added special handling in `discovery.py` to detect `dutyCycle` as boolean in device channels
3. Uses type checking (`isinstance(channel_data["dutyCycle"], bool)`) to differentiate contexts
4. Similar approach to how temperature sensors are handled as special cases

**Code highlights** (`discovery.py:203-218`):
```python
# Special handling for dutyCycle binary sensor (device-level warning flag)
# Note: dutyCycle exists in both home object (percentage) and device channels (boolean)
if "dutyCycle" in channel_data and isinstance(channel_data["dutyCycle"], bool):
    entities[Platform.BINARY_SENSOR].append(
        binary_sensor.HcuBinarySensor(
            coordinator, client, device_data, channel_index, "dutyCycle", entity_mapping
        )
    )
```

#### Impact

- ✅ Full visibility into radio network duty cycle usage
- ✅ Monitor system-wide transmission levels
- ✅ Track individual access point performance
- ✅ Get warnings when devices exceed regulatory limits
- ✅ All entities disabled by default to avoid clutter
- ✅ Consistent percentage formatting across all duty cycle sensors

#### Files Changed

- `custom_components/hcu_integration/const.py` - Added duty cycle entity mappings and special constant
- `custom_components/hcu_integration/sensor.py` - Fixed carrierSense, added rounding for duty cycle sensors
- `custom_components/hcu_integration/discovery.py` - Added special handling for duty cycle binary sensors

---

## Version 1.15.13 - 2025-11-12

### 🐛 Critical Bug Fix

**Fix Wired Switch Actuators Becoming Unavailable After Click (Issue #94)**

Fixed a critical regression introduced in recent refactoring where wired switching actuators (HmIP-DRS8 and similar devices) would become unavailable immediately after being toggled.

#### Root Cause

The `process_events` method in `api.py` had flawed merge logic for partial WebSocket updates:
- When a switch was toggled, the HCU would send a `DEVICE_CHANGED` event with updated state
- If this event didn't include `functionalChannels` (common for state-only updates), the **entire device object was replaced** with the partial update data
- This caused loss of critical device metadata like `permanentlyReachable`, `modelType`, `firmwareVersion`, and all channel information
- Without `permanentlyReachable`, the availability check failed, marking the entity as unavailable
- The entity would remain stuck in unavailable state until Home Assistant restart

#### The Fix

Completely rewrote the device/group merge logic to handle partial updates correctly:

1. **Smart merging**: Existing devices/groups now **always merge** incoming data instead of replacing
2. **Preserved metadata**: Critical fields like `permanentlyReachable` are preserved across state updates
3. **Channel preservation**: Channel data is only updated if included in the event, otherwise preserved
4. **Top-level updates**: State changes and other top-level fields merge properly without data loss

**Technical details** (`api.py:473-487`):
```python
elif existing_entity := self._state.get(data_key, {}).get(data_id):
    # Merge partial updates - preserves fields not in the update
    for key, value in data.items():
        if key == "functionalChannels":
            # Special handling: merge channel data at the channel level
            existing_entity.setdefault("functionalChannels", {})
            for ch_idx, ch_data in value.items():
                existing_entity["functionalChannels"].setdefault(ch_idx, {}).update(ch_data)
        else:
            # Regular top-level fields: direct assignment
            existing_entity[key] = value
```

#### Impact

- ✅ DRS8 and all wired switch actuators remain available after toggling
- ✅ Prevents data loss from partial WebSocket updates
- ✅ More robust state management for all device types
- ✅ Fixes the same issue for dimmers (DRD3) and other actuators

**Reported by:** @hennengrint in Issue #94
**Affects:** Versions 1.15.5 - 1.15.12
**Fixed in:** Version 1.15.13

### 🔘 Enhanced Button Event Support

**Add Multi-Function Channel Support for HmIP-BSL - Issue #98**

Improved handling of devices like HmIP-BSL where channels serve multiple purposes (button input + backlight control).

**Device Architecture Clarification**

HmIP-BSL (BRAND_SWITCH_NOTIFICATION_LIGHT) channel structure:
- **Channel 0**: `DEVICE_BASE` (maintenance/status)
- **Channel 1**: `SWITCH_CHANNEL` with `DOUBLE_INPUT_SWITCH` - Relay control only (friendly name: "Relais")
- **Channel 2**: `NOTIFICATION_LIGHT_CHANNEL` - **Top button input AND backlight LED** (friendly name: "An")
- **Channel 3**: `NOTIFICATION_LIGHT_CHANNEL` - **Bottom button input AND backlight LED** (friendly name: "Aus")

**What Was Fixed**

1. **Added Multi-Function Channel Metadata**:
   - New `MULTI_FUNCTION_CHANNEL_DEVICES` constant in `const.py`
   - Explicitly documents which device types have channels serving dual purposes
   - Maps channel types to their multiple functions (button + light)

2. **Enhanced Event Logging**:
   - Button presses on multi-function channels now log with context: `"Button press on multi-function channel: ...functions=['button', 'light']"`
   - Helps diagnose which channel is actually triggering events
   - Shows friendly channel names from device configuration

3. **Corrected Documentation**:
   - Fixed incorrect comment claiming `KEY_CHANNEL` is used by HmIP-BSL
   - HmIP-BSL actually uses `NOTIFICATION_LIGHT_CHANNEL` for button inputs (channels 2-3)
   - Added clear comments explaining multi-function channel behavior

4. **Discovery Documentation**:
   - Added inline comments in `discovery.py` explaining dual-function channels
   - Light entities are created for backlight control
   - Same channels respond to button presses via `DEVICE_CHANNEL_EVENT`

**Technical Details**

The HCU sends `DEVICE_CHANNEL_EVENT` messages when physical buttons are pressed:
- Top button press: `functionalChannelIndex: 2`, `channelEventType: "PRESS_SHORT"` (or PRESS_LONG, etc.)
- Bottom button press: `functionalChannelIndex: 3`, `channelEventType: "PRESS_SHORT"` (or PRESS_LONG, etc.)

These events are handled by `_handle_device_channel_events()` regardless of the channel type. The enhanced logging now explicitly identifies when these events come from multi-function channels.

**Impact**
- ✅ Better visibility into multi-function channel behavior
- ✅ Clearer documentation for devices with dual-purpose channels
- ✅ Enhanced diagnostics for troubleshooting button event issues
- ✅ Foundation for supporting other devices with multi-function channels

**Files Changed**
- `custom_components/hcu_integration/const.py` - Added `MULTI_FUNCTION_CHANNEL_DEVICES`, corrected documentation
- `custom_components/hcu_integration/__init__.py` - Enhanced `_handle_device_channel_events()` with multi-function logging
- `custom_components/hcu_integration/discovery.py` - Added documentation about dual-function channels

---

## Version 1.15.11 - 2025-11-11

### 🐛 Bug Fixes

**CRITICAL FIX: Correct API Parameter Usage for Siren Activation - Issue #100**

Fixed critical bug where siren activation was failing silently due to sending invalid parameters to the HCU API endpoint.

**Root Cause**

The integration was **misunderstanding the HCU API specification**:

1. **Invalid API Parameters**: The `/hmip/group/switching/setState` endpoint ONLY accepts `on` (boolean) and `groupId` parameters. It does NOT accept `signalAcoustic`, `signalOptical`, or `onTime` parameters.

2. **Wrong Assumption**: We incorrectly assumed these parameters could be sent dynamically. In reality, they are **properties configured on the ALARM_SWITCHING group in the HCU** itself and cannot be set via the API call.

3. **Silent Failure**: The HCU was either rejecting or silently ignoring the invalid parameters, causing the siren to never actually activate.

**Previous behavior (v1.15.10 - broken):**
```python
await client.async_set_alarm_switching_group_state(
    group_id=group_id,
    on=True,
    signal_acoustic=tone,  # ❌ Invalid parameter
    signal_optical=optical_signal,  # ❌ Invalid parameter
    on_time=duration,  # ❌ Invalid parameter
)
```

**New behavior (v1.15.11 - correct):**
```python
await client.async_set_alarm_switching_group_state(
    group_id=group_id,
    on=True,  # ✅ Only valid parameter
)
# Siren uses tone/duration/optical_signal configured in HCU group settings
```

**What Was Fixed**

1. **Simplified API Call**:
   - Only send `on: true` to activate the siren
   - Removed invalid `signalAcoustic`, `signalOptical`, and `onTime` parameters
   - HCU now uses the settings configured in the ALARM_SWITCHING group

2. **Removed Unsupported Features**:
   - Removed `TONES` and `DURATION` from supported features
   - Tone and duration must now be configured in the HCU's ALARM_SWITCHING group
   - Cannot be controlled dynamically from Home Assistant

3. **Code Cleanup**:
   - Removed scheduled state refresh logic (no longer needed without dynamic duration)
   - Removed tone validation and parameter handling
   - Simplified `async_turn_on()` and `async_turn_off()` methods
   - Improved group selection to prefer audio-enabled groups
   - Fixed default value for `acousticFeedbackEnabled` to `False` for safety

**Impact**

- ✅ **Sirens now actually activate** when turned on
- ⚠️ **Configuration Required**: Users must configure tone, duration, and optical signal in the HCU's ALARM_SWITCHING group settings (these cannot be controlled from Home Assistant)
- ✅ Group selection logic improved to prefer audio-enabled groups
- ✅ State updates handled by normal coordinator polling

**Changes:**
- `custom_components/hcu_integration/api.py`: Simplified `async_set_alarm_switching_group_state()` to only accept `on` parameter
- `custom_components/hcu_integration/siren.py`: Removed dynamic tone/duration/optical_signal handling, simplified activation logic, improved group selection

---

## Version 1.15.10 - 2025-11-11

### 🐛 Bug Fixes

**Fix HmIP-ASIR2 Audio Not Playing - Issue #100**

Fixed critical bug where HmIP-ASIR2 siren tones were not playing when activated. The HCU was rejecting all siren commands with error 400 `INVALID_REQUEST`.

**Root Cause**

The siren was being controlled using the **wrong API endpoint**. The integration was using `/hmip/device/control/setSoundFileVolumeLevelWithTime` (designed for doorbell devices like HmIP-MP3P that play sound *files*), but the HmIP-ASIR2 siren requires control via an **ALARM_SWITCHING group** using the `/hmip/group/switching/setState` endpoint with group-specific parameters.

**Previous behavior (broken):**
```python
# Siren controlled via DEVICE API (wrong!)
await client.async_set_sound_file(
    device_id=device_id,
    channel_index=1,
    sound_file=tone,  # HCU rejected with INVALID_REQUEST
    volume=1.0,
    duration=duration,
)
```

**What Was Fixed**

The siren is now properly controlled through its ALARM_SWITCHING group:

1. **Find ALARM_SWITCHING group** during siren initialization
2. **Use group API** `/hmip/group/switching/setState` instead of device API
3. **Send correct parameters**: `signalAcoustic` (tone), `signalOptical` (LED pattern), `onTime` (duration)
4. **Added tone list corrections**: Fixed incorrect tone names (BATTERY_STATUS→LOW_BATTERY, etc.) and added missing tones (EXTERNALLY_ARMED, INTERNALLY_ARMED, etc.)
5. **Sorted tones alphabetically** within groups for better maintainability
6. **Added optical_signal parameter**: Users can now customize the LED visual pattern (defaults to BLINKING_ALTERNATELY_REPEATING)

**New behavior (working):**
```python
# Siren controlled via ALARM_SWITCHING GROUP (correct!)
await client.async_set_alarm_switching_group_state(
    group_id=alarm_group_id,
    on=True,
    signal_acoustic=tone,  # Acoustic tone
    signal_optical=optical_signal,  # LED pattern (customizable)
    on_time=duration,  # Duration in seconds
)
```

**Example Usage:**
```yaml
service: siren.turn_on
target:
  entity_id: siren.alarmsirene
data:
  tone: FREQUENCY_RISING
  duration: 10
  optical_signal: BLINKING_ALTERNATELY_REPEATING  # Optional, defaults to this value
```

**Impact**
- ✅ Audio tones now play correctly when siren is activated
- ✅ All 18 official HomematicIP acoustic tones work (FREQUENCY_RISING, EXTERNALLY_ARMED, etc.)
- ✅ HCU accepts commands and siren activates immediately
- ✅ LED visual signals work alongside acoustic signals
- ✅ LED visual pattern is now customizable via optical_signal parameter
- ✅ Duration control works properly
- ✅ Turn off command successfully stops the siren

---

## Version 1.15.8 - 2025-11-11

### 🐛 Bug Fixes

**Fix HmIP-BSL False Button Events - Issue #98**

Fixed a critical bug where HmIP-BSL devices triggered false button events whenever the light was toggled via Home Assistant, not just on actual physical button presses. This caused automations to trigger unexpectedly.

**Root Cause**

The integration was treating `SWITCH_CHANNEL` with `DOUBLE_INPUT_SWITCH` internal link configuration as an event channel for timestamp-based button detection. The problem is that this channel's `lastStatusUpdate` timestamp changes whenever the switch state changes - whether from a physical button press OR from a programmatic toggle via Home Assistant.

**Previous behavior (broken):**
```python
# SWITCH_CHANNEL with DOUBLE_INPUT_SWITCH was included in event_channels
# Timestamp-based detection fired on ANY state change:
#   - Physical button press → timestamp changed → event fired ✓
#   - HA light toggle → timestamp changed → event fired ✗ (false positive)
```

**What Was Fixed**

- **Removed DOUBLE_INPUT_SWITCH detection** from `_extract_event_channels()` method
- **HmIP-BSL now uses ONLY DEVICE_CHANNEL_EVENT** for button press detection (no timestamp-based detection)
- **Enhanced logging** with device model, channel index, channel label, and channel type
- **Elevated log level to INFO** for button presses to help diagnose channel identification issues
- **Code cleanup**: Refactored logging using fallback empty dict pattern for cleaner, more concise code

**New behavior (working):**
```python
# SWITCH_CHANNEL excluded from timestamp-based detection
# Button presses detected ONLY via DEVICE_CHANNEL_EVENT:
#   - Physical button press → DEVICE_CHANNEL_EVENT → event fired ✓
#   - HA light toggle → no event fired ✓
```

**Technical Details**

HmIP-BSL device channel structure:
- **Channel 0**: `DEVICE_BASE` (maintenance/status)
- **Channel 1**: `SWITCH_CHANNEL` with `DOUBLE_INPUT_SWITCH` (relay control)
  - State changes on every toggle (physical or programmatic)
  - NOT suitable for timestamp-based button detection
- **Channels 2-3**: `NOTIFICATION_LIGHT_CHANNEL` (button backlights)

Button press events are properly sent via `DEVICE_CHANNEL_EVENT` with the actual channel index that was pressed. The enhanced logging will help identify which channel indices correspond to upper vs lower buttons.

**Enhanced Logging Example**
```
Button press: device=3014F711A00018D9992FBF94 (HmIP-BSL), channel=2 (Upper Button, NOTIFICATION_LIGHT_CHANNEL), event=PRESS_SHORT
```

**Impact**
- ✅ HmIP-BSL button presses now trigger events only on actual physical button presses
- ✅ No false events when toggling lights via Home Assistant
- ✅ Automations triggered by button presses work correctly
- ✅ Enhanced logging helps identify which channel corresponds to upper vs lower buttons
- ✅ Event detection more reliable and predictable

**Files Changed**
- `custom_components/hcu_integration/discovery.py` - Removed DOUBLE_INPUT_SWITCH from timestamp-based event detection
- `custom_components/hcu_integration/event.py` - Enhanced logging with device model, channel info, and event type

---

## Version 1.15.7 - 2025-11-11

### 🐛 Bug Fixes

**Fix HmIP-BSL Multicolor Functionality - Issue #99**

Fixed a critical bug where HmIP-BSL notification light color changes failed with error `404 UNKNOWN_REQUEST`. The issue affected all HmIP-BSL devices with `NOTIFICATION_LIGHT_CHANNEL` (notification light backlights).

**Root Cause**

The `HcuLight` class was incorrectly sending both `simpleRGBColorState` and `dimLevel` parameters in a single API call to `/hmip/device/control/setSimpleRGBColorState`. The HCU API endpoint only accepts color and optical signal behavior parameters, not dimLevel.

**Previous behavior (broken):**
```python
# Single API call with both color and dimLevel
payload = {"simpleRGBColorState": "RED", "dimLevel": 1.0}
# Result: 404 UNKNOWN_REQUEST error
```

**What Was Fixed**

- **Separated API calls**: Color changes now use `/hmip/device/control/setSimpleRGBColorState` (color only)
- **Separate dimming**: Brightness changes use `/hmip/device/control/setDimLevel` (separate call)
- **Preserved functionality**: All features still work (color, brightness, effects)
- **Proper sequencing**: When both color and brightness are changed, color is set first, then brightness

**New behavior (working):**
```python
# Color/effect API call (no dimLevel)
payload = {"simpleRGBColorState": "RED", "opticalSignalBehaviour": "BLINKING_MIDDLE"}

# Separate brightness API call if needed
await async_set_dim_level(device_id, channel, dim_level)
```

**Impact**
- ✅ HmIP-BSL notification lights now properly change colors
- ✅ All 7 colors work: WHITE, RED, BLUE, GREEN, YELLOW, PURPLE, TURQUOISE
- ✅ Brightness control works independently
- ✅ Optical signal effects (blinking, flashing, billowing) work correctly
- ✅ No more 404 errors when setting colors

---

## Version 1.15.6 - 2025-11-10

### 🐛 Bug Fixes

**Fix Siren JSON Serialization Error (frozenset)**

Fixed a `TypeError: Type is not JSON serializable: frozenset` error that occurred when Home Assistant tried to serialize the siren entity's state and attributes. This error appeared in the logs when the siren entity was loaded or updated.

The issue was caused by assigning the `HMIP_SIREN_TONES` `frozenset` directly to the `_attr_available_tones` attribute in `siren.py`.

The attribute is now correctly converted from a `frozenset` to a `list` during the entity's initialization, resolving the serialization issue.

**Fix Entities Stuck in "Unavailable" State After Startup**

Fixed a bug where entities (especially battery-powered ones like sirens `HmIP-ASIR2` or weather sensors) could get stuck in an `unavailable` state with a `restored: true` attribute after a Home Assistant restart.

- **Root Cause:** The integration would load the entity, which defaults to `unavailable` when restored. It would then wait for a *new* WebSocket event from the device to trigger its first state update. Battery-powered devices that don't change state often (e.g., a siren that isn't triggered) would never send this update, causing the entity to remain "unavailable" indefinitely, even though the coordinator's initial state fetch confirmed it was reachable.
- **The Fix:** The coordinator now forces a state update for *all* discovered entities (devices, groups, and home) immediately after the initial `get_system_state()` call succeeds during startup. This ensures all entities refresh their availability and state from the coordinator's cache right away, moving them from the "restored" state to their correct (available) state without waiting for a push event.

---

## Version 1.15.5 - 2025-11-10

### 🐛 Bug Fixes

#### Fix Missing Entities for Weather Sensors and Other Devices - Issue #71

**Fixed: Entities Disappearing After Updates (HmIP-SWO-PR Weather Sensor)**

Weather sensor entities (HmIP-SWO-PR) and potentially other devices were showing as "unavailable" or missing after HCU updates.

**Root Cause**

The base entity's availability check included `if not self._channel`, which evaluates to `True` when channel data is an empty dict `{}`. This was introduced in commit 2d137f86 (Oct 17, 2025) as part of "Improved Entity Availability" changes.

The problem:
- When `self._channel` returns `{}` (empty dict), Python evaluates `not {}` as `True`
- This caused entities to become unavailable even though devices were reachable
- Many channels (weather sensors, sirens, etc.) have sparse data or are temporarily omitted from HCU updates
- This is normal HCU behavior - channels don't need all state fields in every update

**What Was Fixed**

- **Removed faulty check**: Removed `not self._channel` from base `HcuBaseEntity.available` property
- **Robust availability logic**: Availability now based solely on:
  - Client connection status
  - Device data presence (not channel data)
  - Device reachability (permanentlyReachable flag or maintenance channel status)
- **Updated siren override**: Simplified siren's `available` override to focus on diagnostic logging
- **Documentation**: Added detailed comments explaining why channel data check is intentionally omitted

**Impact**
- ✅ Weather sensor entities (HmIP-SWO-PR) remain available with sparse channel data
- ✅ All entities more resilient to temporary channel data omissions from HCU updates
- ✅ Fixes the same root cause that affected sirens in issue #82
- ✅ No more entities disappearing after integration updates

#### Add Missing Weather Sensor Entities - Issue #22

**Fixed: Rain Counter and Sunshine Duration Sensors Not Created (HmIP-SWO-PL Weather Sensor Plus)**

Weather sensor Plus devices (HmIP-SWO-PL) were missing entities for rain counters and sunshine duration, causing these sensors to show as "unavailable" with "restored: true" in diagnostics.

**Root Cause**

Feature mappings were missing from `const.py` for the following weather sensor fields:
- `totalRainCounter` - Total accumulated rainfall
- `todayRainCounter` - Today's rainfall
- `yesterdayRainCounter` - Yesterday's rainfall
- `totalSunshineDuration` - Total sunshine duration
- `todaySunshineDuration` - Today's sunshine duration
- `yesterdaySunshineDuration` - Yesterday's sunshine duration

Without these mappings, the discovery logic skipped creating entities for these features even though the data was present in the HCU API.

**What Was Fixed**

- **Added rain counter sensors**: All three rain counter features now properly create precipitation sensors
  - Uses `UnitOfPrecipitationDepth.MILLIMETERS` with appropriate device class
  - `totalRainCounter` uses `TOTAL_INCREASING` state class (cumulative total)
  - `todayRainCounter` and `yesterdayRainCounter` use `TOTAL` state class (daily measurements)
- **Added sunshine duration sensors**: All three sunshine duration features now properly create duration sensors
  - Uses `UnitOfTime.MINUTES` with duration device class
  - Proper state classes for total, today, and yesterday measurements
- **Proper icons**: Added weather-appropriate icons (weather-pouring, weather-rainy, weather-sunny, etc.)

**Impact**
- ✅ HmIP-SWO-PL devices now expose all 6 additional weather sensors
- ✅ Rain counter sensors properly track daily and total precipitation
- ✅ Sunshine duration sensors track daily and total sun exposure
- ✅ Entities will be auto-discovered on next integration reload
- ✅ Previously "unavailable" entities will become functional again

---

## Version 1.15.4 - 2025-11-10

This release includes critical bug fixes for siren entities, climate ECO mode, button events, and temperature sensors.

### 🚨 Critical Siren Fix (HmIP-ASIR2) - Issue #82, PR #95

**Fixed: Siren Entity Incorrectly Showing as Unavailable**

HmIP-ASIR2 siren entities were showing as "unavailable" in Home Assistant despite devices being reachable and functioning normally.

#### Root Cause
The base entity's availability check included `if not self._channel`, which evaluates to `True` when channel data is an empty dict `{}`. Since empty dicts are falsy in Python, this caused false unavailability.

ALARM_SIREN_CHANNEL behaves differently from other channel types:
- Often has minimal/sparse data (only metadata fields like `functionalChannelType`, `groups`, `channelRole`)
- May be omitted entirely from some HCU state updates
- Doesn't require state fields when siren is inactive (no `acousticAlarmActive` field present)

#### What Was Fixed
- **Override `available` property**: Removed faulty `not self._channel` check that caused false unavailability
- **Device reachability**: Availability now based solely on device reachability (`permanentlyReachable` flag or maintenance channel status)
- **State synchronization fix**: Critical bug where siren remained stuck in "on" state when `acousticAlarmActive` field disappeared from updates
- **Diagnostic logging**: Added comprehensive logging to troubleshoot availability issues
- **Code quality**: Replaced magic strings with constants (`CHANNEL_TYPE_ALARM_SIREN`, `HMIP_CHANNEL_KEY_ACOUSTIC_ALARM_ACTIVE`)

#### Impact
- ✅ Siren entities remain available as long as device is reachable
- ✅ Empty or missing channel data doesn't affect availability
- ✅ State correctly updates to "off" when `acousticAlarmActive` field is missing
- ✅ No more stuck "on" state issue
- ✅ Reduced log noise during normal sparse updates

### 🌡️ Temperature Sensor Fix (HmIP-STE2-PCB) - Issue #28, PR #90

**Fixed: Missing Temperature Values for External Temperature Sensors**

HmIP-STE2-PCB devices now properly report all three temperature values.

#### What Was Fixed
- **Added `TEMPERATURE_SENSOR_2_EXTERNAL_DELTA_CHANNEL`** to channel type mapping
- **Fixed HcuTemperatureSensor class**: Changed from hardcoded field names to dynamic `_feature` attribute access
- **Three temperature sensors now discovered**:
  - `temperatureExternalOne` - First external sensor
  - `temperatureExternalTwo` - Second external sensor
  - `temperatureExternalDelta` - Temperature difference between sensors

#### Root Cause
The original implementation hardcoded specific temperature field names, causing external sensors to return no values. The sensor class now dynamically accesses the correct temperature field for each entity.

### 🌡️ Climate ECO Mode Fix - PR #92

**Fixed: Climate Preset Mode Not Updating for ECO Modes**

Climate entities now correctly show "ECO" preset mode when ECO mode is activated globally.

#### What Was Fixed
- **Switched to INDOOR_CLIMATE functional group**: Fixed incorrect functional group lookup (was checking `HEATING` instead of `INDOOR_CLIMATE`)
- **Support for PERIOD absence type**: Extended ECO mode recognition to include both `PERMANENT` and `PERIOD` absence types
- **Added `ecoAllowed` validation**: ECO mode only activates when room permits it (thermostats can, underfloor heating cannot)
- **Added absence type constants**: Introduced `ABSENCE_TYPE_PERIOD` and `ABSENCE_TYPE_PERMANENT` to replace magic strings

#### Impact
- ✅ Rooms with thermostats correctly display "ECO" preset when global ECO mode is active
- ✅ Rooms with underfloor heating remain in "Standard" mode (as they cannot use ECO)
- ✅ Preset mode attribute updates properly in Home Assistant UI

### 🔘 Button Event Fix (HmIP-BSL) - Issues #91, #81, PR #93

**Fixed: HmIP-BSL Button Events Not Firing**

Button presses on HmIP-BSL switch actuators now properly trigger `hcu_integration_event` events for automations.

#### Root Cause
The integration incorrectly assumed HmIP-BSL devices used `KEY_CHANNEL` for buttons. In reality, these devices use `SWITCH_CHANNEL` with `DOUBLE_INPUT_SWITCH` configuration. The event extraction method also only processed `DEVICE_CHANGED` events, but HmIP-BSL sends `DEVICE_CHANNEL_EVENT` type events for button presses.

#### What Was Fixed
- **Corrected channel type detection**: Properly handle `SWITCH_CHANNEL` with dual input configuration
- **Fixed event type handling**: Process both `DEVICE_CHANGED` and `DEVICE_CHANNEL_EVENT` events
- **Button events now fire** for all press types: SHORT, LONG, LONG_START, LONG_STOP

#### Device Structure
HmIP-BSL (BRAND_SWITCH_NOTIFICATION_LIGHT) contains:
- Channel 0: Device base configuration
- Channel 1: Switch channel with dual input (physical buttons)
- Channels 2-3: Notification light channels (button backlights)

### 💡 Optical Signal Behavior Support (HmIP-BSL) - Issue #81, PR #93

**Added: Visual Effect Support for HmIP-BSL Notification Lights**

Notification light channels on HmIP-BSL devices now support configurable visual effects beyond simple on/off.

#### New Visual Effects
- **OFF** – No light
- **ON** – Steady illumination
- **BLINKING_MIDDLE** – Medium-speed blinking effect
- **FLASH_MIDDLE** – Medium-speed flash effect
- **BILLOWING_MIDDLE** – Medium-speed pulsing/breathing effect

#### Usage
Set visual effects independently or combine with color and brightness:
```yaml
service: light.turn_on
target:
  entity_id: light.bsl_switch_backlight
data:
  effect: "BLINKING_MIDDLE"
  hs_color: [0, 100]  # Red
  brightness: 255
```

#### Technical Implementation
- Added `opticalSignalBehaviour` field support in HcuNotificationLight
- Immutable `HMIP_OPTICAL_SIGNAL_BEHAVIOURS` constant with all available effects
- Effect list exposed via `effect_list` attribute for Home Assistant UI

---

## Version 1.15.0 - 2025-11-09

### 🪟 Window Sensor State Enhancement (HmIP-SRH)

**Add Dedicated Window State Sensor (GitHub Issue #48)**

The v1.10.0 fix for window state was incomplete - it only exposed the state as an attribute on a binary sensor. This release adds a proper text sensor that shows the actual window state.

#### What Changed
- **New Sensor Entity**: "Window State" sensor now displays "Open", "Tilted", or "Closed" as its main state value
- **Binary Sensor Kept**: The existing binary sensor (on/off) remains for compatibility
- **No More Hidden Attributes**: Users can now see the window state directly without checking attributes

#### Why This Matters
- **v1.10.0 limitation**: Window state (OPEN/TILTED/CLOSED) was only visible as an attribute on the binary sensor
- **Binary sensors** can only show on/off in their main state, making the tilted state invisible in the UI
- **User experience**: The new text sensor makes the state immediately visible in dashboards and automations

#### Usage
Both entities will now appear for HmIP-SRH devices:
- **Binary Sensor**: "Window" - Shows on (open or tilted) / off (closed)
- **Text Sensor**: "Window State" - Shows Open / Tilted / Closed

Use the text sensor in automations that need to distinguish between open and tilted states:
```yaml
trigger:
  - platform: state
    entity_id: sensor.bedroom_window_window_state
    to: "Tilted"
```

### 🔘 Switch Actuator Enhancements (HmIP-BSL)

**Fix Button Event Detection (GitHub Issue #67)**

Button presses on HmIP-BSL switch actuators now properly generate `hcu_integration_event` events.

#### What Was Fixed
- Added `KEY_CHANNEL` to `EVENT_CHANNEL_TYPES`
- BSL button inputs (channels 1-2) now trigger events for automations
- Supports all button press types: SHORT, LONG, LONG_START, LONG_STOP

#### Usage
Button events now work as documented:
```yaml
trigger:
  - platform: event
    event_type: hcu_integration_event
    event_data:
      device_id: "YOUR_BSL_DEVICE_ID"
      channel: 1
      type: "KEY_PRESS_SHORT"
```

**Add Full Color Support for Backlight (GitHub Issue #68)**

The illuminated backlight on HmIP-BSL switches now supports all 7 colors instead of just white.

#### Supported Colors
- **White** (default)
- **Blue**
- **Green**
- **Turquoise** (Light Blue)
- **Red**
- **Violet** (Purple)
- **Yellow**

#### How It Works
- HcuLight entities now detect and handle `simpleRGBColorState`
- Automatic color mapping from HS color picker to closest BSL color
- Uses same RGB system as HmIP-MP3P notification lights

#### Usage
Set backlight color from UI or automation:
```yaml
service: light.turn_on
target:
  entity_id: light.bsl_switch_backlight
data:
  hs_color: [240, 100]  # Blue
```

**Technical Implementation:**
- Added `_has_simple_rgb` detection in HcuLight.__init__
- Enhanced `hs_color` property to read `simpleRGBColorState`
- Added `_hs_to_simple_rgb()` color conversion method
- Modified `async_turn_on()` to use `/hmip/device/control/setRgbDimLevel` API for RGB devices

### 🔊 Siren Enhancements (HmIP-ASIR2)

**Implement Tone and Duration Support for Alarm Sirens (GitHub Issue #73)**

The HMIP-ASIR2 and compatible siren devices now properly support acoustic signal selection and duration control.

#### New Siren Features
- **Tone Selection** - Choose from 18 different acoustic signals:
  - Frequency patterns (rising, falling, alternating, etc.)
  - Status tones (battery, armed, event, error)
  - Customizable alert sounds
- **Duration Control** - Set alarm duration in seconds (default: 10s)
- **Full Home Assistant Siren Integration** - Proper `siren.turn_on` service support with tone and duration parameters

#### Usage Example
```yaml
service: siren.turn_on
target:
  entity_id: siren.alarm_siren
data:
  tone: "FREQUENCY_RISING"
  duration: 30
```

**Technical Details:**
- Added `HMIP_SIREN_TONES` constant with 18 available tones
- Updated siren entity to support `SirenEntityFeature.TONES` and `SirenEntityFeature.DURATION`
- Switched from switch API to sound file API for proper siren control
- Default tone: `FREQUENCY_RISING`, default duration: 10 seconds

### 🪟 Cover Device Support (HmIP-HDM1)

**Add Support for HunterDouglas Blind Devices (GitHub Issue #64)**

Added channel mapping for HmIP-HDM1 (HunterDouglas) roller blinds to properly expose cover entities.

#### Changes
- Added `BRAND_BLIND_CHANNEL` mapping for HunterDouglas and third-party blind devices
- Ensures HDM1 devices appear as controllable covers in Home Assistant

**Note:** This fix is based on device type analysis. If your HDM1 device still doesn't appear, please provide diagnostics via GitHub issue #64.

---

## Version 1.14.0 - 2025-11-09

### 🔒 Door Lock Enhancements (HmIP-DLD)

**Complete Implementation of Lock State Properties (GitHub Issue #30, PR #75)**

This release significantly enhances the door lock integration by implementing missing state properties and diagnostic capabilities that were previously claimed but not implemented.

#### New Lock State Properties
- **`is_locking`** - Returns `True` when lock motor is actively locking
- **`is_unlocking`** - Returns `True` when lock motor is actively unlocking
- **`is_jammed`** - Returns `True` when lock mechanism is jammed
- **`is_opening`** - Returns `True` when lock is opening the latch

These properties enable:
- Real-time lock operation status in Home Assistant UI
- Automation triggers based on lock state (e.g., notify if jammed)
- Better visual feedback during lock/unlock operations

#### Enhanced Diagnostic Attributes

New state attributes for troubleshooting:
- **`motor_state`** - Current motor status ("STOPPED", "LOCKING", "UNLOCKING", "OPENING", "JAMMED")
- **`lock_jammed`** - Boolean jam detection from device channel 0
- **`auto_relock_enabled`** - Whether auto-relock is configured
- **`auto_relock_delay`** - Auto-relock delay in seconds
- **`has_access_authorization`** - Whether plugin has any access authorization
- **`authorized_access_channels`** - List of authorized access profile channels

#### Access Control Diagnostics & Error Messages

**New Permission Error Detection:**
- Detects `ACCESS_DENIED` and `INVALID_REQUEST` errors
- Provides step-by-step instructions for fixing access control issues
- Documents known HCU limitation where plugin user appears grayed out in HomematicIP app
- Helps users diagnose authorization problems via state attributes

**Improved Error Messages:**
- Clear guidance for PIN configuration issues
- Detailed instructions for access profile setup
- Explanation of HCU firmware limitations
- Links to documentation

#### Technical Improvements

**Accurate State Reporting:**
- Fixed critical logic error where properties returned `None` for known states instead of `False`
- `None` now correctly means "state unknown" (device offline/data missing)
- `False` correctly means "we know it's not in this state"
- `True` correctly means "we know it is in this state"
- Improves UI rendering and automation reliability

**Implementation Based on Real Device Data:**
- Refined using actual HmIP-DLD diagnostic data (firmware 1.4.12)
- Removed speculative field checks (`activityState`, `errorJammed`, `sabotage`) that don't exist on HmIP-DLD
- Uses correct field names: `lockJammed` on channel 0, `motorState` and `lockState` on channel 1
- Verified against `IOptionalFeatureDeviceErrorLockJammed` supported feature

**Code Quality:**
- Refactored for maintainability (reduced code duplication)
- Dictionary comprehensions for cleaner attribute assignment
- Proper `None` vs `False` semantics throughout
- Clear inline documentation

#### Known Limitations

**HCU Access Control Issue (Issue #30):**
The HomematicIP app may show the "Home Assistant Integration" plugin user as grayed out or expired, preventing assignment to access profiles. This is a known HCU firmware limitation, not an integration bug. The integration now:
- Detects this situation and provides helpful error messages
- Exposes `has_access_authorization` attribute for easy diagnosis
- Explains the issue and workarounds in logs

Users experiencing access control issues should:
1. Check the `has_access_authorization` state attribute
2. Follow error message instructions for access profile setup
3. Monitor for HCU firmware updates that may fix this limitation

#### References
- GitHub Issue #30 - PIN and access control configuration
- PR #75 - Complete door lock implementation
- Diagnostic data from real HmIP-DLD devices (firmware 1.4.12)

---

## Version 1.13.0 - 2025-11-08

### ✨ New Device Support

**HmIP-DRI32 Wired Input Actuator (Issue #31)**
- Added support for HmIP-DRI32 (32-channel digital radio input actuator)
- All 32 input channels now properly discovered
- Button press events fire via `hcu_integration_event`
- Contact state binary sensors created for all channels
- Device disabled by default (input-only device with many channels)

### 🔧 Technical Improvements

**Platform Override Infrastructure (Issue #38 - Partial)**
- Added `CONF_PLATFORM_OVERRIDES` configuration constant
- Lays groundwork for future light/switch toggle feature
- Full UI implementation deferred to future release

---

## Version 1.12.1 - 2025-11-08

### 🐛 Bug Fixes

**Duplicate Group Entity Names**
- Fixed issue where group entity names were displayed twice (e.g., "Wohnzimmer Wohnzimmer")
- Affected heating groups (HcuClimate), cover groups (HcuCoverGroup), and switching/light groups
- Root cause: Missing `_attr_has_entity_name = False` flag caused Home Assistant to combine device name with entity name
- Users will see correct single names after restarting Home Assistant

**Auto-Created Meta Groups**
- Integration now skips auto-created meta groups for SWITCHING and LIGHT types
- These groups are automatically created by HCU for rooms and were causing unexpected/redundant entities
- User-created functional groups (without `metaGroupId`) are still discovered and created
- Significantly reduces entity clutter from unwanted auto-generated groups

---

## Version 1.12.0 - 2025-11-08

### ✨ Enhancements

**SWITCHING and LIGHT Group Entity Support (Issue #44)**
- Added support for SWITCHING group entities that control multiple switches together
- Added support for LIGHT group entities that control multiple lights together
- Achieves feature parity with the official Homematic IP cloud integration for these group types
- Groups are automatically discovered from HCU configuration and appear as switch/light entities in Home Assistant
- Example: A "Living Room Lights" group can now control all living room lights with a single on/off toggle
- Groups use the `/hmip/group/switching/setState` API endpoint for synchronized control

### 🔧 Technical Improvements

**Clean Architecture for Group Entities**
- Created `HcuSwitchingGroupBase` base class to eliminate code duplication between switch and light groups
- Implemented `SwitchingGroupMixin` for shared state management logic (optimistic updates, error handling)
- Optimistic state updates provide instant UI feedback before API confirmation
- Robust error handling with automatic state rollback if API calls fail
- Dictionary-based discovery mapping in `discovery.py` for scalable group type handling
- Consistent type hints across all group entity classes (`dict[str, Any]`)
- Removed unused group entity mappings from `class_module_map` for clearer discovery flow

**Code Quality**
- Reduced code duplication by ~50 lines through base class consolidation
- Direct attribute access instead of `getattr()` for improved code clarity
- Consistent entity naming pattern across all group types

---

## Version 1.11.0 - 2025-11-07

### 🐛 Bug Fixes

**HCU Device Registration in Multi-Access-Point Setups (Issue #42)**
- Fixed critical issue where the actual HCU device was missing from device registry in setups with multiple access points (HCU + HAP + DRAP)
- Home-level entities (vacation mode, alarm) are now correctly assigned to the HCU device instead of auxiliary access points
- Updated logic to prioritize actual HCU models (HmIP-HCU-1, HmIP-HCU1-A) when determining the primary device
- HAP and DRAP are now properly recognized as auxiliary access points connected to the main HCU
- Devices that were incorrectly associated with HAP now correctly show as children of the HCU

**Heating Group Auto Mode Preservation (Issue #35)**
- Fixed behavior where manually adjusting temperature switched from AUTO to MANUAL mode permanently
- Temperature adjustments in AUTO mode now create temporary overrides that automatically revert at the next scheduled temperature change
- Matches the original Homematic IP app behavior - users can adjust temperature without disrupting heating schedules
- System automatically resumes scheduled operation at the next programmed time
- Manual temperature adjustments in AUTO mode no longer force the system into MANUAL mode unless explicitly set to HEAT

**Alarm Siren Device Classification (Issue #50)**
- HmIP-ASIR2 alarm siren now properly classified as siren entity instead of switch
- Users can now use `siren.turn_on` and `siren.turn_off` services
- Added new siren platform with proper entity features
- Created `HcuSiren` class for alarm siren devices

### ✨ Enhancements

**Door Opener Button for HmIP-FDC (Issue #41)**
- Added button entity to trigger door opener on HmIP-FDC (Full Flush Door Controller)
- Creates "Open Door" button that sends 1-second pulse to open door
- Provides the primary functionality that was missing from this device
- Matches functionality available in the Homematic IP app

**HmIP-RC8 Button Events (Issue #33)**
- Confirmed HmIP-RC8 button events are working correctly (supported since v1.8.1)
- `SINGLE_KEY_CHANNEL` is included in event handling
- Added documentation for proper automation configuration (channel numbers should not be quoted)

### 🔧 Technical Improvements

- Added Platform.SIREN to platforms list
- Updated HCU_MODEL_TYPES to correctly identify actual HCU devices (removed HmIP-HAP as it's an auxiliary access point)
- Enhanced device identification logic with proper fallback hierarchy
- Refactored turn_on/turn_off methods to eliminate code duplication (DRY principle)
- Added deterministic sorting for consistent primary HCU selection across restarts

---

## Version 1.10.0 - 2025-11-07

### 🐛 Bug Fixes

**Window Sensor State Attribute (Issue #48)**
- HmIP-SRH window sensors now expose the actual window state ("OPEN", "TILTED", or "CLOSED") as a state attribute
- Users can now distinguish between tilted and fully open windows in automations
- Binary sensor still shows on/off (on for both OPEN and TILTED), but the `window_state` attribute provides the precise state

**Improved Lock PIN Error Messages (Issue #30)**
- Door lock PIN configuration errors now include detailed step-by-step instructions
- Error messages point directly to the configuration location in Home Assistant
- Includes link to README documentation for additional help

**Entity Prefix Applied to All Entities (PR #61 Critical Fixes)**
- Fixed critical bug where entity prefix was not applied to main entities on unlabeled channels
- Affected devices like HmIP-FROLL, HmIP-PSM-2, HmIP-BSM now correctly show prefix
- Added fallback logic to ensure prefix is applied even when labels are missing:
  - Device entities: Falls back to device label → model type → device ID
  - Climate groups: Falls back to group label → group ID
  - Cover groups: Falls back to group label → group ID
- Example: With prefix "House1", device "HmIP-PSM-2" becomes "House1 HmIP-PSM-2"
- Ensures prefix is applied to ALL entities without exception

### ✨ Enhancements

**Entity Name Prefix for Multi-Home Setups (Issue #43)**
- Added optional entity name prefix during integration setup
- Perfect for users with multiple HCU instances (e.g., multiple houses)
- Prefix is applied to all entity names (e.g., "House1 Living Room")
- Helps avoid naming conflicts and improves organization
- Configured in Settings → Devices & Services → Add Integration → Enter optional prefix

### 🔧 Code Quality Improvements

**Refactored Entity Prefix Logic (PR #61 Feedback)**
- Created `HcuEntityPrefixMixin` to eliminate code duplication across base entity classes
- Added `_apply_prefix()` helper method to centralize prefix application logic
- Consolidated prefix application in `_set_entity_name` method (DRY principle)
- Updated all entity classes to use the helper method (alarm_control_panel, binary_sensor, climate, cover, sensor)
- Removed redundant None check in `_set_entity_name` method
- Moved documentation URL to constant (`DOCS_URL_LOCK_PIN_CONFIG`) for better maintainability
- Improved code clarity and eliminated repetitive prefix logic across 6 files

### 📝 Documentation

**Issue #20 Closure**
- Confirmed that HmIP-WGS and HmIP-WRC6 button event issues were fixed in v1.8.1
- Created comprehensive closure documentation with testing instructions

**Issue #55 Investigation**
- Created diagnostics request for HmIP-BSM energy counter issue
- Requires user diagnostics file to determine root cause

---

## Version 1.9.0 - 2025-11-07

### 🐛 Bug Fixes

**Fixed Entity Naming for Unlabeled Channels (Issue #27)**
- Entities without channel labels now display with proper names instead of showing unique IDs
- Affected devices like HmIP-FROLL, HmIP-PSM-2, HmIP-BSM, and others now show friendly names (e.g., "HmIP-PSM-2" instead of "domain_id_1_on")
- Fixed by correctly setting `has_entity_name=True` when entity name is `None`

### ✨ Enhancements

**Comprehensive API Response Validation**
- Added robust validation for all API responses and WebSocket messages
- System now gracefully handles malformed data, missing fields, and unexpected types
- Enhanced error logging provides specific details for troubleshooting
- Improved stability when HCU returns unexpected data structures

**Enhanced Code Documentation**
- Improved docstrings throughout the codebase with detailed parameter and return descriptions
- Better inline comments explaining complex logic (button detection, state management)
- Added validation pattern documentation for developers

### 📚 New Developer Documentation

**CONTRIBUTING.md**
- Comprehensive developer guide (650+ lines)
- Detailed code structure explanation for all modules
- Testing guidelines and coverage goals (80% minimum, 90% target)
- Pull request process and coding standards
- Step-by-step guides for common tasks (adding devices, services)
- API response validation patterns and best practices
- Debugging tips and troubleshooting workflow

### 🧪 Testing

**Phase 3: Comprehensive Test Suite**
- Added 32+ unit tests covering core infrastructure
- 90%+ test coverage for api.py, coordinator, and entity modules
- Tests for all critical paths including edge cases
- Validates button detection, state management, and event processing

### 🔧 Technical Improvements

**API Client Enhancements**
- `get_system_state()`: Validates response structure and ensures critical keys exist
- `process_events()`: Type validation and required field checking
- `_handle_incoming_message()`: Message structure validation with specific error logging
- `_handle_device_channel_events()`: Validates complete event data before processing

---

## Version 1.8.1 - 2025-10-26

### 🐛 Critical Bug Fix

**Fixed Button Events for Stateless Devices (HmIP-WGS, HmIP-WRC6, and similar)**

This release fixes a critical bug that prevented button press events from firing for certain wall-mounted switches and remote controls, specifically:
- **HmIP-WGS** (Wall-mounted Glass Switch)
- **HmIP-WRC6** (6-button Wall Remote)
- Other devices with button channels that don't report channel-level timestamps

**What was broken:**
- Button presses on these devices were received via WebSocket but never triggered `hcu_integration_event` events
- Users couldn't create automations for these buttons
- Events monitor showed no activity when buttons were pressed

**What's fixed:**
- Implemented dual-path button detection that works with both timestamp-based and stateless button channels
- Events now fire correctly for all button devices regardless of their timestamp behavior
- Added debug logging to help diagnose button press detection

**Technical Details:**
The fix enhances the `_handle_event_message` method in the coordinator to:
1. Track which specific channels are present in WebSocket events (not just which devices)
2. Detect button presses via timestamp changes (existing behavior - preserved)
3. Detect button presses via event presence for channels without timestamps (new fallback)
4. Prevent false positives by only firing events for channels actually in the WebSocket message

This change is **backward compatible** and won't affect existing button devices that already work correctly.

**User Action Required:**
If you have HmIP-WGS or HmIP-WRC6 devices (or similar button devices that weren't working), please:
1. Update to version 1.8.1
2. Restart Home Assistant
3. Test your buttons using Developer Tools → Events (listen to `hcu_integration_event`)
4. Refer to the updated README for automation examples

---

## Version 1.8.0 - 2025-10-24

**<-- This feature is still in beta and still has some issues**

### 🐛 Bug Fixes
* **Fixed Unresponsive Switches:** Resolved a critical bug that caused certain switch models (e.g., `HmIP-BSM`, `HmIP-DRSI1`) to become unresponsive to commands from Home Assistant. The integration now correctly sends the `onLevel` parameter to the API for all switch operations.
* **HmIP-FSI16 Full Channel Support:** Fixed an issue where only the first 8 channels of the `HmIP-FSI16` (16-channel flush-mount switch actuator) were created. All 16 switch entities are now correctly discovered and functional.
* **HmIP-ESI Energy Meter Support:** Added comprehensive support for all features of the `HmIP-ESI` (Energy Meter and Sensor Interface). New sensors are now created for:
  * Energy Counter T1 (Low Tariff)
  * Energy Counter T2 (High Tariff)
  * Power Production (Current Grid Feed-in)
  * Energy Production (Total Grid Feed-in)
* **HmIP-SLO Light Sensor:** The `illumination` sensor for the `HmIP-SLO` (Light Sensor Outdoor) is now correctly discovered and created.
* **Alarm Control Panel Syntax Error:** Fixed a syntax error in `alarm_control_panel.py` that could prevent the alarm panel from arming correctly.
* **Duplicate Siren Entities:** Removed a redundant mapping for `acousticAlarmActive` that was causing duplicate siren switch entities to be created for some devices.

### ✨ Improvements
* **Modernized Stateless Button Handling:** Refactored how stateless buttons (e.g., wall switches like `HmIP-BRC2`, remote controls like `HmIP-KRC4`) are handled. These devices no longer create button entities and instead fire `hcu_integration_event` on the Home Assistant event bus, which is the standard and more flexible way to handle stateless device triggers in automations. See the README for automation examples.
* **Instant UI Updates for Absence Modes:** Implemented proactive state synchronization for Vacation and Eco modes. When you activate an absence mode from Home Assistant, related entities (such as `binary_sensor.vacation_mode`) now update instantly, matching the behavior of the official Homematic IP app for a more responsive user experience.
* **Enhanced Device Compatibility:** Added numerous new device types and channel type definitions to improve device mapping accuracy and ensure better support for future Homematic IP devices.

---

## Version 1.6.1 - 2025-10-20

### 🚀 New Device Support
* Added support for `HmIP-FSI16` (`FULL_FLUSH_SWITCH_16`), enabling all 16 switch channels.
* Added support for the `HmIP-WGS` (Wall-mounted Glass Switch), creating switch entities for its channels.
* Added support for `HmIP-BS2` (`BRAND_SWITCH_2`), ensuring it is correctly identified as a switch.
* The backlight of the `HmIP-WGS` is now properly discovered and created as a light entity, allowing for brightness control.

### 🐛 Bug Fixes
* **Fixed Unresponsive Switches:** Corrected a bug that caused certain switch models, particularly the `HmIP-BSM`, to become unresponsive to commands from Home Assistant. The API payload now includes the `onLevel` parameter for broader compatibility.

### ✨ Improvements
* **Optimistic State for Switches:** All switch entities now use optimistic state updates. This provides instant feedback in the Home Assistant UI when a switch is toggled, improving the user experience.
* **Robust Switch Error Handling:** Added `try...except` blocks to switch turn-on/off actions. If a command fails, an error is logged, and the entity's state reverts, preventing it from getting stuck in an incorrect state.

---

## Version 1.5.0 - 2025-10-15

### ✨ Improvements
- **Robust Service Handling:** Service calls (like play_sound and activate_party_mode) have been refactored to call entity methods directly instead of parsing entity IDs. This makes the implementation more robust and less prone to breaking with future changes.
- **Idiomatic Button Events:** Stateless physical buttons (like wall switches) no longer create a confusing button entity in the UI. Instead, they now fire a hcu_integration_event on the Home Assistant event bus, which is the standard and more flexible way to handle stateless device triggers in automations.
- **Smarter Climate Entity:** The climate card will now correctly display temperature and humidity readings from radiator thermostats (HmIP-eTRV) if a dedicated wall thermostat is not present in the room.
- **Smoother Climate Control:** The logic for changing HVAC modes has been completely overhauled to provide an instant, optimistic UI update. This eliminates the "jumpy" or delayed feeling when switching between Auto, Heat, and Off.
- **Dynamic Climate Presets:** The climate entity now dynamically discovers and displays heating profiles from the HCU as presets, allowing users to switch between their custom heating schedules directly from Home Assistant.
- **Improved Entity Availability:** The core logic for determining if an entity is available has been hardened. Entities will now more reliably report as unavailable if the connection to the HCU is lost or if the device data is temporarily missing from the API payload, fixing issues for devices like the HmIP-SWO-PR Weather Sensor and various switch models.
- **Enhanced Lock State:** The lock entity now reports jammed, locking, and unlocking states for better real-time feedback.
