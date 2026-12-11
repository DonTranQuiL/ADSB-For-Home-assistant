"""Tests for the special categories feature (emergencies, firefighting, ...)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skyradar_fusion.const import (
    CONF_FIREFIGHTING_SQUAWKS,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_RADIUS,
    CONF_SPECIAL_CATEGORIES,
    CONF_TRACKING_MODE,
    DOMAIN,
    MODE_ZONE,
)
from custom_components.skyradar_fusion.coordinator import SkyRadarFusionCoordinator
from custom_components.skyradar_fusion.sensor import (
    SkyRadarFusionSpecialSensor,
    async_setup_entry,
)
from custom_components.skyradar_fusion.special import (
    SPECIAL_DRONES,
    SPECIAL_EMERGENCIES,
    SPECIAL_FIREFIGHTING,
    SPECIAL_GLIDERS_BALLOONS,
    SPECIAL_KEYS,
    SPECIAL_MEDICAL,
    SPECIAL_SENSORS,
    classify_special,
    emergency_type,
    parse_squawk_list,
    summarize,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_api():
    with patch(
        "custom_components.skyradar_fusion.coordinator.SkyRadarFusionAPI"
    ) as mock_cls:
        inst = MagicMock()
        inst.get_aircraft_in_zone = AsyncMock(return_value=[])
        inst.get_aircraft_by_callsign = AsyncMock(return_value=[])
        inst.get_aircraft_by_hex = AsyncMock(return_value=[])
        inst.get_planespotters_photo = AsyncMock(return_value=None)
        inst.get_global_emergencies = AsyncMock(return_value=[])
        inst.get_global_military = AsyncMock(return_value=[])
        mock_cls.return_value = inst
        yield inst


# ---------------------------------------------------------------- parsing
def test_parse_squawk_list_default_and_valid():
    assert parse_squawk_list("") == (["1255"], [])
    assert parse_squawk_list(None) == (["1255"], [])
    assert parse_squawk_list("1255, 0123 ,1255") == (["1255", "0123"], [])
    assert parse_squawk_list("1255 7000") == (["1255", "7000"], [])


@pytest.mark.parametrize("bad", ["12", "12345", "1285", "abcd", "1255,9999"])
def test_parse_squawk_list_invalid(bad):
    _valid, invalid = parse_squawk_list(bad)
    assert invalid


# --------------------------------------------------------- classification
@pytest.mark.parametrize(
    ("squawk", "expected"),
    [
        ("7700", "general emergency"),
        ("7600", "radio failure"),
        ("7500", "hijack"),
    ],
)
def test_emergency_squawks(squawk, expected):
    ac = {"squawk": squawk}
    assert emergency_type(ac) == expected
    assert SPECIAL_EMERGENCIES in classify_special(ac, ["1255"])


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("general", "general emergency"),
        ("nordo", "radio failure"),
        ("unlawful", "hijack"),
        ("minfuel", "minfuel"),
        ("downed", "downed"),
    ],
)
def test_emergency_field(field, expected):
    ac = {"emergency": field}
    assert emergency_type(ac) == expected
    assert SPECIAL_EMERGENCIES in classify_special(ac, ["1255"])


@pytest.mark.parametrize(
    "ac", [{}, {"emergency": "none"}, {"emergency": ""}, {"squawk": "1200"}]
)
def test_no_emergency(ac):
    assert emergency_type(ac) is None
    assert classify_special(ac, ["1255"]) == []


def test_firefighting_default_and_custom_list():
    assert classify_special({"squawk": "1255"}, ["1255"]) == [SPECIAL_FIREFIGHTING]
    assert classify_special({"squawk": "1255"}, ["0123"]) == []
    assert classify_special({"squawk": "0123"}, ["1255", "0123"]) == [
        SPECIAL_FIREFIGHTING
    ]


def test_medical_lifeguard():
    ac = {"emergency": "lifeguard"}
    assert classify_special(ac, ["1255"]) == [SPECIAL_MEDICAL]
    # lifeguard is a medical flag, not an emergency
    assert emergency_type(ac) is None


@pytest.mark.parametrize(
    ("emitter", "expected"),
    [
        ("B1", [SPECIAL_GLIDERS_BALLOONS]),
        ("b2", [SPECIAL_GLIDERS_BALLOONS]),
        ("B6", [SPECIAL_DRONES]),
        ("B3", []),
        ("A3", []),
        (None, []),
    ],
)
def test_emitter_categories(emitter, expected):
    assert classify_special({"category": emitter}, ["1255"]) == expected


def test_aircraft_can_have_several_tags():
    ac = {"squawk": "1255", "emergency": "general", "category": "B6"}
    assert classify_special(ac, ["1255"]) == [
        SPECIAL_EMERGENCIES,
        SPECIAL_FIREFIGHTING,
        SPECIAL_DRONES,
    ]


def test_summarize_fields():
    ac = {
        "flight": "N123FD ",
        "r": "N123FD",
        "hex": "A1B2C3",
        "t": "S64",
        "distance_meter": 800.5,
        "alt_baro": 1500,
        "squawk": "7700",
    }
    s = summarize(ac, SPECIAL_EMERGENCIES)
    assert s["callsign"] == "N123FD"
    assert s["registration"] == "N123FD"
    assert s["hex"] == "A1B2C3"
    assert s["distance_m"] == 800.5
    assert s["altitude"] == 1500
    assert s["squawk"] == "7700"
    assert s["emergency_type"] == "general emergency"
    assert "emergency_type" not in summarize(ac, SPECIAL_FIREFIGHTING)


# ------------------------------------------------------------ coordinator
def _aircraft():
    base = {"lat": 52.001, "lon": 5.001}
    return [
        {**base, "hex": "E1", "flight": "EMER1", "squawk": "7700", "t": "B738"},
        {
            **base,
            "hex": "F1",
            "flight": "TANKER",
            "squawk": "1255",
            "t": "S64",
            "desc": "Sikorsky helicopter",
        },
        {**base, "hex": "M1", "flight": "HEMS1", "emergency": "lifeguard", "t": "EC35"},
        {**base, "hex": "G1", "flight": "GLIDER", "category": "B1"},
        {**base, "hex": "B1", "flight": "BALLOON", "category": "B2"},
        {**base, "hex": "D1", "flight": "DRONE1", "category": "B6"},
        {**base, "hex": "N1", "flight": "KLM123", "squawk": "1200", "category": "A3"},
    ]


def _entry(options):
    return MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_TRACKING_MODE: MODE_ZONE,
            CONF_LATITUDE: 52.0,
            CONF_LONGITUDE: 5.0,
            CONF_RADIUS: 10000,
        },
        options=options,
    )


async def _update(hass: HomeAssistant, mock_api, options):
    entry = _entry(options)
    coord = SkyRadarFusionCoordinator(hass, entry)
    coord.config_entry = entry
    mock_api.get_aircraft_in_zone.return_value = _aircraft()
    return await coord._async_update_data()


@pytest.mark.asyncio
async def test_coordinator_special_off_by_default(hass: HomeAssistant, mock_api):
    result = await _update(hass, mock_api, {})
    assert result["special"] == {}
    assert result["total"] == 7
    assert not any("special_categories" in ac for ac in result["aircraft"])


@pytest.mark.asyncio
async def test_coordinator_special_on(hass: HomeAssistant, mock_api):
    result = await _update(hass, mock_api, {CONF_SPECIAL_CATEGORIES: True})
    special = result["special"]
    assert set(special) == set(SPECIAL_KEYS)
    assert [a["hex"] for a in special[SPECIAL_EMERGENCIES]] == ["E1"]
    assert special[SPECIAL_EMERGENCIES][0]["emergency_type"] == "general emergency"
    assert [a["hex"] for a in special[SPECIAL_FIREFIGHTING]] == ["F1"]
    assert [a["hex"] for a in special[SPECIAL_MEDICAL]] == ["M1"]
    assert [a["hex"] for a in special[SPECIAL_GLIDERS_BALLOONS]] == ["G1", "B1"]
    assert [a["hex"] for a in special[SPECIAL_DRONES]] == ["D1"]


@pytest.mark.asyncio
async def test_coordinator_special_keeps_normal_categories(
    hass: HomeAssistant, mock_api
):
    off = await _update(hass, mock_api, {})
    on = await _update(hass, mock_api, {CONF_SPECIAL_CATEGORIES: True})
    assert on["counts"] == off["counts"]
    assert [a["air_category"] for a in on["aircraft"]] == [
        a["air_category"] for a in off["aircraft"]
    ]
    # the firefighting helicopter is still a helicopter
    tanker = next(a for a in on["aircraft"] if a["hex"] == "F1")
    assert tanker["air_category"] == "helicopter"
    assert tanker["special_categories"] == [SPECIAL_FIREFIGHTING]


@pytest.mark.asyncio
async def test_coordinator_custom_firefighting_squawks(hass: HomeAssistant, mock_api):
    result = await _update(
        hass,
        mock_api,
        {CONF_SPECIAL_CATEGORIES: True, CONF_FIREFIGHTING_SQUAWKS: "0123, 4567"},
    )
    assert result["special"][SPECIAL_FIREFIGHTING] == []


@pytest.mark.asyncio
async def test_coordinator_special_from_initial_config_data(
    hass: HomeAssistant, mock_api
):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_TRACKING_MODE: MODE_ZONE,
            CONF_LATITUDE: 52.0,
            CONF_LONGITUDE: 5.0,
            CONF_RADIUS: 10000,
            CONF_SPECIAL_CATEGORIES: True,
            CONF_FIREFIGHTING_SQUAWKS: "1255",
        },
    )
    coord = SkyRadarFusionCoordinator(hass, entry)
    coord.config_entry = entry
    mock_api.get_aircraft_in_zone.return_value = _aircraft()
    result = await coord._async_update_data()
    assert len(result["special"][SPECIAL_FIREFIGHTING]) == 1


@pytest.mark.asyncio
async def test_coordinator_keeps_special_on_api_failure(hass: HomeAssistant, mock_api):
    entry = _entry({CONF_SPECIAL_CATEGORIES: True})
    coord = SkyRadarFusionCoordinator(hass, entry)
    coord.config_entry = entry
    mock_api.get_aircraft_in_zone.return_value = _aircraft()
    coord.data = await coord._async_update_data()
    mock_api.get_aircraft_in_zone.return_value = None
    again = await coord._async_update_data()
    assert again["special"] == coord.data["special"]


# ---------------------------------------------------------------- sensors
def test_special_sensor_state_and_attributes():
    coord = MagicMock()
    coord.config_entry = MockConfigEntry(
        domain=DOMAIN, entry_id="eid", options={CONF_FIREFIGHTING_SQUAWKS: "1255,0123"}
    )
    coord.data = {
        "special": {
            SPECIAL_FIREFIGHTING: [{"hex": "F1", "squawk": "1255"}],
            SPECIAL_EMERGENCIES: [],
        }
    }
    name, icon = SPECIAL_SENSORS[SPECIAL_FIREFIGHTING]
    sensor = SkyRadarFusionSpecialSensor(coord, SPECIAL_FIREFIGHTING, name, icon)
    assert sensor.native_value == 1
    assert sensor.unique_id == "skyradar_fusion_firefighting_eid"
    assert sensor.icon == "mdi:fire"
    attrs = sensor.extra_state_attributes
    assert attrs["aircraft"] == [{"hex": "F1", "squawk": "1255"}]
    assert attrs["squawk_codes"] == ["1255", "0123"]

    name, icon = SPECIAL_SENSORS[SPECIAL_EMERGENCIES]
    empty = SkyRadarFusionSpecialSensor(coord, SPECIAL_EMERGENCIES, name, icon)
    assert empty.native_value == 0
    assert empty.extra_state_attributes == {"aircraft": []}

    coord.data = None
    assert sensor.native_value == 0


def test_special_sensor_icons_and_unique_ids():
    assert SPECIAL_SENSORS[SPECIAL_EMERGENCIES][1] == "mdi:alert"
    assert SPECIAL_SENSORS[SPECIAL_MEDICAL][1] == "mdi:medical-bag"
    assert SPECIAL_SENSORS[SPECIAL_GLIDERS_BALLOONS][1] == "mdi:airballoon"
    assert SPECIAL_SENSORS[SPECIAL_DRONES][1] == "mdi:quadcopter"


async def _setup_sensors(hass, options):
    entry = _entry(options)
    entry.add_to_hass(hass)
    coord = MagicMock()
    coord.config_entry = entry
    coord.data = {"counts": {}, "special": {}}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    added = []
    await async_setup_entry(hass, entry, added.extend)
    return entry, added


@pytest.mark.asyncio
async def test_sensors_not_created_when_option_off(hass: HomeAssistant):
    _unused, added = await _setup_sensors(hass, {})
    assert not any(isinstance(e, SkyRadarFusionSpecialSensor) for e in added)


@pytest.mark.asyncio
async def test_sensors_created_when_option_on(hass: HomeAssistant):
    entry, added = await _setup_sensors(hass, {CONF_SPECIAL_CATEGORIES: True})
    special = [e for e in added if isinstance(e, SkyRadarFusionSpecialSensor)]
    assert len(special) == 5
    assert {e.unique_id for e in special} == {
        f"skyradar_fusion_{k}_{entry.entry_id}" for k in SPECIAL_KEYS
    }
    # all grouped under the single SkyRadar Fusion device
    assert {next(iter(e.device_info["identifiers"])) for e in special} == {
        (DOMAIN, entry.entry_id)
    }


@pytest.mark.asyncio
async def test_sensors_removed_when_option_turned_off(hass: HomeAssistant):
    from homeassistant.helpers import entity_registry as er

    entry = _entry({})
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"skyradar_fusion_firefighting_{entry.entry_id}",
        config_entry=entry,
    )
    coord = MagicMock()
    coord.config_entry = entry
    coord.data = {"counts": {}}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    await async_setup_entry(hass, entry, lambda e: None)
    assert (
        registry.async_get_entity_id(
            "sensor", DOMAIN, f"skyradar_fusion_firefighting_{entry.entry_id}"
        )
        is None
    )


# ------------------------------------------------------------- config flow
@pytest.mark.asyncio
async def test_options_flow_special_categories(hass: HomeAssistant):
    entry = _entry({})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.FORM
    schema_keys = {str(k) for k in result["data_schema"].schema}
    assert CONF_SPECIAL_CATEGORIES in schema_keys
    assert CONF_FIREFIGHTING_SQUAWKS in schema_keys

    result2 = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_LATITUDE: 52.0,
            CONF_LONGITUDE: 5.0,
            CONF_RADIUS: 5000,
            CONF_SPECIAL_CATEGORIES: True,
            CONF_FIREFIGHTING_SQUAWKS: "1255, 0123",
        },
    )
    assert result2["type"] == FlowResultType.CREATE_ENTRY
    assert result2["data"][CONF_SPECIAL_CATEGORIES] is True
    assert result2["data"][CONF_FIREFIGHTING_SQUAWKS] == "1255,0123"


@pytest.mark.asyncio
async def test_options_flow_default_off(hass: HomeAssistant):
    entry = _entry({})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result2 = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_LATITUDE: 52.0, CONF_LONGITUDE: 5.0, CONF_RADIUS: 5000},
    )
    assert result2["data"][CONF_SPECIAL_CATEGORIES] is False
    assert result2["data"][CONF_FIREFIGHTING_SQUAWKS] == "1255"


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["12", "1285", "abcd", "1255,99999"])
async def test_options_flow_rejects_invalid_squawks(hass: HomeAssistant, bad):
    entry = _entry({})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result2 = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_LATITUDE: 52.0,
            CONF_LONGITUDE: 5.0,
            CONF_RADIUS: 5000,
            CONF_SPECIAL_CATEGORIES: True,
            CONF_FIREFIGHTING_SQUAWKS: bad,
        },
    )
    assert result2["type"] == FlowResultType.FORM
    assert result2["errors"] == {CONF_FIREFIGHTING_SQUAWKS: "invalid_squawks"}


@pytest.mark.asyncio
async def test_config_flow_zone_special_categories(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_TRACKING_MODE: MODE_ZONE}
    )
    zone_input = {
        CONF_LATITUDE: 52.0,
        CONF_LONGITUDE: 5.0,
        CONF_RADIUS: 10000,
        CONF_SPECIAL_CATEGORIES: True,
    }
    bad = await hass.config_entries.flow.async_configure(
        result2["flow_id"], user_input={**zone_input, CONF_FIREFIGHTING_SQUAWKS: "99"}
    )
    assert bad["type"] == FlowResultType.FORM
    assert bad["errors"] == {CONF_FIREFIGHTING_SQUAWKS: "invalid_squawks"}

    with patch(
        "custom_components.skyradar_fusion.async_setup_entry", return_value=True
    ):
        good = await hass.config_entries.flow.async_configure(
            result2["flow_id"],
            user_input={**zone_input, CONF_FIREFIGHTING_SQUAWKS: "1255"},
        )
    assert good["type"] == FlowResultType.CREATE_ENTRY
    assert good["data"][CONF_SPECIAL_CATEGORIES] is True
    assert good["data"][CONF_FIREFIGHTING_SQUAWKS] == "1255"
