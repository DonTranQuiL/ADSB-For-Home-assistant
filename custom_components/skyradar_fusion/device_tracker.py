"""Device tracker platform for SkyRadar Fusion."""

from homeassistant.components.device_tracker import TrackerEntity
from homeassistant.components.device_tracker.const import SourceType
from homeassistant.core import callback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ENABLE_TRACKER, DOMAIN


async def async_setup_entry(hass, config_entry, async_add_entities):
    coordinator = hass.data[DOMAIN][config_entry.entry_id]

    # Trackers that currently exist. An entity drops out of this mapping as
    # soon as it is removed (registry removal, clear button), so the same
    # target is recreated when it shows up again.
    current: dict[str, SkyRadarFusionTracker] = {}

    @callback
    def _forget(hex_id: str, entity: SkyRadarFusionTracker) -> None:
        if current.get(hex_id) is entity:
            current.pop(hex_id, None)

    @callback
    def _update():
        if not coordinator.config_entry.options.get(CONF_ENABLE_TRACKER, True):
            return

        new_entities = []

        for ac in (coordinator.data or {}).get("tracked_aircraft", []):
            hex_id = ac.get("hex")
            if hex_id and hex_id not in current:
                entity = SkyRadarFusionTracker(coordinator, hex_id, _forget)
                current[hex_id] = entity
                new_entities.append(entity)

        if new_entities:
            async_add_entities(new_entities)

    config_entry.async_on_unload(coordinator.async_add_listener(_update))
    _update()


class SkyRadarFusionTracker(CoordinatorEntity, TrackerEntity):
    def __init__(self, coordinator, hex_id, on_remove=None):
        super().__init__(coordinator)
        self._hex_id = hex_id
        # NOTE: do NOT name this ``_on_remove``. Home Assistant's Entity base
        # class uses ``self._on_remove`` for the list of callbacks registered
        # with ``async_on_remove()``; overwriting it makes adding the entity
        # fail with "'function' object has no attribute 'append'".
        self._remove_callback = on_remove

        ac_data = self._ac_live_or_offline()
        callsign = ac_data.get("flight", "").strip() or self._hex_id

        self._attr_has_entity_name = False
        self._attr_name = f"skyradar_fusion_{callsign}"
        self._attr_unique_id = f"skyradar_fusion_{self._hex_id}"

    async def async_will_remove_from_hass(self) -> None:
        """Let the platform know this tracker no longer exists."""
        await super().async_will_remove_from_hass()
        if self._remove_callback is not None:
            self._remove_callback(self._hex_id, self)

    def _ac_live_or_offline(self):
        current_ac = next(
            (
                ac
                for ac in self.coordinator.data.get("tracked_aircraft", [])
                if ac.get("hex") == self._hex_id
            ),
            None,
        )

        if current_ac:
            return current_ac

        return {
            "hex": self._hex_id,
            "flight": "Offline",
            "lat": None,
            "lon": None,
            "air_category": "Offline",
            "is_offline": True,
        }

    @property
    def latitude(self):
        return self._ac_live_or_offline().get("lat")

    @property
    def longitude(self):
        return self._ac_live_or_offline().get("lon")

    @property
    def source_type(self):
        return SourceType.GPS

    @property
    def icon(self):
        ac = self._ac_live_or_offline()

        if ac.get("is_offline"):
            return "mdi:airplane-off"

        ac_type = ac.get("desc", "").lower()
        baro_rate = ac.get("baro_rate", 0)

        if "heli" in ac_type or "rotor" in ac_type:
            return "mdi:helicopter"
        if "glider" in ac_type:
            return "mdi:paper-airplane"
        if "balloon" in ac_type:
            return "mdi:hot-air-balloon"

        if baro_rate > 250:
            return "mdi:airplane-takeoff"
        elif baro_rate < -250:
            return "mdi:airplane-landing"

        return "mdi:airplane"

    @property
    def entity_picture(self):
        ac_data = self._ac_live_or_offline()

        if ac_data.get("is_offline"):
            return None

        api_photo = ac_data.get("api_photo_url")
        if api_photo:
            return api_photo

        icao_type = ac_data.get("t")
        if icao_type:
            return f"/skyradar_fusion_assets/planes/{icao_type.upper()}.png"

        return None

    @property
    def extra_state_attributes(self):
        ac = self._ac_live_or_offline()

        if ac.get("is_offline"):
            return {
                "Status": "Offline / Out of Range",
                "Info": "Radar tracking is disabled or aircraft left the area.",
            }

        attrs = {}
        if ac.get("on_ground"):
            attrs["Status"] = "Landed / On Ground"
        else:
            attrs["Status"] = "Airborne / In Flight"

        raw_attrs = {
            "Callsign": ac.get("flight", "Unknown").strip(),
            "Registration": ac.get("r", "Unknown"),
            "Owner / Operator": ac.get("ownOp"),
            "Year Built": ac.get("year"),
            "Type": ac.get("t", "Unknown"),
            "Description": ac.get("desc"),
            "Category": ac.get("air_category"),
            "Altitude (ft)": ac.get("alt_baro"),
            "Target Altitude (ft)": ac.get("nav_altitude_mcp"),
            "Ground Speed (kts)": ac.get("gs"),
            "Mach": ac.get("mach"),
            "Vertical Rate (ft/min)": ac.get("baro_rate"),
            "Heading (deg)": ac.get("track"),
            "Squawk": ac.get("squawk"),
            "Emergency": ac.get("emergency"),
            "Outside Temp (C)": ac.get("oat"),
            "Distance (m)": ac.get("distance_meter", "N/A"),
            "Database Flags": ac.get("dbFlags"),
        }

        for k, v in raw_attrs.items():
            if v is not None and v != "none":
                attrs[k] = v

        if ac.get("fr24_route") and ac.get("fr24_route") != "N/A - N/A":
            attrs["Route (FR24)"] = ac.get("fr24_route")
        if ac.get("airline"):
            attrs["Airline"] = ac.get("airline")
        if ac.get("airline_icao"):
            attrs["Airline ICAO"] = ac.get("airline_icao")
        if ac.get("airport_origin_name"):
            attrs["Origin Airport"] = ac.get("airport_origin_name")
        if ac.get("airport_origin_city"):
            attrs["Origin City"] = ac.get("airport_origin_city")
        if ac.get("airport_origin_country_code"):
            attrs["Origin Country"] = ac.get("airport_origin_country_code")
        if ac.get("airport_destination_name"):
            attrs["Destination Airport"] = ac.get("airport_destination_name")
        if ac.get("airport_destination_country_name"):
            attrs["Destination Country"] = ac.get("airport_destination_country_name")

        if ac.get("fr24_scheduled_departure"):
            attrs["Scheduled Departure"] = ac.get("fr24_scheduled_departure")
        if ac.get("fr24_scheduled_arrival"):
            attrs["Scheduled Arrival"] = ac.get("fr24_scheduled_arrival")
        if ac.get("fr24_estimated_arrival"):
            attrs["Estimated Arrival (ETA)"] = ac.get("fr24_estimated_arrival")

        # --- LOCAL TELEMETRY LOGIC ---
        # First try to use the official FR24 Actual Departure time.
        actual_dep = ac.get("fr24_real_departure")
        if actual_dep:
            attrs["Actual Departure"] = actual_dep
        # If FR24 is empty, but our tracker caught it locally, show the Local Approx.
        elif ac.get("local_actual_departure"):
            attrs["Actual Departure"] = (
                f"{ac.get('local_actual_departure')} (Local Appx.)"
            )

        # First try to use the official FR24 Actual Arrival time.
        # But wait, FR24 rarely sets this. So if it landed, show the Local Approx Arrival!
        actual_arr = ac.get("fr24_real_arrival")
        if actual_arr:
            attrs["Actual Arrival"] = actual_arr
        elif ac.get("on_ground") and ac.get("local_actual_arrival"):
            attrs["Actual Arrival"] = f"{ac.get('local_actual_arrival')} (Local Appx.)"

        return attrs
