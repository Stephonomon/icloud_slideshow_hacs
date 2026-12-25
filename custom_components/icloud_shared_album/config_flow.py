"""Config flow for iCloud Shared Album integration."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import ICloudSharedAlbumAPI, extract_token
from .const import (
    CONF_ALBUM_URL,
    CONF_IMAGE_QUALITY,
    CONF_INCLUDE_VIDEOS,
    CONF_NAME,
    CONF_SCAN_INTERVAL,
    CONF_SLIDESHOW_MODE,
    CONF_VIDEO_FREQUENCY,
    DEFAULT_INCLUDE_VIDEOS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VIDEO_FREQUENCY,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MAX_VIDEO_FREQUENCY,
    MIN_SCAN_INTERVAL,
    MODE_RANDOM,
    MODE_SEQUENTIAL,
    QUALITY_MEDIUM,
    QUALITY_ORIGINAL,
    QUALITY_SMALL,
)

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------

_SLIDESHOW_OPTIONS = [
    {"value": MODE_RANDOM, "label": "Random"},
    {"value": MODE_SEQUENTIAL, "label": "Sequential"},
]

_QUALITY_OPTIONS = [
    {"value": QUALITY_ORIGINAL, "label": "Original (largest)"},
    {"value": QUALITY_MEDIUM, "label": "Medium"},
    {"value": QUALITY_SMALL, "label": "Small (fastest)"},
]


def _user_schema(
    defaults: dict | None = None,
    include_url: bool = True,
) -> vol.Schema:
    defaults = defaults or {}
    fields: dict[vol.Marker, Any] = {}

    if include_url:
        fields[vol.Optional(CONF_NAME, default=defaults.get(CONF_NAME, ""))] = (
            TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT))
        )
        fields[vol.Required(CONF_ALBUM_URL)] = TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        )

    fields[vol.Optional(CONF_SCAN_INTERVAL, default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))] = (
        NumberSelector(
            NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                step=1,
                unit_of_measurement="seconds",
                mode=NumberSelectorMode.BOX,
            )
        )
    )
    fields[vol.Optional(CONF_SLIDESHOW_MODE, default=defaults.get(CONF_SLIDESHOW_MODE, MODE_RANDOM))] = (
        SelectSelector(
            SelectSelectorConfig(
                options=_SLIDESHOW_OPTIONS,
                mode=SelectSelectorMode.LIST,
            )
        )
    )
    fields[vol.Optional(CONF_IMAGE_QUALITY, default=defaults.get(CONF_IMAGE_QUALITY, QUALITY_ORIGINAL))] = (
        SelectSelector(
            SelectSelectorConfig(
                options=_QUALITY_OPTIONS,
                mode=SelectSelectorMode.LIST,
            )
        )
    )
    fields[vol.Optional(CONF_INCLUDE_VIDEOS, default=defaults.get(CONF_INCLUDE_VIDEOS, DEFAULT_INCLUDE_VIDEOS))] = (
        BooleanSelector()
    )
    fields[vol.Optional(CONF_VIDEO_FREQUENCY, default=defaults.get(CONF_VIDEO_FREQUENCY, DEFAULT_VIDEO_FREQUENCY))] = (
        NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=MAX_VIDEO_FREQUENCY,
                step=1,
                mode=NumberSelectorMode.BOX,
            )
        )
    )
    return vol.Schema(fields)


# ---------------------------------------------------------------------------
# Config flow
# ---------------------------------------------------------------------------


class ICloudSharedAlbumConfigFlow(
    config_entries.ConfigFlow, domain=DOMAIN
):
    """Handle the initial setup of an iCloud Shared Album integration."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Handle the user step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            raw_url = user_input.get(CONF_ALBUM_URL, "").strip()
            token = extract_token(raw_url)

            if not token:
                errors[CONF_ALBUM_URL] = "invalid_url"
            else:
                # Check for duplicate
                await self.async_set_unique_id(token)
                self._abort_if_unique_id_configured()

                # Validate by fetching the album
                session = async_get_clientsession(self.hass)
                api = ICloudSharedAlbumAPI(session, token)
                include_videos = user_input.get(CONF_INCLUDE_VIDEOS, DEFAULT_INCLUDE_VIDEOS)
                try:
                    photos = await api.async_get_album(include_videos)
                except Exception:  # noqa: BLE001
                    errors["base"] = "cannot_connect"
                else:
                    if not photos:
                        errors[CONF_ALBUM_URL] = "no_photos"
                    else:
                        scan_interval = int(user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
                        custom_name = user_input.get(CONF_NAME, "").strip()
                        title = custom_name or f"iCloud Album ({token[:8]}…)"
                        return self.async_create_entry(
                            title=title,
                            data={
                                "token": token,
                                CONF_SCAN_INTERVAL: scan_interval,
                                CONF_SLIDESHOW_MODE: user_input.get(CONF_SLIDESHOW_MODE, MODE_RANDOM),
                                CONF_IMAGE_QUALITY: user_input.get(CONF_IMAGE_QUALITY, QUALITY_ORIGINAL),
                                CONF_INCLUDE_VIDEOS: include_videos,
                                CONF_VIDEO_FREQUENCY: int(
                                    user_input.get(CONF_VIDEO_FREQUENCY, DEFAULT_VIDEO_FREQUENCY)
                                ),
                            },
                        )

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(),
            errors=errors,
            description_placeholders={
                "readme_url": "https://github.com/Stephonomon/icloud_slideshow_hacs#readme"
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> ICloudSharedAlbumOptionsFlow:
        """Return the options flow handler."""
        return ICloudSharedAlbumOptionsFlow(config_entry)


# ---------------------------------------------------------------------------
# Options flow
# ---------------------------------------------------------------------------


class ICloudSharedAlbumOptionsFlow(config_entries.OptionsFlow):
    """Allow changing interval, mode, quality, and videos without re-adding the entry."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Handle the options form."""
        if user_input is not None:
            user_input[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            user_input[CONF_VIDEO_FREQUENCY] = int(user_input[CONF_VIDEO_FREQUENCY])
            return self.async_create_entry(title="", data=user_input)

        current = {
            CONF_SCAN_INTERVAL: self._config_entry.options.get(
                CONF_SCAN_INTERVAL,
                self._config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ),
            CONF_SLIDESHOW_MODE: self._config_entry.options.get(
                CONF_SLIDESHOW_MODE,
                self._config_entry.data.get(CONF_SLIDESHOW_MODE, MODE_RANDOM),
            ),
            CONF_IMAGE_QUALITY: self._config_entry.options.get(
                CONF_IMAGE_QUALITY,
                self._config_entry.data.get(CONF_IMAGE_QUALITY, QUALITY_ORIGINAL),
            ),
            CONF_INCLUDE_VIDEOS: self._config_entry.options.get(
                CONF_INCLUDE_VIDEOS,
                self._config_entry.data.get(CONF_INCLUDE_VIDEOS, DEFAULT_INCLUDE_VIDEOS),
            ),
            CONF_VIDEO_FREQUENCY: self._config_entry.options.get(
                CONF_VIDEO_FREQUENCY,
                self._config_entry.data.get(CONF_VIDEO_FREQUENCY, DEFAULT_VIDEO_FREQUENCY),
            ),
        }

        return self.async_show_form(
            step_id="init",
            data_schema=_user_schema(defaults=current, include_url=False),
        )
