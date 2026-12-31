# ⚠️ BREAKING CHANGES

> 💡 **Tip:** The best way to get notified about issues in Home Assistant
> is [Spook](https://github.com/frenck/spook) — a powerful HACS integration
> that surfaces broken entities and config issues directly in the HA Repairs panel.
> See [spook.boo](https://spook.boo) for more.

---

## 2.11.0 - 2027-01-01

*Applies only to energy sensor interfaces such as the **HmIP-ESI-IND** and **HmIP-ESI**; the HmIP-WSM watering actuator is not affected:*

- **Water volume and flow now use m³ and m³/h instead of L and L/min (#585):** the numbers reported by the HCU stay the same, only the wrong unit is corrected (354.26 L becomes 354.26 m³).
  - Remove template sensors or helpers that multiply the volume by 1000, otherwise the result is 1000 times too high. Check automations that use thresholds on these sensors.
  - Long-term statistics recorded since `2.1.0` are too small by a factor of 1000 (volume). The correction can appear as a one-time jump in the statistics and the Energy dashboard; adjust it under **Developer tools > Statistics** if needed.
- **Surplus water entities removed (#585):** *Water Volume* and *Water Flow* disappear from interfaces that do not support them (for example gas meters), and *Reset Water Volume* disappears from all energy sensor interfaces. Remove them from dashboards and automations.

*Applies only to users of the opt-in Alpha **HA Entity Bridge** feature:*

- **Virtual HCU devices moved out of the options (#584):** add, edit and delete them directly on the integration page instead of under *Configure → Home Assistant Entities → HCU*. Existing devices are moved automatically and keep their IDs, so they do not need to be added to the HCU again. Several devices can no longer be removed in one step.
- **Create a backup before updating:** older versions cannot read the moved devices. After a downgrade to 2.10 or earlier the bridge has no devices until you update again or restore the backup.

## 2.9.0 - 2026-12-04

*Applies only to users of the opt-in Alpha **HA Entity Bridge** feature:*

- **Automatic sensor unit conversion (#555):** bridged sensors reporting in non-default units (such as °F, m/s, mph, kW, Wh, MWh, inches, miles, or seconds/minutes for sunshine duration) are now converted automatically to Connect API target units (°C, km/h, W, kWh, mm, km, integer hours). Remove any workaround template sensors you previously created solely to convert units for the bridge.
- **Shading percentage polarity and scaling (#555):** `WINDOW_COVERING` number entities using `%` or a maximum greater than `1.01` now scale and invert Home Assistant percentages (`100` = open, `0` = closed) to Connect API levels (`0.0` = open, `1.0` = closed). Direct `0..1.01` number entities keep their scale unchanged. Check bridged number helpers on window coverings if you previously inverted them manually.
- **`ENERGY_METER` requires `power` (#555):** new and edited `ENERGY_METER` bridged devices now require a `power` (`CurrentPower`) entity per Connect API 6.6.5. Legacy saved devices missing a required feature are skipped from `DISCOVER_RESPONSE` with a one-time warning instead of risking rejection of the full discovery payload; open *Edit HA Entity Device* in the integration options to add the missing entity.

## 2.8.0 - 2026-11-16

- **Connectivity sensor reports *Disconnected* instead of `unavailable` on unreachable battery devices (#539):** when a device reports `unreach: true` while the HCU itself is connected, its *Connectivity* binary sensor now stays available and turns `off` (*Disconnected*) instead of `unavailable` (all other entities of that device still turn `unavailable`). Update automations that previously triggered on `to: "unavailable"` for the connectivity sensor to trigger on `to: "off"` instead.
- **Upfront input validation on all 11 actions (#538):** action calls with unknown, missing, or out-of-range fields now fail Home Assistant schema validation before anything is sent to the HCU. Remove unsupported fields or out-of-range values from YAML automations and scripts.
- **User message actions wait for the HCU response and report errors (#549):** `hcu_integration.create_user_message_request` and `hcu_integration.delete_user_message_request` now wait up to 10 seconds per request for the HCU's response instead of returning immediately after sending. Calls rejected by the HCU, calls that time out, and calls made on an App-User-only entry (`user_message_requires_plugin_user`) now raise a translated error and stop the automation or script unless `continue_on_error: true` is set (since `2.8.1`, `delete_user_message_request` is idempotent again and succeeds when the message is already absent on the HCU).
- **Door latch and blocked cooling commands raise translated errors instead of silently returning (#546):** pressing a door latch button without a stored client ID or PIN profile authorization, and setting a room temperature while cooling mode is active and blocked for that room, now raise translated errors instead of silently doing nothing. Add `continue_on_error: true` if subsequent steps in a script or automation should still run.

## 2.7.2 - 2026-11-13

- **Siren entity only in App User and DualBridge mode:** the HCU sounds alarm sirens such as the HmIP-ASIR only through its test signal requests, and it rejects those requests from plugins. Plugin User entries therefore no longer get a `siren` entity (it never made a sound there); an existing `siren` entity on a Plugin User entry is removed at the next start. Remove automations that used it, or switch the entry to DualBridge via **Reconfigure** to get the siren.

## 2.7.1 - 2026-11-11

- **Entities are unavailable while the HCU connection is down:** during an HCU restart, a firmware update or a network outage, the entities of the integration now show as `unavailable` instead of keeping their last value. Automations that trigger on `unavailable`, or on any state change, now also fire when the connection drops and when it comes back. Add a condition such as `not_from: unavailable` / `not_to: unavailable` to state triggers that should ignore outages. The *Use Internal On-time* switches and *Ramp Time* numbers are the exception: they are settings stored in Home Assistant and keep their value, so do not use them to detect an outage.

## 2.7.0 - 2026-11-06

- **Alarm signal test selects removed where they could not work:** the acoustic and optical test signal selects of alarm groups are no longer created in Plugin User mode (the HCU rejects these requests from plugins) and for alarm groups without an alarm siren, such as a group with only smoke detectors. Automations that use these selects in such setups need to be removed; they never played a signal there.

## 2.6.1 - 2026-10-22

- **Failed commands report an error:** when the HCU rejects a command or cannot be reached, switching, dimming, valves, buttons, selects, climate presets and party mode, alarm arming and locks now show an error and stop the automation or script, as Home Assistant expects. Before, the failure was only logged and the action finished as if it had worked. Add `continue_on_error: true` to an action if your automation should keep running.

## 2.6.0 - 2026-10-21

- **`activate_party_mode` with both `end_time` and `duration`:** such a call used to start party mode with `end_time` and ignore `duration`. It now fails with an error, as `end_time` and `duration` were always documented as mutually exclusive. Remove one of the two from the action.
- **Entity names in German installations:** entity names are now translated. In a German Home Assistant, existing entities show German names (for example "Wohnzimmer Thermostat Temperatur"); their entity IDs do not change. Entities created after the update get German-based entity IDs, as Home Assistant does for every translated integration. Names you set yourself are kept. English installations are not affected.

## 2.4.0 - 2026-10-19

- **Entity names follow Home Assistant's naming scheme:** every entity is now named after its device, followed by the entity name. Entity IDs do not change, so automations, scripts and dashboards keep working. Only the displayed names change:
  - Entities on labelled channels show the device name first, e.g. "Wall Switch Kitchen Light" instead of "Kitchen Light".
  - The alarm panel and vacation mode sensor belong to the HCU device: "Home Control Unit Alarm" and "Home Control Unit Vacation mode" instead of "Homematic IP Alarm" and "Vacation Mode".
  - HCU sensors drop the duplicated "Homematic IP HCU" in their names.
  - Unlabelled channels of devices with several channels get a number, e.g. "Garden Actuator Switch 2" instead of just "Garden Actuator".
  - If you renamed an entity yourself, your name is kept.
- **Home Assistant 2026.8.0 or newer required:** older versions are no longer supported. HACS will not offer this update on older Home Assistant versions.
- **Entity name prefix removed:** the prefix option was taken out of the setup in 2.1.0; prefixes stored in older config entries are now removed as well. A repair notice explains the change. To tell devices of several hubs apart, assign them to areas or floors, or rename the devices.

## 2.3.0 - 2026-10-18

- **Heating groups at minimum temperature now report `off`:** A heating group in manual mode whose setpoint is at or below its minimum temperature (for example 4.5 °C) now shows HVAC mode `off` instead of `heat`. Automations or templates that check for `heat` in this situation must be updated.
- **Eco preset is only listed while Eco is active:** Eco mode is home-wide and cannot be set per heating group (see 1.19.6, #268). The `eco` preset now only appears in a thermostat's preset list while the home-wide Eco/absence mode is active, so it shows the real state. Use `hcu_integration.activate_eco_mode` to turn Eco on.
- **Integration actions now report errors:** Actions such as `hcu_integration.play_sound`, `activate_party_mode`, `switch_on_with_time`, `activate_vacation_mode` and `send_api_command` used to log failures and finish silently. They now raise an error, so a failing action stops the automation or script, as Home Assistant expects. Add `continue_on_error: true` to the action if your automation should keep running. When an action targets several entities, every entity is still processed first and one error lists all entities that failed.
- **HA Entity Bridge (alpha) devices report more features:** Bridged devices now also report the on-time (auto-off) feature, and features of devices that are currently off. Devices that were already added to the HCU may not show the new features until they are removed and added again in the Homematic IP app.

## 2.1.0 - 2026-06

- **Watering actuator entities changed from switch to valve:** `WATERING_ACTUATOR` and `WATERING_CONTROLLER` channels are now exposed as **valve** entities instead of switches. The entity IDs change from `switch.<name>` to `valve.<name>`. Any automations, scripts, or dashboards that reference the old `switch.*` entity IDs must be updated. The old switch entities will appear as unavailable after the update and can be removed from the entity registry.
- **Global PIN removed:** The optional System PIN field has been fully removed from the App User authentication flow. As announced in v2.0.0, the Global PIN is no longer supported. Use the per-device Access Authorization PIN (Device Code) exclusively. Existing installations are not affected — the PIN was never stored in the config entry and no migration is required.
- **Entity prefix option removed:** The "Entity Prefix" field has been removed from the setup and options flow — new prefixes can no longer be configured. Existing prefixes already stored in your config entry are preserved and continue to work. Home Assistant automatically includes the area name in entity IDs, so assigning your devices to an area gives you a natural prefix for disambiguation (e.g. devices in an area named "House 1" will have entity IDs like `sensor.house_1_living_room_temperature`). Use **Settings → Areas** to organize and prefix your devices going forward.

## 2.0.0 - 2025-05-26

- **Doorbell sensor** now uses event type `ring` on `hcu_integration_event` (#40)
- **Button event types** (`ring`, `press`, `press_short`, `press_long`, `press_long_start`, `press_long_stop`) are now lowercase and no longer prefixed with `key_`
- **Event data field renamed:** `channel` → `subtype` in `hcu_integration_event`. Update your automations accordingly.
- **Button pair fix:** Button presses on combined button pairs were reported on the wrong channel. This has been corrected — update your automations if affected.
- **Switches** are now displayed as outlet, switch, or light depending on the setting in the Homematic IP app.  
  Note: Existing switch entities configured as "Light" may no longer appear under the switch platform. Check your automations and dashboards after updating.
- **Global PIN deprecation:** The Global PIN will be removed in a future version. Migrate all existing implementations to use the Device Code exclusively.

## 1.19.6 - 2026-01-23

- **Eco mode can no longer be set via heating groups**  
  (#268) Eco mode has been disabled for heating groups. To enable Eco mode globally, use the service `hcu_integration.activate_eco_mode`.

## 1.19.5 - 2026-01-13

- **WINDOW state supported only for `ROTARY_HANDLE_CHANNEL` (HmIP-SRH) (#175)**  
  For all other devices, these entities will be removed. Non-available entities must be deleted manually via **Settings → Devices & Services → Entities**.  
  Tip: Filter by **integration** and status **"not available"** to simplify cleanup. Multiple entities/devices can be deleted at once.
