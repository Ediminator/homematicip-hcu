# Entities and Actions

This document describes the Home Assistant platforms provided by the integration, their capabilities, and the full action (service) reference.

## Supported Platforms

### Climate (`climate`)
Created for room heating groups (`HEATING`).
- **HVAC Modes**:
  - `auto`: Follows the active heating profile schedule configured on the HCU.
  - `heat`: Manual heating mode (or active when the setpoint is above minimum).
  - `cool`: Manual cooling mode (available when whole-home cooling mode is enabled on the HCU).
  - `off`: Switched off (setpoint at minimum, or when whole-home cooling is active but cooling is blocked or ignored for this room group).
- **Target Temperature**: Configurable setpoint between 5.0 °C and 30.0 °C.
- **Preset Modes**:
  - **Heating Profiles**: Dynamically populated from active profiles on the HCU group (for example `Standard`, `Profile 1`, `Profile 2`, `Profile 3`). Selecting a profile switches the active schedule on the HCU.
  - **Special Presets**: `boost` (activates valve boost mode), `party` (activates party temperature mode), `eco` (shown while the whole-home eco mode is active) and `away` (shown while the whole-home vacation mode is active). `eco` and `away` show the state of the whole home and cannot be selected for a single room; use the vacation and eco actions instead.
- **Attributes**: `current_temperature`, `window_state` (`OPEN` when an assigned window sensor detects an open window).

### Cover (`cover`)
Created for shutters, Venetian blinds, and garage door modules.
- **Roller Shutters**: Position control (0% closed to 100% open), open, close, and stop.
- **Venetian Blinds**: Position control, slat tilt angle (`slatsLevel`), and secondary shading level (`secondaryShadingLevel`).
- **Garage Doors**: Open, close, stop, and partial opening (ventilation position).

### Light (`light`)
Created for dimmers, color controllers, notification indicators, switches configured with light visualization, and the drive light of garage door modules (HmIP-MOD-HO, on/off only).
- **Dimming**: Brightness level from 1 to 255.
- **Color Temperature**: Warm white to cold white in Kelvin.
- **Color Modes**: HS and RGB color modes for LED controllers (such as HmIP-RGBW).
- **Notification Lights**: Supports simple color states (`RED`, `GREEN`, `BLUE`, `YELLOW`, `PURPLE`, `CYAN`, `WHITE`) and visual flashing effects.
- **Companion Ramp Time**: Dimmer channels provide a `number` entity to configure default fade durations.

### Switch (`switch`)
Created for relay actuators, smart plugs, wired bus outputs, and switching groups.
- Standard `turn_on`, `turn_off`, and `toggle` controls.
- **Companion Internal On Time**: Channels with an on-time configured in the Homematic IP app provide a `switch` entity (`Use Internal On Time`). Enabling this switch passes the preset duration with every `turn_on` command.
- **Operation Lock**: Devices with an operation lock, such as radiator thermostats, provide a config `switch` that locks the buttons on the device itself (child lock). Available in App User and DualBridge mode only (not Plugin User). If **User rights** is turned on in the Homematic IP app, writing it needs an app user with the role Normal user or Administrator: if the HCU answers `CLIENT_ACCESS_DENIED`, change the role of the Home Assistant user in the Homematic IP app under **Settings → User management → User overview**.

### Lock (`lock`)
Created for smart door locks (such as HmIP-DLD).
- **Commands**: `lock`, `unlock`, and `open` (unlatches the door).
- **PIN Protection**: If your lock requires an authorization PIN, enter it in Home Assistant on the lock device page using the companion **Access Authorisation PIN** text entity. The integration stores this PIN per device.

### Siren (`siren`)
Created in App User and DualBridge mode for each `ALARM_SWITCHING` group that contains an alarm siren such as the HmIP-ASIR, on the group's device (the `SIREN` group is shown as "Indoor Sirene").
- **How it sounds**: the HCU only sounds alarm sirens through its test signal requests, the same as the signal test in the Homematic IP app. `siren.turn_on` plays the acoustic signal and the optical signal of the group, and `siren.turn_off` stops both. The HCU rejects these requests from plugins, so a Plugin User entry gets no siren entity.
- **User rights**: if **User rights** is turned on in the Homematic IP app, sending test signals needs an app user with the role Normal user or Administrator: if the HCU answers `CLIENT_ACCESS_DENIED`, change the role of the Home Assistant user in the Homematic IP app under **Settings → User management → User overview**.
- **Tone**: `siren.turn_on` with `tone` plays one of the acoustic signals (for example `frequency_rising`). Without `tone`, the acoustic signal set on the group in the Homematic IP app is used.
- **Duration**: `siren.turn_on` with `duration` (seconds) stops the signal after that time. Without `duration`, the alarm duration set on the group is used (three minutes if the group has none). Because the HCU plays its built-in preview signal rather than a continuous intrusion alarm, the acoustic tone usually ends on its own after a few seconds while the optical signal keeps flashing until the stop is sent.
- **State**: the HCU reports no state for a test signal. The siren shows "on" from a successful turn on until it is turned off or the duration has passed. It also shows "on" while the HCU reports the group as on, for example during a real intrusion alarm.
- **Restart and reload**: the time at which the signal has to stop is stored. After a restart of Home Assistant or a reload of the integration, the siren still shows "on" and is stopped at that time, or right away if the time passed while Home Assistant was down. If the stop fails, for example while the HCU restarts, it is tried again six more times over about four minutes. After that the siren stays "on" until you turn it off.
- **Signal tests**: the acoustic and optical signal selects of the same device send a single test signal, as before.
- **Smoke detectors** in the group do not react to the siren entity. The HCU only sounds them during a real intrusion alarm; see [Smoke detectors as intrusion sirens](automations.md#smoke-detectors-as-intrusion-sirens).

### Valve (`valve`)
Created for garden watering channels and irrigation valves.
- Supports open and close controls with flow rate and volume monitoring.

### Fan (`fan`)
Created for universal actuator channels (`UNIVERSAL_ACTUATOR_CHANNEL`, such as the HmIP-WUA) configured with the `VENTILATION_ACTUATOR` channel role.
- **Speed Control**: Continuous ventilation control (`0-100%`) plus `turn_on` and `turn_off`. Turning the fan on without a percentage resumes the last non-zero speed (restored across Home Assistant restarts), falling back to the HCU default when no previous speed is known.
- **Role Switching**: Changing the channel role in the Homematic IP app (for example between `DIMMING_ACTUATOR` and `VENTILATION_ACTUATOR`) automatically reloads the integration to expose the matching `light` or `fan` entity.

### Binary Sensor (`binary_sensor`)
Created for discrete states:
- **Doors and Windows**: Device classes `door` and `window`.
- **Motion and Presence**: Device classes `motion` and `occupancy`.
- **Safety and Environmental**: Device classes `smoke`, `moisture` (water leaks, rain), `safety` (storm), `heat` (overheating).
- **Hardware Status**: Device classes `battery` (low battery), `connectivity` (unreach), `tamper` (sabotage), `problem` (mains failure).
- **Security System**: Intrusion alarm active (`binary_sensor.<hcu>_intrusion_alarm`), safety alarm active (`binary_sensor.<hcu>_safety_alarm`), vacation mode active (`binary_sensor.<hcu>_vacation_mode`).

### Sensor (`sensor`)
Created for numeric values and diagnostic metrics:
- **Climate and Weather**: Temperature, humidity, air pressure, wind speed, wind direction, rain totals, sunshine duration.
- **Air Quality**: CO2 concentration, PM1, PM2.5, PM10, AQI.
- **Energy and Power**: Active power (W), accumulated energy consumption (kWh), solar generation (kWh), gas volume (m3).
- **Water**: Flow rate (L/min), volume (L).
- **Hardware Diagnostics**: Duty cycle (%), carrier sense radio traffic (%), signal strength (RSSI in dBm), passage height, distance.
- **Valve State**: Adaption state of the valves of radiator thermostats and floor heating actuators (such as HmIP-FALMOT-C12), for example `adaption_done`, `adjustment_too_big` or `error_position`.

### Event (`event`)
Created for stateless button transmitters and wall remotes:
- **Wall Switches and Remotes**: Event types `press_short`, `press_long`, `press_long_start` and `press_long_stop`.
- **Doorbell Inputs**: Event type `ring`.

### Update (`update`)
Created for the HCU central unit and connected Homematic IP devices:
- Displays installed firmware version and notifies you when new firmware is available.

### Button (`button`)
Created for one-shot commands:
- **Identify Device**: Flashes device status LEDs.
- **Door Operations**: Unlatch door, send momentary impulse.
- **Acknowledge Safety Alarm**: Silences active smoke or water alarms without disarming intrusion protection.
- **Counter Resets**: Reset accumulated energy or water volume counters.

### Select (`select`)
Configuration choices:
- **Power-up Switch State**: Relay behavior after power loss (`OFF`, `ON`, `LAST_VALUE`).
- **Alarm Signals**: Acoustic tone selection and optical signal selection on alarm switching groups.

### Number (`number`)
Numeric settings:
- **Ramp Time**: Configures default transition time (0.1 to 16383 seconds) for dimming channels.
- **Temperature Offset**: Correction (-3.5 to +3.5 °C, step 0.5) the thermostat adds to its measured temperature. Use it to align radiator and wall thermostats with an external thermometer. Available in App User and DualBridge mode only (not Plugin User). If **User rights** is turned on in the Homematic IP app, writing it needs an app user with the role Normal user or Administrator: if the HCU answers `CLIENT_ACCESS_DENIED`, change the role of the Home Assistant user in the Homematic IP app under **Settings → User management → User overview**.
- **Room settings** (on each room heating group): **Boost Duration** (5 to 30 min, step 5), **Window Open Temperature** (setpoint while a window in the room is open), and **Minimum Temperature** / **Maximum Temperature** (the range the room's setpoint can be set to, 5.0 to 30.0 °C, step 0.5). Available in App User and DualBridge mode only (not Plugin User); the same **User rights** note as for Temperature Offset applies.

### Text (`text`)
Configuration fields:
- **Device PIN**: Configures device-specific authorization PIN for door locks and latches.

---

## Action Reference

The integration provides 11 actions (services) under the `hcu_integration` domain. Every action and parameter is verified against `services.yaml`. Home Assistant checks the fields of every action before it runs: a missing or unknown field, or a value outside the documented range, is rejected and nothing is sent to the HCU.

Home-wide actions (those without an entity `target`) also accept an optional `config_entry_id` field. You only need it when more than one HCU is set up. If omitted, the first loaded HCU is used and a warning is logged when two or more HCUs are loaded. In the visual action editor the field is shown as an HCU picker; in YAML you can copy the entry ID from that warning or from the YAML view of the visual editor.

### `hcu_integration.play_sound`
Plays a sound file on a compatible device such as the HmIP-MP3P. Target the device's `light` (or `switch`) entity; siren entities are not supported.

- **Targets**: Entities in domain `switch` or `light`. You can also pick a device or an area: the sound then plays on the sound channels there (the `light` entity of an HmIP-MP3P), and other entities are skipped.
- **Fields**:
  - `sound_file` (*Required*, string): `INTERNAL_SOUNDFILE`, `RANDOM_SOUNDFILE`, or `SOUNDFILE_001` to `SOUNDFILE_252` for a sound file stored on the device. Other values are rejected with an error.
  - `volume` (*Optional*, float, default: `1.0`): Volume level from `0.0` to `1.0`.
  - `duration` (*Optional*, float, default: `5.0`): Playback duration in seconds (0.1 to 16383 s).

```yaml
action: hcu_integration.play_sound
target:
  entity_id: switch.doorbell
data:
  sound_file: "SOUNDFILE_001"
  volume: 0.8
  duration: 4.5
```

### `hcu_integration.set_rule_state`
Enables or disables an automation rule inside the HCU.

- **Targets**: None.
- **Fields**:
  - `rule_id` (*Required*, string): The unique identifier of the rule in the HCU.
  - `enabled` (*Required*, boolean): Set to `true` to enable, or `false` to disable.
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).

```yaml
action: hcu_integration.set_rule_state
data:
  rule_id: "00000000-0000-0000-0000-000000000000"
  enabled: true
```

### `hcu_integration.activate_party_mode`
Activates party mode for a specific heating group with a custom setpoint temperature.

- **Targets**: Entities in domain `climate`. You can also pick a device or an area: party mode is then activated for the heating groups there, and other entities are skipped.
- **Fields**:
  - `temperature` (*Required*, float): Target temperature (5.0 °C to 30.0 °C, step 0.5 °C).
  - `end_time` (string): End date and time, for example `'2026-12-24 23:00'`. Any format Home Assistant can parse works, as does the HCU format `'2026_12_24 23:00'`. Required unless `duration` is given.
  - `duration` (integer): Duration in seconds (minimum 60 s). Required unless `end_time` is given.
  - Give exactly one of `end_time` and `duration`; a call with neither is rejected.

```yaml
action: hcu_integration.activate_party_mode
target:
  entity_id: climate.living_room
data:
  temperature: 21.5
  end_time: "2026-12-31 23:00"
```

### `hcu_integration.activate_vacation_mode`
Activates system-wide vacation mode for all heating groups until a specified date and time.

- **Targets**: None.
- **Fields**:
  - `temperature` (*Required*, float): Target setback temperature (5.0 °C to 30.0 °C, step 0.5 °C).
  - `end_time` (*Required*, string): End date and time, for example `'2026-12-24 23:00'`. Any format Home Assistant can parse works, as does the HCU format `'2026_12_24 23:00'`. A time with an offset is converted to Home Assistant's time zone.
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).

```yaml
action: hcu_integration.activate_vacation_mode
data:
  temperature: 16.0
  end_time: "2026-12-24 18:00"
```

### `hcu_integration.activate_eco_mode`
Activates system-wide permanent absence (Eco) mode for all heating groups.

- **Targets**: None.
- **Fields**:
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).

```yaml
action: hcu_integration.activate_eco_mode
```

### `hcu_integration.deactivate_absence_mode`
Deactivates any active absence mode (Vacation mode or Eco mode) and restores standard heating schedules.

- **Targets**: None.
- **Fields**:
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).

```yaml
action: hcu_integration.deactivate_absence_mode
```

### `hcu_integration.switch_on_with_time`
Turns on a switch actuator for a specific duration in seconds. The actuator turns off automatically when the timer expires.

- **Targets**: Entities in domain `switch`. You can also pick a device or an area: the switches there are then turned on for the given time, and other entities are skipped.
- **Fields**:
  - `on_time` (*Required*, float): On duration in seconds (0.1 to 16383 s).

```yaml
action: hcu_integration.switch_on_with_time
target:
  entity_id: switch.garden_irrigation_valve
data:
  on_time: 120.0
```

### `hcu_integration.set_cooling_mode`
Enables or disables system-wide cooling mode for all heating groups.

- **Targets**: None.
- **Fields**:
  - `cooling` (*Required*, boolean): Set to `true` to activate cooling mode, or `false` to deactivate.
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).

```yaml
action: hcu_integration.set_cooling_mode
data:
  cooling: true
```

### `hcu_integration.send_api_command`
Sends a raw command to the HCU Connect API. Useful for specialized device features documented in eQ-3 API specifications.

- **Targets**: None.
- **Fields**:
  - `path` (*Required*, string): API endpoint path (for example `'/hmip/device/control/setOpticalSignal'`).
  - `body` (*Required*, object): JSON payload dictionary matching the endpoint requirements.
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).

```yaml
action: hcu_integration.send_api_command
data:
  path: "/hmip/device/control/setOpticalSignal"
  body:
    deviceId: "3014F711A00023E0C9A5E9356"
    channelIndex: 8
    opticalSignalBehaviour: "FLASH_MIDDLE"
    simpleRGBColorState: "PURPLE"
    dimLevel: 0.42
```

### `hcu_integration.create_user_message_request`
Creates an interactive notification message displayed in the Homematic IP smartphone app.

- **Targets**: None.
- **Fields**:
  - `message_category` (*Required*, string): Category: `INFO`, `WARN`, or `ERROR`.
  - `user_message_id` (*Required*, string): Unique identifier for this message.
  - `title` (*Required*, string or object): Notification title text, or dictionary with language keys (for example `{"en": "Title", "de": "Titel"}`).
  - `message` (*Required*, string or object): Notification body text, or dictionary with language keys.
  - `behavior_type` (*Required*, string): Dismissal behavior:
    - `ACKNOWLEDGEABLE_BY_OK`
    - `ACKNOWLEDGEABLE_BY_YES_NO`
    - `DISMISSIBLE`
    - `NOT_DISMISSIBLE`
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).
- **Connection mode**: Plugin User or DualBridge. In App User mode the action fails with an error, because user messages are sent over the Plugin User connection.
- **Result**: The action waits up to 10 seconds for the HCU to confirm the message. It fails with an error if the HCU rejects the message, does not answer in time, or the Plugin User connection is down.

```yaml
action: hcu_integration.create_user_message_request
data:
  message_category: "INFO"
  user_message_id: "WASHER_FINISHED"
  title: "Washing Machine"
  message: "The laundry cycle has finished."
  behavior_type: "ACKNOWLEDGEABLE_BY_OK"
```

### `hcu_integration.delete_user_message_request`
Removes a previously published user message from the Homematic IP app.

- **Targets**: None.
- **Fields**:
  - `user_message_id` (*Required*, string): The unique identifier used when creating the message.
  - `config_entry_id` (*Optional*, string): Config entry ID of the target HCU (only needed with more than one HCU).
- **Connection mode**: Plugin User or DualBridge. In App User mode the action fails with an error, because user messages are sent over the Plugin User connection.
- **Result**: The action waits up to 10 seconds per request for the HCU to confirm the deletion. It succeeds if the message is deleted or already absent on the HCU, and fails with an error if the HCU rejects the request with an error, does not answer in time, or the Plugin User connection is down.

```yaml
action: hcu_integration.delete_user_message_request
data:
  user_message_id: "WASHER_FINISHED"
```
