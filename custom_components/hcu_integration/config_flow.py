# custom_components/hcu_integration/config_flow.py
"""Config flow for the Homematic IP Local (HCU) integration."""

import asyncio
from datetime import datetime, timedelta
import ipaddress
import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
import uuid

import aiohttp
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    UnknownEntry,
)
from homeassistant.const import ATTR_TEMPERATURE, CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    aiohttp_client,
    device_registry as dr,
    entity_registry as er,
    selector,
    translation,
)
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.util import dt as dt_util

# Type checking uses the probatio types that Home Assistant 2026.10 and
# newer declare. At runtime only voluptuous is imported: older supported
# releases do not ship probatio, newer ones alias voluptuous to it.
if TYPE_CHECKING:
    import probatio as vol
else:
    import voluptuous as vol

from .alarm_code import hash_alarm_code, is_valid_alarm_code
from .api import HcuApiClient, HcuApiError
from .const import (
    ATTR_END_TIME,
    AUTH_TYPE_APP,
    AUTH_TYPE_DUAL,
    AUTH_TYPE_PLUGIN,
    CONF_ADVANCED_ATTRIBUTES,
    CONF_ADVANCED_DEBUGGING,
    CONF_ALARM_CODE,
    CONF_ALARM_CODE_ARM_REQUIRED,
    CONF_ALARM_CODE_CONFIRM,
    CONF_ALARM_CODE_HASH,
    CONF_ALARM_CODE_REMOVE,
    CONF_APP_CLIENT_ID,
    CONF_APP_TOKEN,
    CONF_AUTH_TYPE,
    CONF_AUTO_RELOAD_ON_DEVICE_CHANGE,
    CONF_COMFORT_TEMPERATURE,
    CONF_DEV,
    CONF_DISABLE_UNCONFIGURED_CHANNELS,
    CONF_DISABLED_GROUPS,
    CONF_DISABLED_OEMS,
    CONF_HA_DEVICES,
    CONF_HCU_SGTIN,
    CONF_PLUGIN_CLIENT_ID,
    CONF_PLUGIN_TOKEN,
    CONF_UNIQUE_PLUGIN_ID,
    CONF_ZEROCONF_NAME,
    CONF_ZEROCONF_TYPE,
    DEFAULT_ADVANCED_ATTRIBUTES,
    DEFAULT_ADVANCED_DEBUGGING,
    DEFAULT_AUTO_RELOAD_ON_DEVICE_CHANGE,
    DEFAULT_COMFORT_TEMPERATURE,
    DEFAULT_DEV,
    DEFAULT_DISABLE_UNCONFIGURED_CHANNELS,
    DOMAIN,
    HA_DEVICE_TYPE_FEATURES,
    HA_FEATURE_DOMAINS,
    HA_MAINTENANCE_FEATURE_KEYS,
    HCU_PLUGIN_WS_PORT,
    HCU_REST_PORT,
    HUE_MODEL_TOKEN,
    LEGACY_FEATURE_FALLBACK,
    MANUFACTURER_EQ3,
    MANUFACTURER_HUE,
    PLUGIN_ID,
    SUPPORTED_GROUP_TYPES,
    WEBSOCKET_CONNECT_TIMEOUT,
    determine_ha_device_type,
)
from .util import (
    compute_client_auth,
    create_unverified_ssl_context,
    extract_hcu_error_code,
    get_device_manufacturer,
    get_entry_coordinator,
    get_group_type,
    is_valid_sgtin,
    normalize_sgtin,
)

_INVALID_SGTIN_ERROR_CODES = (
    "INVALID_REQUEST",
    "INVALID_PARAMETER_VALUE",
    "CLIENT_INVALID_AUTHORIZATION",
)

# Overall timeout in seconds for verifying the HCU ID on a new host during reconfigure.
_HCU_VERIFY_TIMEOUT = 30

_AUTH_MODE_LABELS = {
    AUTH_TYPE_PLUGIN: "Plugin User",
    AUTH_TYPE_APP: "App User",
    AUTH_TYPE_DUAL: "DualBridge (App + Plugin)",
}

if TYPE_CHECKING:
    from .coordinator import HcuCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_will_remove_config_entry(
    hass: HomeAssistant, config_entry: ConfigEntry
) -> None:
    """Handle removal of a config entry."""
    _LOGGER.warning(
        "The HCU integration has been removed. For security, please manually delete the "
        "'Home Assistant Integration' client from your Homematic IP smartphone app "
        "or HCUweb to revoke the old API token."
    )


def get_third_party_oems(client: "HcuApiClient | None") -> set[str]:
    """Discover third-party OEMs from the HCU state."""
    third_party_oems = set()
    if client and client.state:
        for device in client.state.get("devices", {}).values():
            manufacturer = get_device_manufacturer(device)
            if manufacturer != MANUFACTURER_EQ3:
                third_party_oems.add(manufacturer)
    return third_party_oems


def get_groups(client: "HcuApiClient | None") -> set[str]:
    """Return group types that exist in HCU state and are mapped to HA entities."""
    group_types: set[str] = set()

    if client and client.state:
        for group in client.state.get("groups", {}).values():
            group_type = get_group_type(group)
            if group_type and group_type in SUPPORTED_GROUP_TYPES:
                group_types.add(group_type)

    return group_types


class HcuConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the Homematic IP HCU Integration."""

    VERSION = 7
    reauth_entry: ConfigEntry | None = None

    def __init__(self) -> None:
        """Initialize the config flow."""
        super().__init__()
        self._config_data: dict[str, Any] = {}
        self._address_change_entry_id: str = ""
        self._address_change_host: str = ""
        self._app_client_id: str = ""
        self._app_client_auth: str = ""
        self._app_access_point_id: str = ""
        self._app_new_token: str = ""
        self._app_new_client_id: str = ""
        self._is_dual_setup: bool = False
        self._plugin_new_token: str = ""
        self._plugin_new_client_id: str = ""
        self._keep_app_token: bool = False
        self._keep_plugin_token: bool = False
        self._refresh_app_token: bool = False
        self._refresh_plugin_token: bool = False
        self._keep_tokens: bool = False
        self._confirm_task: asyncio.Task | None = None
        self._plugin_ws_error: str = ""
        self._plugin_ws_retried: bool = False

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> "HcuOptionsFlowHandler":
        """Get the options flow for this handler."""
        return HcuOptionsFlowHandler()

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle zeroconf discovery of a Homematic IP HCU."""
        host = None
        for addr in discovery_info.addresses:
            try:
                ip_addr = ipaddress.ip_address(addr)
                if ip_addr.version == 4:
                    host = str(ip_addr)
                    break
            except ValueError:
                continue

        if not host:
            return self.async_abort(reason="no_ipv4_address")

        if entry := self._async_entry_for_discovered_hcu(discovery_info.name, host):
            if entry.data.get(CONF_HOST) == host:
                return self._async_store_zeroconf_name(entry, discovery_info)
            # A known HCU at a new address. The saved token would be sent to
            # that address on the next connection, and the zeroconf name alone
            # does not prove that the HCU answers there, so the user confirms.
            await self.async_set_unique_id(discovery_info.hostname)
            # Abort if the user ignored this HCU's discovery. The matched entry
            # itself may use the hostname as unique ID (when the HCU could not
            # be read during setup), so it does not count.
            keyed = self.hass.config_entries.async_entry_for_domain_unique_id(
                DOMAIN, discovery_info.hostname
            )
            if keyed is not None and keyed.entry_id != entry.entry_id:
                return self.async_abort(reason="already_configured")
            self._address_change_entry_id = entry.entry_id
            self._address_change_host = host
            self.context["title_placeholders"] = {"host": host}
            return await self.async_step_confirm_new_address()

        # Setting a unique_id lets Home Assistant deduplicate concurrent
        # discovery flows for the same device and enables the "Ignore" option,
        # which is otherwise unavailable for discovery flows without one.
        await self.async_set_unique_id(discovery_info.hostname)
        self._abort_if_configured_with_host(host)

        self._config_data = {
            CONF_HOST: host,
            # Recorded so the integration can later re-query zeroconf for all
            # of the HCU's currently known addresses (e.g. when it's reachable
            # over both WLAN and Ethernet) and register a MAC for each.
            CONF_ZEROCONF_NAME: discovery_info.name,
            CONF_ZEROCONF_TYPE: discovery_info.type,
        }

        self.context["title_placeholders"] = {"host": host}
        return await self.async_step_confirm()

    @callback
    def _async_entry_for_discovered_hcu(
        self, zeroconf_name: str, host: str
    ) -> ConfigEntry | None:
        """Return the entry of an already configured HCU that was discovered.

        The zeroconf name stays the same when the HCU gets a new address. An
        entry without a stored name (added by IP address) is matched by its
        host. An entry that already has a different name is never matched by
        host: another HCU may have been given its old address.
        """
        entries = self._async_current_entries(include_ignore=False)
        for entry in entries:
            if entry.data.get(CONF_ZEROCONF_NAME) == zeroconf_name:
                return entry
        for entry in entries:
            if not entry.data.get(CONF_ZEROCONF_NAME) and (
                entry.data.get(CONF_HOST) == host
            ):
                return entry
        return None

    @callback
    def _async_store_zeroconf_name(
        self, entry: ConfigEntry, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Remember the zeroconf name of an HCU found at its configured address."""
        if entry.data.get(CONF_ZEROCONF_NAME) != discovery_info.name:
            self.hass.config_entries.async_update_entry(
                entry,
                data={
                    **entry.data,
                    CONF_ZEROCONF_NAME: discovery_info.name,
                    CONF_ZEROCONF_TYPE: discovery_info.type,
                },
            )
        return self.async_abort(reason="already_configured")

    async def async_step_confirm_new_address(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask before a known HCU is used at the address it was discovered at."""
        entry = self.hass.config_entries.async_get_entry(self._address_change_entry_id)
        if entry is None:
            return self.async_abort(reason="already_configured")

        if user_input is not None:
            self.hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_HOST: self._address_change_host}
            )
            # A loaded entry reloads through its update listener. An entry
            # waiting to retry the old address is reloaded here.
            if entry.state is ConfigEntryState.SETUP_RETRY:
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
            return self.async_abort(reason="address_updated")

        return self.async_show_form(
            step_id="confirm_new_address",
            description_placeholders={
                "title": entry.title,
                "old_host": entry.data[CONF_HOST],
                "host": self._address_change_host,
            },
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm setup of a discovered HCU."""
        if user_input is not None:
            return await self.async_step_auth_type_selection()

        return self.async_show_form(
            step_id="confirm",
            description_placeholders={"host": self._config_data[CONF_HOST]},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial setup step where the user provides the host and ports."""
        if user_input is not None:
            host = user_input[CONF_HOST]
            await self.async_set_unique_id(host)
            self._abort_if_configured_with_host(host)

            self._config_data = user_input

            return await self.async_step_auth_type_selection()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required("host", default=self.context.get("host", "")): str,
                }
            ),
        )

    async def async_step_auth_type_selection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose which connections to set up: App User, Plugin User, or both."""
        errors: dict[str, str] = {}
        # Brand-new entries always pair under the plain PLUGIN_ID. The unique
        # per-entry variant (PLUGIN_ID + random suffix, letting multiple HA
        # instances pair with the same HCU without colliding on one shared
        # plugin identity) is a developer-mode-only feature — it can only be
        # opted into later, via reconfigure, once the entry (and its dev
        # option) exists. See async_step_reconfigure_auth.

        if user_input is not None:
            use_app = user_input.get("use_app_user", False)
            use_plugin = user_input.get("use_plugin_user", False)
            if not use_app and not use_plugin:
                errors["base"] = "select_at_least_one"
            else:
                self._is_dual_setup = use_app and use_plugin
                if use_app:
                    return await self.async_step_app_auth_init()
                return await self.async_step_auth()

        return self.async_show_form(
            step_id="auth_type_selection",
            data_schema=vol.Schema(
                {
                    vol.Required("use_app_user", default=True): BooleanSelector(),
                    vol.Required("use_plugin_user", default=True): BooleanSelector(),
                }
            ),
            errors=errors,
        )

    async def async_step_app_auth_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """App User setup: send connectionRequest, then prompt button press."""
        errors: dict[str, str] = {}
        debug_info = ""
        host = self._config_data[CONF_HOST]
        auth_port = HCU_REST_PORT

        entry_id = self.context.get("entry_id")
        entry = self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        coordinator = get_entry_coordinator(entry)
        api_client = coordinator.client if coordinator else None
        sgtin_from_client = (
            (
                api_client.hcu_device_id
                or api_client.state.get("home", {}).get("accessPointId", "")
            )
            or ""
            if api_client
            else ""
        )
        sgtin_default = sgtin_from_client or (
            entry.data.get(CONF_HCU_SGTIN, "") if entry else ""
        )

        if user_input is not None:
            self._app_access_point_id = normalize_sgtin(user_input.get("sgtin", ""))
            if not self._app_access_point_id:
                errors["sgtin"] = "sgtin_required"
            elif not is_valid_sgtin(self._app_access_point_id):
                errors["sgtin"] = "invalid_sgtin_format"
            else:
                self._app_client_id = str(uuid.uuid4())
                self._app_client_auth = compute_client_auth(self._app_access_point_id)

                session = aiohttp_client.async_get_clientsession(self.hass)
                ssl_context = await create_unverified_ssl_context(self.hass)
                url = f"https://{host}:{auth_port}/hmip/auth/connectionRequest"
                try:
                    await self._async_connection_request(
                        session,
                        host,
                        auth_port,
                        self._app_client_id,
                        self._app_client_auth,
                        self._app_access_point_id,
                        ssl_context,
                    )
                except aiohttp.ClientResponseError as exc:
                    if exc.status == 400 and exc.message in _INVALID_SGTIN_ERROR_CODES:
                        errors["sgtin"] = "invalid_sgtin"
                    else:
                        errors["base"] = "cannot_connect"
                    debug_info = f"HTTP {exc.status} at {url}: {exc.message}"
                    _LOGGER.error("connectionRequest HTTP error: %s", debug_info)
                except (TimeoutError, aiohttp.ClientError) as exc:
                    errors["base"] = "cannot_connect"
                    debug_info = f"{type(exc).__name__}: {exc}"
                except Exception as exc:
                    _LOGGER.exception("Unexpected error during connectionRequest")
                    errors["base"] = "unknown"
                    debug_info = f"{type(exc).__name__}: {exc}"
                else:
                    # Outside the try: aborts and errors of the next step must not
                    # be reported as a failed connection request.
                    return await self.async_step_app_auth_confirm()

        sgtin_value = (
            (self._app_access_point_id or sgtin_default)
            if user_input is not None
            else sgtin_default
        )

        return self.async_show_form(
            step_id="app_auth_init",
            data_schema=vol.Schema(
                {
                    vol.Required("sgtin", default=sgtin_value): str,
                }
            ),
            description_placeholders={"hcu_ip": host, "debug_info": debug_info},
            errors=errors,
        )

    async def async_step_app_auth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """App User setup: wait for system button press via background polling."""
        host = self._config_data[CONF_HOST]

        if self._confirm_task is None:
            session = aiohttp_client.async_get_clientsession(self.hass)
            ssl_context = await create_unverified_ssl_context(self.hass)
            self._confirm_task = self.hass.async_create_task(
                self._wait_for_button(
                    session,
                    host,
                    HCU_REST_PORT,
                    self._app_client_id,
                    self._app_client_auth,
                    self._app_access_point_id,
                    ssl_context,
                )
            )

        if not self._confirm_task.done():
            return self.async_show_progress(
                step_id="app_auth_confirm",
                progress_action="wait_for_button",
                progress_task=self._confirm_task,
            )

        try:
            self._confirm_task.result()
        except Exception as exc:  # noqa: BLE001 - any failure ends in the timeout step
            _LOGGER.error("System button confirmation failed: %s", exc)
            self._confirm_task = None
            return self.async_show_progress_done(next_step_id="button_timeout")

        self._confirm_task = None
        self._config_data[CONF_APP_TOKEN] = self._app_new_token
        self._config_data[CONF_HCU_SGTIN] = self._app_access_point_id
        self._config_data[CONF_APP_CLIENT_ID] = self._app_new_client_id

        if self._is_dual_setup:
            return self.async_show_progress_done(next_step_id="auth")

        self._config_data.pop(CONF_PLUGIN_TOKEN, None)
        self._config_data.pop(CONF_PLUGIN_CLIENT_ID, None)
        self._config_data[CONF_AUTH_TYPE] = AUTH_TYPE_APP
        return self.async_show_progress_done(next_step_id="select_oems")

    async def async_step_button_timeout(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Abort the flow when the system button was not pressed in time."""
        return self.async_abort(reason="button_timeout")

    async def async_step_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the authentication step where the user provides an activation key."""
        errors = {}
        debug_info = ""
        host = self._config_data.get("host", "HOST_NOT_FOUND")

        if user_input is not None:
            activation_key = user_input["activation_key"]
            session = aiohttp_client.async_get_clientsession(self.hass)
            ssl_context = await create_unverified_ssl_context(self.hass)

            try:
                auth_token = await self._async_get_auth_token(
                    session, host, HCU_REST_PORT, activation_key, ssl_context
                )
                client_id = await self._async_confirm_auth_token(
                    session,
                    host,
                    HCU_REST_PORT,
                    activation_key,
                    auth_token,
                    ssl_context,
                )

                _LOGGER.info(
                    "Successfully received and confirmed auth token from HCU at %s",
                    host,
                )

                self._config_data[CONF_PLUGIN_TOKEN] = auth_token
                self._config_data[CONF_PLUGIN_CLIENT_ID] = client_id
                self._config_data[CONF_AUTH_TYPE] = (
                    AUTH_TYPE_DUAL if self._is_dual_setup else AUTH_TYPE_PLUGIN
                )

            except aiohttp.ClientResponseError as err:
                debug_info = f"\n\n`HTTP {err.status}: {err.message}`"
                errors["base"] = "cannot_connect"
            except (TimeoutError, aiohttp.ClientError) as err:
                debug_info = f"\n\n`{type(err).__name__}: {err}`"
                errors["base"] = "cannot_connect"
            except ValueError as err:
                _LOGGER.error("Invalid response from HCU: %s", err)
                debug_info = f"\n\n`{err}`"
                errors["base"] = "invalid_key"
            except Exception as err:
                _LOGGER.exception("An unexpected error occurred during handshake")
                debug_info = f"\n\n`{type(err).__name__}: {err}`"
                errors["base"] = "unknown"
            else:
                # Outside the try: select_oems may abort the flow (HCU already
                # configured), which must not be shown as an unknown error.
                return await self.async_step_select_oems()

        return self.async_show_form(
            step_id="auth",
            data_schema=vol.Schema({vol.Required("activation_key"): str}),
            description_placeholders={"hcu_ip": host, "debug_info": debug_info},
            errors=errors,
        )

    async def async_step_select_oems(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step to select third-party OEMs to import capabilities from."""
        host = self._config_data[CONF_HOST]
        token = self._config_data.get(CONF_PLUGIN_TOKEN, "")
        auth_type = self._config_data.get(CONF_AUTH_TYPE, "")
        app_token = self._config_data.get(CONF_APP_TOKEN, "")
        access_point_id = self._config_data.get(CONF_HCU_SGTIN, "")
        client_id_val = self._config_data.get(CONF_PLUGIN_CLIENT_ID, "")
        listener_task = None

        session = aiohttp_client.async_get_clientsession(self.hass)
        client = HcuApiClient(
            self.hass,
            host,
            token,
            session,
            client_id=client_id_val,
            auth_type=auth_type,
            access_point_id=access_point_id,
            app_token=app_token,
        )

        plugin_ws_error: str | None = None
        try:
            if auth_type == AUTH_TYPE_APP:
                # App User: get_system_state uses REST — no WebSocket needed
                await client.get_system_state()
            elif auth_type == AUTH_TYPE_DUAL:
                # DualBridge: get_system_state uses REST, but the Plugin
                # WebSocket must be reachable for the plugin features.
                plugin_ws_error = await self._async_check_plugin_websocket(client)
                if plugin_ws_error is None:
                    await client.get_system_state()
            else:
                # Plugin: get_system_state requires an active WebSocket connection
                plugin_ws_error = await self._async_check_plugin_websocket(client)
                if plugin_ws_error is None:
                    listener_task = self.hass.async_create_task(client.listen())
                    try:
                        await client.get_system_state()
                    finally:
                        if client.is_connected:
                            await client.disconnect()
                        listener_task.cancel()
        except (TimeoutError, HcuApiError, ConnectionError, aiohttp.ClientError):
            _LOGGER.warning(
                "Failed to connect to HCU during OEM selection. Proceeding without selection."
            )
            return self.async_create_entry(
                title="Homematic IP Local (HCU)",
                data=self._config_data,
            )

        if plugin_ws_error is not None:
            # Without the Plugin WebSocket the entry could never finish setup
            # (Plugin User) or would silently lose the plugin features
            # (DualBridge), so ask the user to open the port first.
            self._plugin_ws_error = plugin_ws_error
            return await self.async_step_plugin_websocket()

        third_party_oems = get_third_party_oems(client)

        if client.hcu_device_id:
            await self.async_set_unique_id(
                client.hcu_device_id, raise_on_progress=False
            )
            self._abort_if_configured_with_host(host)

        if not third_party_oems:
            return self.async_create_entry(
                title="Homematic IP Local (HCU)",
                data=self._config_data,
            )

        if user_input is not None:
            disabled_oems = user_input.get("disabled_oems", [])

            return self.async_create_entry(
                title="Homematic IP Local (HCU)",
                data=self._config_data,
                options={"disabled_oems": disabled_oems},
            )

        third_party_oems_list = sorted(third_party_oems)

        schema = {
            vol.Optional(
                "disabled_oems",
                default=[],
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=third_party_oems_list,
                    multiple=True,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )
        }

        return self.async_show_form(
            step_id="select_oems",
            data_schema=vol.Schema(schema),
            description_placeholders={},
        )

    async def _async_check_plugin_websocket(self, client: HcuApiClient) -> str | None:
        """Open the Plugin WebSocket and return why it failed, or None.

        The HCU only listens on port 9001 when "Expose the Connect API
        WebSocket" is turned on in its web interface. The activation key works
        without it, so a refused connection only shows up here. Plugin User
        keeps the connection open for the system state request; DualBridge
        closes it again because it reads the state over REST.
        """
        is_dual = self._config_data.get(CONF_AUTH_TYPE) == AUTH_TYPE_DUAL
        try:
            async with asyncio.timeout(WEBSOCKET_CONNECT_TIMEOUT):
                if is_dual:
                    await client.connect_plugin()
                else:
                    await client.connect()
        except (OSError, TimeoutError) as err:
            reason = type(err).__name__ + (f": {err}" if str(err) else "")
            _LOGGER.warning(
                "Plugin WebSocket at %s:%s is not reachable: %s",
                self._config_data[CONF_HOST],
                HCU_PLUGIN_WS_PORT,
                reason,
            )
            return reason
        if is_dual:
            await client.disconnect_plugin()
        return None

    async def async_step_plugin_websocket(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask the user to expose the Connect API WebSocket, then check again."""
        if user_input is not None:
            self._plugin_ws_retried = True
            return await self.async_step_select_oems()

        return self.async_show_form(
            step_id="plugin_websocket",
            description_placeholders={
                "hcu_ip": self._config_data[CONF_HOST],
                "port": str(HCU_PLUGIN_WS_PORT),
                "debug_info": f"`{self._plugin_ws_error}`",
            },
            errors=(
                {"base": "websocket_unreachable"} if self._plugin_ws_retried else {}
            ),
        )

    @callback
    def _abort_if_configured_with_host(self, host: str) -> None:
        """Abort if the HCU is already configured, and store its current host.

        A loaded entry reloads through its own update listener
        (async_reload_entry) when the host changes, so the flow must not
        schedule a second reload. Home Assistant logs that combination as
        deprecated. An entry that is not loaded (for example while its setup
        is retried) has no update listener, so the flow reloads it.
        """
        entry = (
            self.hass.config_entries.async_entry_for_domain_unique_id(
                DOMAIN, self.unique_id
            )
            if self.unique_id is not None
            else None
        )
        self._abort_if_unique_id_configured(
            updates={CONF_HOST: host},
            reload_on_update=entry is None or not entry.update_listeners,
        )

    def _get_context_entry(self) -> ConfigEntry:
        """Return the config entry a reauth or reconfigure flow was started for."""
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            raise UnknownEntry(self.context["entry_id"])
        return entry

    async def async_step_reauth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a reauthentication flow — skip host step, go straight to confirm."""
        self.reauth_entry = self._get_context_entry()
        entry = self.reauth_entry
        self._config_data = dict(entry.data)
        self.context["title_placeholders"] = {"host": entry.data.get(CONF_HOST, "")}
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm reauthentication for the entry's current connection mode."""
        entry = self._get_context_entry()
        host = entry.data.get(CONF_HOST, "")
        auth_type = entry.data.get(CONF_AUTH_TYPE) or AUTH_TYPE_PLUGIN
        errors: dict[str, str] = {}

        if user_input is not None:
            self._config_data = dict(entry.data)
            if auth_type == AUTH_TYPE_DUAL:
                refresh_app = user_input.get("refresh_app_token", False)
                refresh_plugin = user_input.get("refresh_plugin_token", False)
                if not refresh_app and not refresh_plugin:
                    errors["base"] = "reauth_nothing_selected"
                else:
                    self._is_dual_setup = True
                    self._keep_app_token = not refresh_app
                    self._keep_plugin_token = not refresh_plugin
                    if refresh_app:
                        return await self.async_step_reconfigure_app_auth_init()
                    return await self.async_step_reconfigure_auth()
            else:
                self._is_dual_setup = False
                self._keep_app_token = False
                self._keep_plugin_token = False
                if auth_type == AUTH_TYPE_APP:
                    return await self.async_step_reconfigure_app_auth_init()
                return await self.async_step_reconfigure_auth()

        schema: Any
        if auth_type == AUTH_TYPE_DUAL:
            schema = vol.Schema(
                {
                    vol.Required("refresh_app_token", default=True): BooleanSelector(),
                    vol.Required(
                        "refresh_plugin_token", default=True
                    ): BooleanSelector(),
                }
            )
        else:
            schema = vol.Schema({})

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            description_placeholders={
                "host": host,
                "auth_mode": _AUTH_MODE_LABELS.get(auth_type, auth_type),
            },
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration – step 1: host."""
        entry = self._get_context_entry()
        errors: dict[str, str] = {}
        current_host = entry.data.get(CONF_HOST, "")
        self.context["title_placeholders"] = {"host": current_host}

        if user_input is not None:
            self._config_data = {
                **entry.data,
                CONF_HOST: user_input[CONF_HOST],
            }
            self.context["title_placeholders"] = {"host": user_input[CONF_HOST]}
            return await self.async_step_reconfigure_auth_type_selection()

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=current_host): str,
                }
            ),
            description_placeholders={"hcu_ip": current_host},
            errors=errors,
        )

    async def async_step_reconfigure_auth(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration – step 2: activation key and token renewal."""
        errors = {}
        debug_info = ""
        host = self._config_data[CONF_HOST]

        if user_input is not None:
            activation_key = user_input["activation_key"]
            session = aiohttp_client.async_get_clientsession(self.hass)
            ssl_context = await create_unverified_ssl_context(self.hass)

            entry = self._get_context_entry()
            dev = entry.options.get(CONF_DEV, DEFAULT_DEV) if entry else DEFAULT_DEV

            # A new activation key means a brand-new plugin authorization. The
            # unique per-entry plugin ID (PLUGIN_ID + random suffix) is only
            # generated when this entry has developer mode enabled — everyone
            # else re-pairs under the plain PLUGIN_ID. Must be decided before
            # the auth token request and stay identical afterwards.
            if dev:
                self._config_data[CONF_UNIQUE_PLUGIN_ID] = (
                    f"{PLUGIN_ID}.{uuid.uuid4().hex[:6]}"
                )
            else:
                self._config_data.pop(CONF_UNIQUE_PLUGIN_ID, None)

            try:
                new_token = await self._async_get_auth_token(
                    session, host, HCU_REST_PORT, activation_key, ssl_context
                )
                new_client_id = await self._async_confirm_auth_token(
                    session, host, HCU_REST_PORT, activation_key, new_token, ssl_context
                )

                updated_data = {
                    **entry.data,
                    CONF_HOST: self._config_data[CONF_HOST],
                    CONF_PLUGIN_TOKEN: new_token,
                    CONF_PLUGIN_CLIENT_ID: new_client_id,
                    CONF_AUTH_TYPE: AUTH_TYPE_DUAL
                    if self._is_dual_setup
                    else AUTH_TYPE_PLUGIN,
                }
                if dev:
                    updated_data[CONF_UNIQUE_PLUGIN_ID] = self._config_data[
                        CONF_UNIQUE_PLUGIN_ID
                    ]
                else:
                    updated_data.pop(CONF_UNIQUE_PLUGIN_ID, None)
                if self._is_dual_setup:
                    updated_data[CONF_APP_TOKEN] = self._config_data.get(
                        CONF_APP_TOKEN, ""
                    )
                    updated_data[CONF_HCU_SGTIN] = self._config_data.get(
                        CONF_HCU_SGTIN, ""
                    )
                    updated_data[CONF_APP_CLIENT_ID] = self._config_data.get(
                        CONF_APP_CLIENT_ID, ""
                    )
                else:
                    updated_data.pop(CONF_APP_TOKEN, None)
                    updated_data.pop(CONF_APP_CLIENT_ID, None)
                    updated_data.pop(CONF_HCU_SGTIN, None)

            except aiohttp.ClientResponseError as err:
                debug_info = f"\n\n`HTTP {err.status}: {err.message}`"
                errors["base"] = "cannot_connect"
            except (TimeoutError, aiohttp.ClientError) as err:
                debug_info = f"\n\n`{type(err).__name__}: {err}`"
                errors["base"] = "cannot_connect"
            except ValueError as err:
                debug_info = f"\n\n`{err}`"
                errors["base"] = "invalid_key"
            except Exception as err:
                _LOGGER.exception("Unexpected error during reconfiguration.")
                debug_info = f"\n\n`{type(err).__name__}: {err}`"
                errors["base"] = "unknown"
            else:
                return await self._async_save_reconfigured_entry(entry, updated_data)

        return self.async_show_form(
            step_id="reconfigure_auth",
            data_schema=vol.Schema({vol.Required("activation_key"): str}),
            description_placeholders={"hcu_ip": host, "debug_info": debug_info},
            errors=errors,
        )

    async def async_step_reconfigure_auth_type_selection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: Choose the new connection mode (auth type)."""
        entry = self._get_context_entry()
        current_auth_type = entry.data.get(CONF_AUTH_TYPE, AUTH_TYPE_PLUGIN)
        if "title_placeholders" not in self.context:
            self.context["title_placeholders"] = {
                "host": self._config_data.get(CONF_HOST, entry.data.get(CONF_HOST, ""))
            }

        errors: dict[str, str] = {}

        if user_input is not None:
            new_auth_type = user_input.get("auth_type", current_auth_type)
            self._keep_tokens = user_input.get("keep_tokens", False)
            self._config_data[CONF_AUTH_TYPE] = new_auth_type
            self._is_dual_setup = new_auth_type == AUTH_TYPE_DUAL

            if not self._keep_tokens:
                # Tokens deleted — must re-auth all modes, skip token options
                self._config_data.pop(CONF_APP_TOKEN, None)
                self._config_data.pop(CONF_APP_CLIENT_ID, None)
                self._config_data.pop(CONF_HCU_SGTIN, None)
                self._config_data.pop(CONF_PLUGIN_TOKEN, None)
                self._config_data.pop(CONF_PLUGIN_CLIENT_ID, None)
                self._keep_app_token = False
                self._keep_plugin_token = False
                if new_auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL):
                    return await self.async_step_reconfigure_app_auth_init()
                return await self.async_step_reconfigure_auth()

            return await self.async_step_reconfigure_token_options()

        # Build connection status for description
        coordinator = get_entry_coordinator(entry)
        client = coordinator.client if coordinator else None

        lang = self.hass.config.language
        translations_data = await translation.async_get_translations(
            self.hass, lang, "config", {DOMAIN}
        )
        prefix = f"component.{DOMAIN}.config.step.reconfigure_auth_type_selection.data."
        t_connected = translations_data.get(f"{prefix}status_connected", "✓ Connected")
        t_not_connected = translations_data.get(
            f"{prefix}status_not_connected", "✗ Not connected"
        )
        t_not_configured = translations_data.get(
            f"{prefix}status_not_configured", "— Not configured"
        )

        has_app = current_auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL) and bool(
            entry.data.get(CONF_APP_TOKEN)
        )
        has_plugin = current_auth_type in (AUTH_TYPE_PLUGIN, AUTH_TYPE_DUAL) and bool(
            entry.data.get(CONF_PLUGIN_TOKEN)
        )

        if has_app:
            app_status = (
                t_connected
                if (client and client.is_connected and client._app_token)
                else t_not_connected
            )
        elif current_auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL):
            app_status = t_not_configured
        else:
            app_status = t_not_configured

        if has_plugin:
            plugin_status = (
                t_connected
                if (
                    client
                    and (
                        client.is_plugin_connected
                        if current_auth_type == AUTH_TYPE_DUAL
                        else client.is_connected
                    )
                )
                else t_not_connected
            )
        else:
            plugin_status = t_not_configured

        return self.async_show_form(
            step_id="reconfigure_auth_type_selection",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "auth_type", default=current_auth_type
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=AUTH_TYPE_DUAL,
                                    label="DualBridge (App + Plugin)",
                                ),
                                SelectOptionDict(value=AUTH_TYPE_APP, label="App User"),
                                SelectOptionDict(
                                    value=AUTH_TYPE_PLUGIN, label="Plugin User"
                                ),
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                    vol.Required("keep_tokens", default=False): BooleanSelector(),
                }
            ),
            description_placeholders={
                "app_status": app_status,
                "plugin_status": plugin_status,
            },
            errors=errors,
        )

    async def async_step_reconfigure_token_options(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2: Choose which tokens to refresh."""
        entry = self._get_context_entry()
        current_auth_type = entry.data.get(CONF_AUTH_TYPE, AUTH_TYPE_PLUGIN)
        new_auth_type = self._config_data.get(CONF_AUTH_TYPE, current_auth_type)

        needs_app = new_auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL)
        needs_plugin = new_auth_type in (AUTH_TYPE_PLUGIN, AUTH_TYPE_DUAL)

        errors: dict[str, str] = {}

        if user_input is not None:
            refresh_app = user_input.get("refresh_app_token", False)
            refresh_plugin = user_input.get("refresh_plugin_token", False)

            self._keep_app_token = needs_app and not refresh_app
            self._keep_plugin_token = needs_plugin and not refresh_plugin

            # Remove tokens for modes that are no longer active
            if not needs_app:
                self._config_data.pop(CONF_APP_TOKEN, None)
                self._config_data.pop(CONF_APP_CLIENT_ID, None)
                self._config_data.pop(CONF_HCU_SGTIN, None)
            if not needs_plugin:
                self._config_data.pop(CONF_PLUGIN_TOKEN, None)
                self._config_data.pop(CONF_PLUGIN_CLIENT_ID, None)

            if needs_app and refresh_app:
                return await self.async_step_reconfigure_app_auth_init()
            if needs_plugin and refresh_plugin:
                return await self.async_step_reconfigure_auth()

            # Nothing to re-auth — save immediately
            return await self._async_save_reconfigured_entry(entry, self._config_data)

        # Defaults based purely on selected auth_type
        default_refresh_app = needs_app
        default_refresh_plugin = needs_plugin

        schema: dict = {}
        if needs_app:
            schema[vol.Required("refresh_app_token", default=default_refresh_app)] = (
                BooleanSelector()
            )
        if needs_plugin:
            schema[
                vol.Required("refresh_plugin_token", default=default_refresh_plugin)
            ] = BooleanSelector()

        return self.async_show_form(
            step_id="reconfigure_token_options",
            data_schema=vol.Schema(schema),
            errors=errors,
        )

    async def async_step_reconfigure_app_auth_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start App User auth: collect optional system PIN, then send connectionRequest."""
        errors = {}
        debug_info = ""
        host = self._config_data[CONF_HOST]
        auth_port = HCU_REST_PORT

        # Resolve sgtin for pre-fill: live coordinator → stored entry → empty
        entry = self._get_context_entry()
        coordinator = get_entry_coordinator(entry)
        api_client = coordinator.client if coordinator else None
        sgtin_from_client = (
            (
                api_client.hcu_device_id
                or api_client.state.get("home", {}).get("accessPointId", "")
            )
            or ""
            if api_client
            else ""
        )
        sgtin_default = sgtin_from_client or (
            entry.data.get(CONF_HCU_SGTIN, "") if entry else ""
        )

        if user_input is not None:
            self._app_access_point_id = normalize_sgtin(user_input.get("sgtin", ""))
            if not self._app_access_point_id:
                errors["sgtin"] = "sgtin_required"
            elif not is_valid_sgtin(self._app_access_point_id):
                errors["sgtin"] = "invalid_sgtin_format"
            else:
                self._app_client_id = str(uuid.uuid4())

                # Derive CLIENTAUTH from sgtin using the same algorithm as homematicip-rest-api
                self._app_client_auth = compute_client_auth(self._app_access_point_id)
                _LOGGER.debug(
                    "App auth: sgtin='%s' client_auth_prefix=%s",
                    self._app_access_point_id,
                    self._app_client_auth[:8],
                )

                session = aiohttp_client.async_get_clientsession(self.hass)
                ssl_context = await create_unverified_ssl_context(self.hass)
                url = f"https://{host}:{auth_port}/hmip/auth/connectionRequest"
                try:
                    await self._async_connection_request(
                        session,
                        host,
                        auth_port,
                        self._app_client_id,
                        self._app_client_auth,
                        self._app_access_point_id,
                        ssl_context,
                    )
                except aiohttp.ClientResponseError as exc:
                    if exc.status == 400 and exc.message in _INVALID_SGTIN_ERROR_CODES:
                        errors["sgtin"] = "invalid_sgtin"
                    else:
                        errors["base"] = "cannot_connect"
                    debug_info = f"HTTP {exc.status} at {url}: {exc.message}"
                    _LOGGER.error("connectionRequest HTTP error: %s", debug_info)
                except (TimeoutError, aiohttp.ClientError) as exc:
                    errors["base"] = "cannot_connect"
                    debug_info = f"{type(exc).__name__}: {exc}"
                    _LOGGER.error("connectionRequest error: %s", debug_info)
                except Exception as exc:
                    _LOGGER.exception("Unexpected error during connectionRequest")
                    errors["base"] = "unknown"
                    debug_info = f"{type(exc).__name__}: {exc}"
                else:
                    return await self.async_step_reconfigure_app_auth_confirm()

        sgtin_value = (
            (self._app_access_point_id or sgtin_default)
            if user_input is not None
            else sgtin_default
        )

        return self.async_show_form(
            step_id="reconfigure_app_auth_init",
            data_schema=vol.Schema(
                {
                    vol.Required("sgtin", default=sgtin_value): str,
                }
            ),
            description_placeholders={"hcu_ip": host, "debug_info": debug_info},
            errors=errors,
        )

    async def async_step_reconfigure_app_auth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure App User auth: wait for system button press via background polling."""
        host = self._config_data[CONF_HOST]

        if self._confirm_task is None:
            session = aiohttp_client.async_get_clientsession(self.hass)
            ssl_context = await create_unverified_ssl_context(self.hass)
            self._confirm_task = self.hass.async_create_task(
                self._wait_for_button(
                    session,
                    host,
                    HCU_REST_PORT,
                    self._app_client_id,
                    self._app_client_auth,
                    self._app_access_point_id,
                    ssl_context,
                )
            )

        if not self._confirm_task.done():
            return self.async_show_progress(
                step_id="reconfigure_app_auth_confirm",
                progress_action="wait_for_button",
                progress_task=self._confirm_task,
            )

        try:
            self._confirm_task.result()
        except Exception as exc:  # noqa: BLE001 - any failure ends in the timeout step
            _LOGGER.error(
                "System button confirmation failed during reconfigure: %s", exc
            )
            self._confirm_task = None
            return self.async_show_progress_done(
                next_step_id="reconfigure_button_timeout"
            )

        self._confirm_task = None
        self._config_data[CONF_APP_TOKEN] = self._app_new_token
        self._config_data[CONF_HCU_SGTIN] = self._app_access_point_id
        self._config_data[CONF_APP_CLIENT_ID] = self._app_new_client_id

        if self._is_dual_setup and not self._keep_plugin_token:
            return self.async_show_progress_done(next_step_id="reconfigure_auth")

        return self.async_show_progress_done(
            next_step_id="reconfigure_app_auth_finalize"
        )

    async def async_step_reconfigure_app_auth_finalize(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Save updated App User token and close the reconfigure flow."""
        entry = self._get_context_entry()
        updated_data = {
            k: v
            for k, v in entry.data.items()
            if k not in (CONF_PLUGIN_TOKEN, CONF_PLUGIN_CLIENT_ID)
        }
        updated_data.update(
            {
                CONF_HOST: self._config_data[CONF_HOST],
                CONF_APP_TOKEN: self._app_new_token,
                CONF_AUTH_TYPE: AUTH_TYPE_DUAL
                if self._is_dual_setup
                else AUTH_TYPE_APP,
                CONF_HCU_SGTIN: self._app_access_point_id,
                CONF_APP_CLIENT_ID: self._app_new_client_id,
            }
        )
        if self._is_dual_setup and self._keep_plugin_token:
            updated_data[CONF_PLUGIN_TOKEN] = entry.data.get(CONF_PLUGIN_TOKEN, "")
            updated_data[CONF_PLUGIN_CLIENT_ID] = entry.data.get(
                CONF_PLUGIN_CLIENT_ID, ""
            )
        return await self._async_save_reconfigured_entry(entry, updated_data)

    async def async_step_reconfigure_button_timeout(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Abort the reconfigure flow when the system button was not pressed in time."""
        return self.async_abort(reason="button_timeout")

    @staticmethod
    def _known_hcu_ids(entry: ConfigEntry) -> set[str]:
        """Return all known upper-cased HCU IDs for an existing config entry."""
        known_ids: set[str] = set()
        if entry.unique_id:
            norm_uid = normalize_sgtin(entry.unique_id)
            if is_valid_sgtin(norm_uid):
                known_ids.add(norm_uid)
        coordinator = get_entry_coordinator(entry)
        if coordinator and coordinator.client and coordinator.client.hcu_device_id:
            known_ids.add(coordinator.client.hcu_device_id.upper())
        if raw_sgtin := entry.data.get(CONF_HCU_SGTIN):
            norm_sgtin = normalize_sgtin(raw_sgtin)
            if is_valid_sgtin(norm_sgtin):
                known_ids.add(norm_sgtin)
        return known_ids

    async def _async_read_hcu_id(self, data: dict[str, Any]) -> str | None:
        """Connect to the configured host and read its primary HCU device ID."""
        auth_type = data.get(CONF_AUTH_TYPE, "")
        plugin_id = data.get(CONF_UNIQUE_PLUGIN_ID) or PLUGIN_ID
        session = aiohttp_client.async_get_clientsession(self.hass)
        client = HcuApiClient(
            self.hass,
            data[CONF_HOST],
            data.get(CONF_PLUGIN_TOKEN, ""),
            session,
            client_id=data.get(CONF_PLUGIN_CLIENT_ID, ""),
            auth_type=auth_type,
            access_point_id=data.get(CONF_HCU_SGTIN, ""),
            app_token=data.get(CONF_APP_TOKEN, ""),
            plugin_id=plugin_id,
            respond_to_plugin_requests=False,
        )
        hcu_id: str | None = None
        try:
            async with asyncio.timeout(_HCU_VERIFY_TIMEOUT):
                if auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL):
                    await client.get_system_state()
                else:
                    async with asyncio.timeout(WEBSOCKET_CONNECT_TIMEOUT):
                        await client.connect()
                    listener_task = self.hass.async_create_task(client.listen())
                    try:
                        await client.get_system_state()
                    finally:
                        try:
                            if client.is_connected:
                                await client.disconnect()
                        finally:
                            listener_task.cancel()
            hcu_id = client.hcu_device_id or None
        except (TimeoutError, HcuApiError, OSError, aiohttp.ClientError) as err:
            _LOGGER.debug(
                "Could not read HCU identity from %s: %s", data[CONF_HOST], err
            )
        return hcu_id

    async def _async_save_reconfigured_entry(
        self, entry: ConfigEntry, data: dict[str, Any]
    ) -> ConfigFlowResult:
        """Save the entry unless the new host belongs to a different HCU."""
        new_host = data.get(CONF_HOST, "")
        old_host = entry.data.get(CONF_HOST, "")
        if new_host != old_host:
            known_ids = self._known_hcu_ids(entry)
            if known_ids:
                new_hcu_id = await self._async_read_hcu_id(data)
                if not new_hcu_id:
                    _LOGGER.warning(
                        "Reconfigure aborted: could not verify HCU identity at %s",
                        new_host,
                    )
                    return self.async_abort(reason="cannot_verify_hcu")
                if new_hcu_id.upper() not in known_ids:
                    _LOGGER.warning(
                        "Reconfigure aborted: HCU at %s (%s) does not match configured HCU",
                        new_host,
                        new_hcu_id,
                    )
                    return self.async_abort(reason="different_hcu")

        if self.source == SOURCE_REAUTH:
            if entry.update_listeners:
                return self.async_update_and_abort(
                    entry, data=data, reason="reauth_successful"
                )
            return self.async_update_reload_and_abort(
                entry, data=data, reason="reauth_successful"
            )

        self._update_entry_and_reload_if_needed(entry, data)
        return self.async_abort(reason="reconfigure_successful")

    def _update_entry_and_reload_if_needed(
        self, entry: ConfigEntry, data: dict
    ) -> None:
        """Update config entry and force reload when the entry is not currently loaded."""
        self.hass.config_entries.async_update_entry(entry, data=data)
        if entry.state is not ConfigEntryState.LOADED:
            self.hass.async_create_task(
                self.hass.config_entries.async_reload(entry.entry_id)
            )

    def _get_device_name(self, with_timestamp: bool = False) -> str:
        """Build a device name based on dev mode: location_name in dev, else 'Home Assistant'."""
        entry = getattr(self, "config_entry", None) or getattr(
            self, "reauth_entry", None
        )
        if entry is None and (entry_id := self.context.get("entry_id")):
            entry = self.hass.config_entries.async_get_entry(entry_id)
        dev = entry.options.get(CONF_DEV, DEFAULT_DEV) if entry else DEFAULT_DEV
        name = (
            (self.hass.config.location_name or "Home Assistant")
            if dev
            else "Home Assistant"
        )
        if with_timestamp:
            timestamp = datetime.now().strftime("%d.%m.%Y %H:%M")
            return f"{name} - {timestamp}"
        return name

    async def _wait_for_button(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        client_id: str,
        client_auth: str,
        access_point_id: str,
        ssl_context,
        timeout: int = 60,  # noqa: ASYNC109 - number of seconds to poll, not an asyncio timeout
        interval: int = 2,
    ) -> None:
        """Poll isRequestAcknowledged, then fetch and store the App User token."""
        for _ in range(timeout // interval):
            if await self._async_is_request_acknowledged(
                session,
                host,
                port,
                client_id,
                client_auth,
                access_point_id,
                ssl_context,
            ):
                new_token = await self._async_request_app_auth_token(
                    session,
                    host,
                    port,
                    client_id,
                    client_auth,
                    access_point_id,
                    ssl_context,
                )
                new_client_id = await self._async_confirm_app_auth_token(
                    session,
                    host,
                    port,
                    client_id,
                    client_auth,
                    new_token,
                    access_point_id,
                    ssl_context,
                )
                self._app_new_token = new_token
                self._app_new_client_id = new_client_id
                return
            await asyncio.sleep(interval)
        raise TimeoutError(
            f"System button on HCU at {host} was not pressed within {timeout} seconds."
        )

    async def _async_connection_request(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        client_id: str,
        client_auth: str,
        access_point_id: str,
        ssl_context,
        system_pin: str = "",
    ) -> None:
        """Send connectionRequest to start App User auth flow."""
        url = f"https://{host}:{port}/hmip/auth/connectionRequest"
        headers: dict[str, str] = {
            "VERSION": "12",
            "CLIENTAUTH": client_auth,
            "ACCESSPOINT-ID": access_point_id,
        }
        if system_pin:
            headers["PIN"] = system_pin
        body: dict[str, str] = {
            "deviceId": client_id,
            "deviceName": self._get_device_name(),
            "sgtin": access_point_id,
        }
        _LOGGER.debug(
            "connectionRequest → %s | headers=%s | body=%s", url, list(headers), body
        )
        async with session.post(
            url, headers=headers, json=body, ssl=ssl_context
        ) as response:
            if not response.ok:
                text = await response.text()
                _LOGGER.error(
                    "connectionRequest failed: HTTP %s – %s", response.status, text
                )
                if error_code := extract_hcu_error_code(text):
                    raise aiohttp.ClientResponseError(
                        response.request_info,
                        response.history,
                        status=response.status,
                        message=error_code,
                        headers=response.headers,
                    )
            response.raise_for_status()

    async def _async_is_request_acknowledged(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        client_id: str,
        client_auth: str,
        access_point_id: str,
        ssl_context,
    ) -> bool:
        """Check if the system button on the HCU has been pressed."""
        url = f"https://{host}:{port}/hmip/auth/isRequestAcknowledged"
        headers: dict[str, str] = {
            "VERSION": "12",
            "CLIENTAUTH": client_auth,
            "ACCESSPOINT-ID": access_point_id,
        }
        body: dict[str, str] = {"deviceId": client_id, "accessPointId": access_point_id}
        async with session.post(
            url, headers=headers, json=body, ssl=ssl_context
        ) as response:
            _LOGGER.debug("isRequestAcknowledged: HTTP %s", response.status)
            return response.status == 200

    async def _async_request_app_auth_token(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        client_id: str,
        client_auth: str,
        access_point_id: str,
        ssl_context,
    ) -> str:
        """Request auth token in App User flow."""
        url = f"https://{host}:{port}/hmip/auth/requestAuthToken"
        headers: dict[str, str] = {
            "VERSION": "12",
            "CLIENTAUTH": client_auth,
            "ACCESSPOINT-ID": access_point_id,
        }
        body: dict[str, str] = {"deviceId": client_id}
        async with session.post(
            url, headers=headers, json=body, ssl=ssl_context
        ) as response:
            if not response.ok:
                text = await response.text()
                _LOGGER.error(
                    "requestAuthToken failed: HTTP %s – %s", response.status, text
                )
            response.raise_for_status()
            data = await response.json()
            if not (token := data.get("authToken")):
                raise ValueError("No authToken in HCU response")
            return token

    async def _async_confirm_app_auth_token(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        client_id: str,
        client_auth: str,
        token: str,
        access_point_id: str,
        ssl_context,
    ) -> str:
        """Confirm auth token in App User flow."""
        url = f"https://{host}:{port}/hmip/auth/confirmAuthToken"
        headers: dict[str, str] = {
            "VERSION": "12",
            "CLIENTAUTH": client_auth,
            "ACCESSPOINT-ID": access_point_id,
        }
        body: dict[str, str] = {"deviceId": client_id, "authToken": token}
        async with session.post(
            url, headers=headers, json=body, ssl=ssl_context
        ) as response:
            if not response.ok:
                text = await response.text()
                _LOGGER.error(
                    "confirmAuthToken failed: HTTP %s – %s", response.status, text
                )
            response.raise_for_status()
            data = await response.json()
            if not (cid := data.get("clientId")):
                raise ValueError("HCU did not confirm the authToken.")
            return cid

    async def _async_get_auth_token(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        key: str,
        ssl_context,
    ) -> str:
        """Request a new auth token from the HCU."""
        url = f"https://{host}:{port}/hmip/auth/requestConnectApiAuthToken"
        headers = {"VERSION": "12"}
        device_name = self._get_device_name(with_timestamp=True)
        body = {
            "activationKey": key,
            "pluginId": self._config_data.get(CONF_UNIQUE_PLUGIN_ID) or PLUGIN_ID,
            "friendlyName": {"de": device_name, "en": device_name},
        }

        _LOGGER.debug("requestConnectApiAuthToken → %s", url)
        async with session.post(
            url, headers=headers, json=body, ssl=ssl_context
        ) as response:
            _LOGGER.debug("requestConnectApiAuthToken ← HTTP %s", response.status)
            if not response.ok:
                text = await response.text()
                _LOGGER.error(
                    "requestConnectApiAuthToken failed: HTTP %s – %s",
                    response.status,
                    text[:300],
                )
            response.raise_for_status()
            data = await response.json()
            if not (token := data.get("authToken")):
                raise ValueError("No authToken in HCU response")
            return token

    async def _async_confirm_auth_token(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int,
        key: str,
        token: str,
        ssl_context,
    ) -> str:
        """Confirm the new auth token with the HCU."""
        url = f"https://{host}:{port}/hmip/auth/confirmConnectApiAuthToken"
        headers = {"VERSION": "12"}
        body = {"activationKey": key, "authToken": token}

        _LOGGER.debug("confirmConnectApiAuthToken → %s", url)
        async with session.post(
            url, headers=headers, json=body, ssl=ssl_context
        ) as response:
            _LOGGER.debug("confirmConnectApiAuthToken ← HTTP %s", response.status)
            if not response.ok:
                text = await response.text()
                _LOGGER.error(
                    "confirmConnectApiAuthToken failed: HTTP %s – %s",
                    response.status,
                    text[:300],
                )
            response.raise_for_status()
            data = await response.json()
            if not (client_id := data.get("clientId")):
                raise ValueError("HCU did not confirm the authToken.")
            return client_id


class HcuOptionsFlowHandler(OptionsFlow):
    """Handle an options flow for the HCU integration."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options for the integration."""
        dev = self.config_entry.options.get(CONF_DEV, DEFAULT_DEV)
        menu_options = [
            "connection_status",
            "global_settings",
            "vacation",
            "alarm_code",
            "ha_devices",
        ]
        if dev:
            menu_options.insert(2, "developer_settings")
        return self.async_show_menu(step_id="init", menu_options=menu_options)

    async def async_step_connection_status(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show current connection status (read-only)."""
        if user_input is not None:
            return self.async_create_entry(
                title="", data=dict(self.config_entry.options)
            )

        coordinator = get_entry_coordinator(self.config_entry)
        client = coordinator.client if coordinator else None
        auth_type = self.config_entry.data.get(CONF_AUTH_TYPE, AUTH_TYPE_PLUGIN)

        # Load labels from translations
        lang = self.hass.config.language
        translations_data = await translation.async_get_translations(
            self.hass, lang, "options", {DOMAIN}
        )
        prefix = f"component.{DOMAIN}.options.step.connection_status.data."
        t_connected = translations_data.get(f"{prefix}status_connected", "✓ Connected")
        t_not_connected = translations_data.get(
            f"{prefix}status_not_connected", "✗ Not connected"
        )
        t_not_configured = translations_data.get(
            f"{prefix}status_not_configured", "— not configured"
        )
        t_mode_app = translations_data.get(f"{prefix}mode_app", "App User")
        t_mode_plugin = translations_data.get(f"{prefix}mode_plugin", "Plugin User")
        t_mode_dual = translations_data.get(
            f"{prefix}mode_dual", "DualBridge (App + Plugin)"
        )

        mode_labels = {
            AUTH_TYPE_APP: t_mode_app,
            AUTH_TYPE_PLUGIN: t_mode_plugin,
            AUTH_TYPE_DUAL: t_mode_dual,
        }
        auth_type_label = mode_labels.get(auth_type, auth_type)

        has_app_token = bool(self.config_entry.data.get(CONF_APP_TOKEN))
        has_plugin_token = bool(self.config_entry.data.get(CONF_PLUGIN_TOKEN))

        if auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL) and has_app_token:
            app_status = (
                t_connected
                if (client and client.is_connected and client._app_token)
                else t_not_connected
            )
        elif auth_type in (AUTH_TYPE_APP, AUTH_TYPE_DUAL):
            app_status = t_not_configured
        else:
            app_status = t_not_configured

        if auth_type == AUTH_TYPE_DUAL and has_plugin_token:
            plugin_status = (
                t_connected
                if (client and client.is_plugin_connected)
                else t_not_connected
            )
        elif auth_type == AUTH_TYPE_PLUGIN and has_plugin_token:
            plugin_status = (
                t_connected if (client and client.is_connected) else t_not_connected
            )
        elif auth_type in (AUTH_TYPE_PLUGIN, AUTH_TYPE_DUAL):
            plugin_status = t_not_configured
        else:
            plugin_status = t_not_configured

        return self.async_show_form(
            step_id="connection_status",
            data_schema=vol.Schema({}),
            description_placeholders={
                "auth_type_label": auth_type_label,
                "app_status": app_status,
                "plugin_status": plugin_status,
            },
        )

    async def async_step_global_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the global settings (comfort temp and OEM toggles)."""
        coordinator: HcuCoordinator | None = get_entry_coordinator(self.config_entry)
        client: HcuApiClient | None = coordinator.client if coordinator else None

        third_party_oems = get_third_party_oems(client)
        third_party_oems_list = sorted(third_party_oems)
        groups = get_groups(client)
        groups_list = sorted(groups)

        if user_input is not None:
            disabled_oems = user_input.get(CONF_DISABLED_OEMS, [])
            disabled_groups = user_input.get(CONF_DISABLED_GROUPS, [])

            await self._handle_device_removal(disabled_oems)

            # Clean up old boolean keys if present to avoid clutter
            new_options = {**self.config_entry.options}
            # Remove old keys
            keys_to_remove = [k for k in new_options if k.startswith("import_")]
            for k in keys_to_remove:
                new_options.pop(k)

            # Update new values
            new_options[CONF_DISABLE_UNCONFIGURED_CHANNELS] = user_input[
                CONF_DISABLE_UNCONFIGURED_CHANNELS
            ]
            new_options[CONF_AUTO_RELOAD_ON_DEVICE_CHANGE] = user_input[
                CONF_AUTO_RELOAD_ON_DEVICE_CHANGE
            ]
            new_options[CONF_COMFORT_TEMPERATURE] = user_input[CONF_COMFORT_TEMPERATURE]
            new_options[CONF_DISABLED_OEMS] = disabled_oems
            new_options[CONF_DISABLED_GROUPS] = disabled_groups

            return self.async_create_entry(title="", data=new_options)

        # Determine currently enabled OEMs (for pre-selection)
        # Check for new list format first
        disabled_oems = set(self.config_entry.options.get(CONF_DISABLED_OEMS, []))
        selected_disabled_groups = set(
            self.config_entry.options.get(CONF_DISABLED_GROUPS, [])
        )

        # Backward compatibility: Check old boolean keys if new list not found (or empty? no, empty is valid)
        # If "disabled_oems" key is missing entirely, check legacy keys.
        if CONF_DISABLED_OEMS not in self.config_entry.options:
            for oem in third_party_oems:
                option_key = f"import_{quote(oem)}"
                # Migration logic: Check for old keys
                # Format 1 (Round <9): lowercase with underscores
                old_key_v1 = f"import_{oem.lower().replace(' ', '_')}"
                # Format 2 (Round 9-12): original case with underscores (lossy)
                old_key_v2 = f"import_{oem.replace(' ', '_')}"

                is_enabled = self.config_entry.options.get(option_key, True)

                # Check for migration if the new key is missing
                if option_key not in self.config_entry.options:
                    if old_key_v2 in self.config_entry.options:
                        is_enabled = self.config_entry.options[old_key_v2]
                    elif old_key_v1 in self.config_entry.options:
                        is_enabled = self.config_entry.options[old_key_v1]

                if not is_enabled:
                    disabled_oems.add(oem)

        default_disabled_oems = [
            oem for oem in third_party_oems_list if oem in disabled_oems
        ]
        default_disabled_groups = [
            g for g in groups_list if g in selected_disabled_groups
        ]

        schema: dict[Any, Any] = {
            vol.Required(
                CONF_DISABLE_UNCONFIGURED_CHANNELS,
                default=self.config_entry.options.get(
                    CONF_DISABLE_UNCONFIGURED_CHANNELS,
                    DEFAULT_DISABLE_UNCONFIGURED_CHANNELS,
                ),
            ): BooleanSelector(),
            vol.Required(
                CONF_AUTO_RELOAD_ON_DEVICE_CHANGE,
                default=self.config_entry.options.get(
                    CONF_AUTO_RELOAD_ON_DEVICE_CHANGE,
                    DEFAULT_AUTO_RELOAD_ON_DEVICE_CHANGE,
                ),
            ): BooleanSelector(),
            vol.Optional(
                CONF_COMFORT_TEMPERATURE,
                default=self.config_entry.options.get(
                    CONF_COMFORT_TEMPERATURE, DEFAULT_COMFORT_TEMPERATURE
                ),
            ): vol.Coerce(float),
            **(
                {
                    vol.Optional(
                        CONF_DISABLED_OEMS,
                        default=default_disabled_oems,
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=third_party_oems_list,
                            multiple=True,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
                if third_party_oems_list
                else {}
            ),
            vol.Optional(
                CONF_DISABLED_GROUPS,
                default=default_disabled_groups,
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    multiple=True,
                    sort=False,
                    options=groups_list,
                )
            ),
        }

        return self.async_show_form(
            step_id="global_settings", data_schema=vol.Schema(schema)
        )

    async def async_step_vacation(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle activating vacation mode."""
        errors: dict[str, str] = {}

        coordinator: HcuCoordinator | None = get_entry_coordinator(self.config_entry)
        client: HcuApiClient | None = coordinator.client if coordinator else None

        if not client:
            _LOGGER.error("HCU client not available")
            return self.async_abort(reason="internal_error")

        if user_input is not None:
            try:
                end_time_str = user_input[ATTR_END_TIME]
                end_time_dt = datetime.fromisoformat(end_time_str)
                ha_tz = dt_util.get_time_zone(self.hass.config.time_zone)
                local_end_time = end_time_dt.astimezone(ha_tz)
                formatted_end_time = local_end_time.strftime("%Y_%m_%d %H:%M")
                temperature = user_input[ATTR_TEMPERATURE]

                await client.async_activate_vacation(
                    temperature=temperature, end_time=formatted_end_time
                )

                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )

            except HcuApiError as err:
                _LOGGER.error("Failed to activate vacation mode: %s", err)
                errors["base"] = "api_error"
            except ConnectionError:
                errors["base"] = "cannot_connect"
            except (ValueError, TypeError) as err:
                _LOGGER.error("Invalid date/time format or temperature: %s", err)
                errors["base"] = "invalid_data"
            except Exception:
                _LOGGER.exception("Unexpected error activating vacation mode")
                errors["base"] = "unknown"

        default_end_time = datetime.now() + timedelta(days=7)
        default_temp = self.config_entry.options.get(
            CONF_COMFORT_TEMPERATURE, DEFAULT_COMFORT_TEMPERATURE
        )

        return self.async_show_form(
            step_id="vacation",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        ATTR_TEMPERATURE,
                        default=default_temp,
                    ): vol.All(vol.Coerce(float), vol.Range(min=5.0, max=30.0)),
                    vol.Required(
                        ATTR_END_TIME,
                        default=default_end_time.strftime("%Y-%m-%d %H:%M"),
                    ): selector.DateTimeSelector(),
                }
            ),
            errors=errors,
        )

    # --- HA Entity Bridge (ha_devices) ---

    async def async_step_ha_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show HA device bridge management menu."""
        ha_devices = self.config_entry.options.get(CONF_HA_DEVICES, [])
        menu_options = ["ha_devices_add"]
        if ha_devices:
            menu_options += ["ha_devices_edit", "ha_devices_remove"]
        return self.async_show_menu(step_id="ha_devices", menu_options=menu_options)

    async def async_step_ha_devices_add(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a new HA entity device mapping (two-phase: select type then configure)."""
        # Phase 1 result: user selected a device type
        if user_input is not None and "device_type" in user_input:
            self._adding_device_type: str | None = user_input["device_type"]
            user_input = None  # re-enter to show the configuration form

        device_type = getattr(self, "_adding_device_type", None)

        if not device_type:
            # Phase 1: ask which kind of device to add
            return self.async_show_form(
                step_id="ha_devices_add",
                data_schema=vol.Schema(
                    {
                        vol.Required("device_type"): SelectSelector(
                            SelectSelectorConfig(
                                options=await self._device_type_options(),
                                mode=SelectSelectorMode.LIST,
                            )
                        )
                    }
                ),
            )

        if user_input is not None:
            # Phase 2 result: save the new device
            ha_devices = list(self.config_entry.options.get(CONF_HA_DEVICES, []))
            ha_devices.append(
                self._extract_device_from_input(user_input, device_type=device_type)
            )
            self._adding_device_type = None
            return self._save_ha_devices(ha_devices)

        # Phase 2: show configuration form limited to the chosen type's features
        spec = HA_DEVICE_TYPE_FEATURES[device_type]
        return self.async_show_form(
            step_id="ha_devices_add",
            data_schema=self._device_form_schema(
                required_keys=spec["required"], optional_keys=spec["optional"]
            ),
        )

    async def _device_type_options(self) -> list[SelectOptionDict]:
        """Build the translated {value, label} list for the device-type selector."""
        lang = self.hass.config.language
        translations_data = await translation.async_get_translations(
            self.hass, lang, "options", {DOMAIN}
        )
        prefix = (
            f"component.{DOMAIN}.options.step.ha_devices_add.data.device_type_option_"
        )
        return [
            SelectOptionDict(
                value=device_type,
                label=translations_data.get(f"{prefix}{device_type}", device_type),
            )
            for device_type in HA_DEVICE_TYPE_FEATURES
        ]

    async def async_step_ha_devices_edit(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit an existing HA entity device mapping (two-phase: select then edit)."""
        ha_devices = self.config_entry.options.get(CONF_HA_DEVICES, [])
        if not ha_devices:
            return await self.async_step_ha_devices()

        # Phase 1 result: user selected a device from the dropdown
        if user_input is not None and "device_id" in user_input:
            self._editing_device_id: str | None = user_input["device_id"]
            user_input = None  # re-enter to show edit form

        editing_id = getattr(self, "_editing_device_id", None)

        if not editing_id:
            # Phase 1: show device selection
            options: list[SelectOptionDict] = [
                {"value": d["id"], "label": d.get("name", d["id"])} for d in ha_devices
            ]
            return self.async_show_form(
                step_id="ha_devices_edit",
                data_schema=vol.Schema(
                    {
                        vol.Required("device_id"): SelectSelector(
                            SelectSelectorConfig(
                                options=options, mode=SelectSelectorMode.LIST
                            )
                        )
                    }
                ),
            )

        device = next((d for d in ha_devices if d["id"] == editing_id), None)
        if device is None:
            # The selected device was removed meanwhile; show the selection again.
            self._editing_device_id = None
            return await self.async_step_ha_devices_edit()

        # Devices saved before the explicit "type" field existed fall back to
        # best-effort inference from their configured features.
        device_type = device.get("type") or determine_ha_device_type(
            device.get("features", {})
        )
        spec = HA_DEVICE_TYPE_FEATURES[device_type]

        if user_input is not None:
            # Phase 2 result: save updated device
            updated = self._extract_device_from_input(
                user_input, device_id=editing_id, device_type=device_type
            )
            new_devices = [updated if d["id"] == editing_id else d for d in ha_devices]
            self._editing_device_id = None
            return self._save_ha_devices(new_devices)

        # Phase 2: show edit form pre-populated with existing values, limited
        # to the features relevant for the device's type
        return self.async_show_form(
            step_id="ha_devices_edit",
            data_schema=self._device_form_schema(
                existing=device,
                required_keys=spec["required"],
                optional_keys=spec["optional"],
            ),
        )

    async def async_step_ha_devices_remove(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one or more HA entity device mappings."""
        ha_devices = self.config_entry.options.get(CONF_HA_DEVICES, [])
        if not ha_devices:
            return await self.async_step_ha_devices()

        if user_input is not None:
            remove_ids = set(user_input.get("device_ids", []))
            new_devices = [d for d in ha_devices if d["id"] not in remove_ids]
            return self._save_ha_devices(new_devices)

        options: list[SelectOptionDict] = [
            {"value": d["id"], "label": d.get("name", d["id"])} for d in ha_devices
        ]
        return self.async_show_form(
            step_id="ha_devices_remove",
            data_schema=vol.Schema(
                {
                    vol.Required("device_ids"): SelectSelector(
                        SelectSelectorConfig(
                            options=options,
                            mode=SelectSelectorMode.LIST,
                            multiple=True,
                        )
                    )
                }
            ),
        )

    def _device_form_schema(
        self,
        existing: dict | None = None,
        required_keys: list[str] | None = None,
        optional_keys: list[str] | None = None,
    ) -> vol.Schema:
        """Build the voluptuous schema for the add/edit device form.

        `required_keys`/`optional_keys` limit the shown entity selectors to
        those relevant for the chosen/detected device type. Maintenance
        (low_bat, sabotage, unreach) is always offered as optional. Entities
        belonging to this HCU integration's own config entry are excluded
        to avoid bridging a device back into itself.
        """
        features = (existing or {}).get("features", {})
        exclude_entities = self._excluded_entity_ids()

        def current_value(feature_key: str) -> str | None:
            # Fall back to the legacy key(s) this one replaced (e.g.
            # "contact_sensor" used to be "door" or "window") so a device
            # saved under an old key still shows its entity here instead of
            # appearing empty/unconfigured. First match wins.
            if val := features.get(feature_key):
                return val
            for legacy_key in LEGACY_FEATURE_FALLBACK.get(feature_key, ()):
                if val := features.get(legacy_key):
                    return val
            return None

        schema_dict: dict = {
            vol.Required(
                "name", default=(existing or {}).get("name", "")
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
        }
        for feature_key in required_keys or []:
            current = current_value(feature_key)
            req_key = (
                vol.Required(feature_key, default=current)
                if current
                else vol.Required(feature_key)
            )
            schema_dict[req_key] = selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=HA_FEATURE_DOMAINS[feature_key],
                    exclude_entities=exclude_entities,
                )
            )
        for feature_key in list(optional_keys or []) + list(
            HA_MAINTENANCE_FEATURE_KEYS
        ):
            current = current_value(feature_key)
            # Use "suggested_value" (pre-fills the form) rather than "default"
            # for optional fields: a plain default is also applied on *validation*
            # when the field is submitted empty, silently restoring the old value
            # instead of letting the user actually clear/remove it.
            opt_key = (
                vol.Optional(feature_key, description={"suggested_value": current})
                if current
                else vol.Optional(feature_key)
            )
            schema_dict[opt_key] = selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=HA_FEATURE_DOMAINS[feature_key],
                    exclude_entities=exclude_entities,
                )
            )
        return vol.Schema(schema_dict)

    def _excluded_entity_ids(self) -> list[str]:
        """Entity IDs belonging to this HCU integration's own config entry, to hide in the pickers."""
        registry = er.async_get(self.hass)
        return [
            entry.entity_id
            for entry in registry.entities.values()
            if entry.config_entry_id == self.config_entry.entry_id
        ]

    def _extract_device_from_input(
        self,
        user_input: dict,
        device_id: str | None = None,
        device_type: str | None = None,
    ) -> dict:
        """Build a device dict from validated form input."""
        features = {
            key: val for key in HA_FEATURE_DOMAINS if (val := user_input.get(key))
        }
        return {
            "id": device_id or str(uuid.uuid4()),
            "name": user_input["name"],
            "type": device_type,
            "features": features,
        }

    def _save_ha_devices(self, ha_devices: list) -> ConfigFlowResult:
        """Persist updated ha_devices list and close the options flow."""
        return self.async_create_entry(
            title="",
            data={**self.config_entry.options, CONF_HA_DEVICES: ha_devices},
        )

    async def _handle_device_removal(self, disabled_oems: list[str] | set[str]) -> None:
        """Remove devices from the registry for OEMs that have been disabled."""
        if not disabled_oems:
            return

        device_registry = dr.async_get(self.hass)

        # Get the HCU client to check actual device data
        # The registry might have stale manufacturer info (e.g. "eQ-3" for Hue devices)
        coordinator: HcuCoordinator | None = get_entry_coordinator(self.config_entry)
        client: HcuApiClient | None = coordinator.client if coordinator else None

        if not client:
            _LOGGER.warning(
                "Cannot check device details for removal: HCU client not available"
            )
            return

        disabled_oems_set = set(disabled_oems)

        all_devices = dr.async_entries_for_config_entry(
            device_registry, self.config_entry.entry_id
        )

        for device in all_devices:
            # Resolve the real manufacturer using live data from the HCU
            # Device registry identifiers are tuples like (DOMAIN, device_id)
            device_id = next((x[1] for x in device.identifiers if x[0] == DOMAIN), None)

            manufacturer_to_check = None
            device_data = client.get_device_by_address(device_id) if device_id else None

            if device_data:
                manufacturer_to_check = get_device_manufacturer(device_data)
            else:
                # Fallback for devices not in current state (maybe disconnected?)
                # OR if device_id was not found in identifiers.
                # The registry manufacturer might be stale ("eQ-3" for a Hue device)
                # if registered with an older version.
                # As a secondary fallback, check the model name from the registry.
                if device.model and HUE_MODEL_TOKEN in device.model:
                    manufacturer_to_check = MANUFACTURER_HUE
                else:
                    manufacturer_to_check = device.manufacturer

            if manufacturer_to_check and manufacturer_to_check in disabled_oems_set:
                _LOGGER.info(
                    "Removing device %s (%s) as its manufacturer (%s) has been disabled via options.",
                    device.name,
                    device.id,
                    manufacturer_to_check,
                )
                device_registry.async_remove_device(device.id)

    async def async_step_alarm_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set, change or remove the code the alarm panel asks for.

        Only a salted hash of the code is stored. An empty code field keeps
        the current code, so the arm setting can change on its own.
        """
        errors: dict[str, str] = {}
        options = self.config_entry.options
        has_code = bool(options.get(CONF_ALARM_CODE_HASH))

        if user_input is not None:
            code = (user_input.get(CONF_ALARM_CODE) or "").strip()
            confirm = (user_input.get(CONF_ALARM_CODE_CONFIRM) or "").strip()
            remove = bool(user_input.get(CONF_ALARM_CODE_REMOVE, False))
            new_hash: str | None = None

            if remove:
                pass
            elif code or confirm:
                if not is_valid_alarm_code(code):
                    errors[CONF_ALARM_CODE] = "alarm_code_invalid_format"
                elif code != confirm:
                    errors[CONF_ALARM_CODE_CONFIRM] = "alarm_code_mismatch"
                else:
                    new_hash = await self.hass.async_add_executor_job(
                        hash_alarm_code, code
                    )
            elif not has_code:
                errors[CONF_ALARM_CODE] = "alarm_code_required"

            if not errors:
                # Copy the options only now, after hashing: other options (a
                # door lock PIN text entity) may have changed in the meantime.
                new_options = {**self.config_entry.options}
                if remove:
                    new_options.pop(CONF_ALARM_CODE_HASH, None)
                    new_options.pop(CONF_ALARM_CODE_ARM_REQUIRED, None)
                else:
                    new_options[CONF_ALARM_CODE_ARM_REQUIRED] = bool(
                        user_input.get(CONF_ALARM_CODE_ARM_REQUIRED, False)
                    )
                    if new_hash is not None:
                        new_options[CONF_ALARM_CODE_HASH] = new_hash
                return self.async_create_entry(title="", data=new_options)

        schema: dict[Any, Any] = {
            vol.Optional(CONF_ALARM_CODE): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Optional(CONF_ALARM_CODE_CONFIRM): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
            vol.Required(
                CONF_ALARM_CODE_ARM_REQUIRED,
                default=options.get(CONF_ALARM_CODE_ARM_REQUIRED, False),
            ): BooleanSelector(),
        }
        if has_code:
            schema[vol.Required(CONF_ALARM_CODE_REMOVE, default=False)] = (
                BooleanSelector()
            )

        return self.async_show_form(
            step_id="alarm_code",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders={
                "code_status": "✓" if has_code else "✗",
            },
        )

    async def async_step_developer_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage developer settings (advanced debugging and attributes)."""
        if user_input is not None:
            new_options = {**self.config_entry.options}
            new_options[CONF_ADVANCED_DEBUGGING] = user_input[CONF_ADVANCED_DEBUGGING]
            new_options[CONF_ADVANCED_ATTRIBUTES] = user_input[CONF_ADVANCED_ATTRIBUTES]
            return self.async_create_entry(title="", data=new_options)

        schema = {
            vol.Required(
                CONF_ADVANCED_DEBUGGING,
                default=self.config_entry.options.get(
                    CONF_ADVANCED_DEBUGGING, DEFAULT_ADVANCED_DEBUGGING
                ),
            ): BooleanSelector(),
            vol.Required(
                CONF_ADVANCED_ATTRIBUTES,
                default=self.config_entry.options.get(
                    CONF_ADVANCED_ATTRIBUTES, DEFAULT_ADVANCED_ATTRIBUTES
                ),
            ): BooleanSelector(),
        }

        return self.async_show_form(
            step_id="developer_settings", data_schema=vol.Schema(schema)
        )
