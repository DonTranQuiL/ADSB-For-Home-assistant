"""Config flow for SkyRadar Fusion."""

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv

from .const import (
    CONF_ADVANCED_ADSB_FILTER,
    CONF_ENABLE_FR24_ENRICHMENT,
    CONF_FIREFIGHTING_SQUAWKS,
    CONF_FR24_COMMERCIAL,
    CONF_FR24_HELICOPTER,
    CONF_FR24_PRIVATE,
    CONF_FR24_RADIUS,
    CONF_GLOBAL_EMERGENCY,
    CONF_GLOBAL_MILITARY,
    CONF_IDENTIFIER,
    CONF_IDENTIFIER_TYPE,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_RADIUS,
    CONF_SPECIAL_CATEGORIES,
    CONF_TRACKING_MODE,
    DEFAULT_FIREFIGHTING_SQUAWKS,
    DOMAIN,
    MODE_SINGLE,
    MODE_ZONE,
)
from .special import parse_squawk_list


class SkyRadarFusionConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SkyRadarFusionOptionsFlow(config_entry)

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            if user_input[CONF_TRACKING_MODE] == MODE_ZONE:
                return await self.async_step_zone()
            return await self.async_step_single()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TRACKING_MODE, default=MODE_ZONE): vol.In(
                        {MODE_ZONE: "Zone Tracking", MODE_SINGLE: "Target Tracking"}
                    )
                }
            ),
        )

    async def async_step_zone(self, user_input=None):
        errors = {}
        if user_input is not None:
            user_input = dict(user_input)
            if user_input.get(CONF_SPECIAL_CATEGORIES):
                valid, invalid = parse_squawk_list(
                    user_input.get(CONF_FIREFIGHTING_SQUAWKS)
                )
                if invalid:
                    errors[CONF_FIREFIGHTING_SQUAWKS] = "invalid_squawks"
                else:
                    user_input[CONF_FIREFIGHTING_SQUAWKS] = ",".join(valid)
            else:
                user_input.pop(CONF_FIREFIGHTING_SQUAWKS, None)
            if not errors:
                return self.async_create_entry(
                    title="Zone Tracking",
                    data={CONF_TRACKING_MODE: MODE_ZONE, **user_input},
                )
        return self.async_show_form(
            step_id="zone",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_LATITUDE, default=self.hass.config.latitude
                    ): cv.latitude,
                    vol.Required(
                        CONF_LONGITUDE, default=self.hass.config.longitude
                    ): cv.longitude,
                    vol.Required(CONF_RADIUS, default=5000): int,
                    vol.Optional(CONF_SPECIAL_CATEGORIES, default=False): bool,
                    vol.Optional(
                        CONF_FIREFIGHTING_SQUAWKS,
                        default=DEFAULT_FIREFIGHTING_SQUAWKS,
                    ): str,
                }
            ),
        )

    async def async_step_single(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                title="Target Tracker",
                data={CONF_TRACKING_MODE: MODE_SINGLE, **user_input},
            )
        return self.async_show_form(
            step_id="single",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_IDENTIFIER_TYPE, default="callsign"): vol.In(
                        {
                            "callsign": "Callsign",
                            "reg": "Registration",
                            "hex": "ICAO Hex",
                        }
                    ),
                    vol.Required(CONF_IDENTIFIER): str,
                }
            ),
        )


class SkyRadarFusionOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self._config_entry = config_entry

    async def async_step_init(self, user_input=None):
        options = dict(self._config_entry.options)
        errors = {}

        if user_input is not None:
            special_on = user_input.get(CONF_SPECIAL_CATEGORIES, False)
            squawks, invalid = parse_squawk_list(
                user_input.get(CONF_FIREFIGHTING_SQUAWKS)
            )
            if special_on and invalid:
                errors[CONF_FIREFIGHTING_SQUAWKS] = "invalid_squawks"
        if user_input is not None and not errors:
            options[CONF_SPECIAL_CATEGORIES] = special_on
            options[CONF_FIREFIGHTING_SQUAWKS] = (
                ",".join(squawks) if not invalid else DEFAULT_FIREFIGHTING_SQUAWKS
            )
            options[CONF_LATITUDE] = user_input.get(CONF_LATITUDE)
            options[CONF_LONGITUDE] = user_input.get(CONF_LONGITUDE)
            options[CONF_RADIUS] = user_input.get(
                CONF_RADIUS, options.get(CONF_RADIUS, 5000)
            )
            options[CONF_FR24_RADIUS] = user_input.get(
                CONF_FR24_RADIUS, options.get(CONF_FR24_RADIUS, 3000)
            )
            options[CONF_GLOBAL_EMERGENCY] = user_input.get(
                CONF_GLOBAL_EMERGENCY, False
            )
            options[CONF_GLOBAL_MILITARY] = user_input.get(CONF_GLOBAL_MILITARY, False)
            options[CONF_ENABLE_FR24_ENRICHMENT] = user_input.get(
                CONF_ENABLE_FR24_ENRICHMENT, False
            )
            options[CONF_FR24_COMMERCIAL] = user_input.get(CONF_FR24_COMMERCIAL, True)
            options[CONF_FR24_PRIVATE] = user_input.get(CONF_FR24_PRIVATE, False)
            options[CONF_FR24_HELICOPTER] = user_input.get(CONF_FR24_HELICOPTER, False)
            options[CONF_ADVANCED_ADSB_FILTER] = user_input.get(
                CONF_ADVANCED_ADSB_FILTER, ""
            )

            return self.async_create_entry(title="", data=options)

        entry = getattr(self, "config_entry", self._config_entry)

        current_lat = options.get(
            CONF_LATITUDE, entry.data.get(CONF_LATITUDE, self.hass.config.latitude)
        )
        current_lon = options.get(
            CONF_LONGITUDE, entry.data.get(CONF_LONGITUDE, self.hass.config.longitude)
        )
        current_radius = options.get(CONF_RADIUS, entry.data.get(CONF_RADIUS, 5000))
        current_fr24_radius = options.get(
            CONF_FR24_RADIUS, entry.data.get(CONF_FR24_RADIUS, 3000)
        )
        current_advanced = options.get(
            CONF_ADVANCED_ADSB_FILTER, entry.data.get(CONF_ADVANCED_ADSB_FILTER, "")
        )

        schema_dict = {
            vol.Required(CONF_LATITUDE, default=current_lat): cv.latitude,
            vol.Required(CONF_LONGITUDE, default=current_lon): cv.longitude,
            vol.Required(CONF_RADIUS, default=current_radius): int,
            vol.Required(CONF_FR24_RADIUS, default=current_fr24_radius): int,
            vol.Optional(
                CONF_GLOBAL_EMERGENCY, default=options.get(CONF_GLOBAL_EMERGENCY, False)
            ): bool,
            vol.Optional(
                CONF_GLOBAL_MILITARY, default=options.get(CONF_GLOBAL_MILITARY, False)
            ): bool,
            vol.Optional(
                CONF_ENABLE_FR24_ENRICHMENT,
                default=options.get(CONF_ENABLE_FR24_ENRICHMENT, False),
            ): bool,
            vol.Optional(
                CONF_FR24_COMMERCIAL, default=options.get(CONF_FR24_COMMERCIAL, True)
            ): bool,
            vol.Optional(
                CONF_FR24_PRIVATE, default=options.get(CONF_FR24_PRIVATE, False)
            ): bool,
            vol.Optional(
                CONF_FR24_HELICOPTER, default=options.get(CONF_FR24_HELICOPTER, False)
            ): bool,
            vol.Optional(CONF_ADVANCED_ADSB_FILTER, default=current_advanced): str,
            vol.Optional(
                CONF_SPECIAL_CATEGORIES,
                default=options.get(
                    CONF_SPECIAL_CATEGORIES,
                    entry.data.get(CONF_SPECIAL_CATEGORIES, False),
                ),
            ): bool,
            vol.Optional(
                CONF_FIREFIGHTING_SQUAWKS,
                default=options.get(
                    CONF_FIREFIGHTING_SQUAWKS,
                    entry.data.get(
                        CONF_FIREFIGHTING_SQUAWKS, DEFAULT_FIREFIGHTING_SQUAWKS
                    ),
                ),
            ): str,
        }

        return self.async_show_form(
            step_id="init", data_schema=vol.Schema(schema_dict), errors=errors
        )
