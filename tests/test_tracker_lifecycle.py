"""Tests for the tracker lifecycle: auto-expiry, manual persistence, orphan cleanup."""

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache,
)

from custom_components.skyradar_fusion import device_tracker as dt
from custom_components.skyradar_fusion.const import (
    AUTO_TRACKER_EXPIRY_SECONDS,
    DOMAIN,
    MODE_ZONE,
)
from custom_components.skyradar_fusion.coordinator import SkyRadarFusionCoordinator
from custom_components.skyradar_fusion.sensor import (
    SkyRadarFusionTrackedRestoreSensor,
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


class Harness:
    """A fake coordinator plus a fake `async_add_entities` that registers entities."""

    def __init__(self, hass, entry_id):
        self.hass = hass
        self.entry = MockConfigEntry(domain=DOMAIN, entry_id=entry_id, options={})
        self.entry.add_to_hass(hass)
        self.clock = 1000.0
        self.added = []
        self.listeners = []
        self.coord = MagicMock()
        self.coord.config_entry = self.entry
        self.coord.tracked_list = set()
        self.coord.startup_complete = True
        self.coord.data = {"tracked_aircraft": []}
        self.coord.async_add_listener = lambda cb: (
            self.listeners.append(cb) or (lambda: None)
        )
        hass.data.setdefault(DOMAIN, {})[entry_id] = self.coord
        self.registry = er.async_get(hass)

    def add_entities(self, entities):
        for entity in entities:
            self.added.append(entity)
            # What HA's platform does when it adds a tracker.
            self.registry.async_get_or_create(
                "device_tracker",
                DOMAIN,
                entity.unique_id,
                config_entry=self.entry,
                suggested_object_id=entity.unique_id,
            )

    async def setup(self):
        with patch.object(dt, "_now", side_effect=lambda: self.clock):
            await dt.async_setup_entry(self.hass, self.entry, self.add_entities)

    def tick(self, seconds=0.0, data=None):
        """Advance time, optionally set new coordinator data, run the listener."""
        self.clock += seconds
        if data is not None:
            self.coord.data = {"tracked_aircraft": data}
        with patch.object(dt, "_now", side_effect=lambda: self.clock):
            self.listeners[0]()

    def unique_ids(self):
        return {
            e.unique_id
            for e in er.async_entries_for_config_entry(
                self.registry, self.entry.entry_id
            )
            if e.domain == "device_tracker"
        }


MIL = {"hex": "ae293b", "flight": "RCH123", "lat": 52.0, "lon": 5.0}
MANUAL_OFFLINE = {
    "hex": "KLM123",
    "raw_hex": "KLM123",
    "flight": "Offline",
    "is_offline": True,
}


def test_expiry_is_ten_minutes():
    assert AUTO_TRACKER_EXPIRY_SECONDS == 600


@pytest.mark.asyncio
async def test_auto_tracker_expires_after_absence_and_is_recreated(hass: HomeAssistant):
    h = Harness(hass, "life_auto")
    h.coord.data = {"tracked_aircraft": [MIL]}
    await h.setup()
    assert len(h.added) == 1
    assert h.unique_ids() == {"skyradar_fusion_ae293b"}

    # Gone from the data, but not for long enough yet: it stays.
    h.tick(1, data=[])
    h.tick(AUTO_TRACKER_EXPIRY_SECONDS - 5)
    assert h.unique_ids() == {"skyradar_fusion_ae293b"}

    # Past the expiry: registry entry removed and forgotten by the platform.
    h.tick(10)
    assert h.unique_ids() == set()

    # It shows up again later: a fresh tracker is created.
    h.tick(30, data=[MIL])
    assert len(h.added) == 2
    assert h.unique_ids() == {"skyradar_fusion_ae293b"}


@pytest.mark.asyncio
async def test_auto_tracker_seen_again_resets_the_clock(hass: HomeAssistant):
    h = Harness(hass, "life_reset")
    h.coord.data = {"tracked_aircraft": [MIL]}
    await h.setup()

    h.tick(AUTO_TRACKER_EXPIRY_SECONDS - 10, data=[])
    h.tick(5, data=[MIL])  # seen again
    h.tick(AUTO_TRACKER_EXPIRY_SECONDS - 10, data=[])
    assert h.unique_ids() == {"skyradar_fusion_ae293b"}
    assert len(h.added) == 1  # never duplicated


@pytest.mark.asyncio
async def test_manual_tracker_is_never_expired(hass: HomeAssistant):
    h = Harness(hass, "life_manual")
    h.coord.tracked_list = {"KLM123"}
    h.coord.data = {"tracked_aircraft": [MANUAL_OFFLINE]}
    await h.setup()
    assert h.unique_ids() == {"skyradar_fusion_KLM123"}

    # Offline for hours, and even absent from the data altogether.
    h.tick(AUTO_TRACKER_EXPIRY_SECONDS * 50)
    h.tick(AUTO_TRACKER_EXPIRY_SECONDS * 50, data=[])
    assert h.unique_ids() == {"skyradar_fusion_KLM123"}
    assert len(h.added) == 1

    # Once the user stops tracking it (what the "Remove from track" entity does:
    # registry removal + coordinator.remove_track), it is gone and does not return.
    h.registry.async_remove(
        h.registry.async_get_entity_id(
            "device_tracker", DOMAIN, "skyradar_fusion_KLM123"
        )
    )
    await h.added[0].async_will_remove_from_hass()
    h.coord.tracked_list = set()
    h.tick(30)
    assert h.unique_ids() == set()
    assert len(h.added) == 1


@pytest.mark.asyncio
async def test_orphan_cleanup_at_startup(hass: HomeAssistant):
    h = Harness(hass, "life_orphans")
    other = MockConfigEntry(domain=DOMAIN, entry_id="life_other")
    other.add_to_hass(hass)

    def reg(domain, uid, entry=h.entry):
        return h.registry.async_get_or_create(
            domain,
            DOMAIN,
            uid,
            config_entry=entry,
            suggested_object_id=uid,
        )

    reg("device_tracker", "skyradar_fusion_old1")  # orphan from earlier session
    reg("device_tracker", "skyradar_fusion_old2")  # orphan from earlier session
    reg("device_tracker", "skyradar_fusion_KLM123")  # manual target
    reg("device_tracker", "skyradar_fusion_ae293b")  # active auto target
    reg("sensor", "keep_this_sensor")  # not a tracker
    reg("device_tracker", "skyradar_fusion_other", entry=other)  # other config entry

    h.coord.startup_complete = False
    h.coord.tracked_list = {"KLM123"}
    h.coord.data = {"tracked_aircraft": [MIL]}
    await h.setup()

    # Platforms are not all set up yet (manual list may not be restored): no cleanup.
    assert "skyradar_fusion_old1" in h.unique_ids()

    h.coord.startup_complete = True
    h.tick(1)

    assert h.unique_ids() == {"skyradar_fusion_KLM123", "skyradar_fusion_ae293b"}
    assert any(
        e.unique_id == "keep_this_sensor"
        for e in er.async_entries_for_config_entry(h.registry, h.entry.entry_id)
    )
    assert any(
        e.unique_id == "skyradar_fusion_other"
        for e in er.async_entries_for_config_entry(h.registry, "life_other")
    )

    # Cleanup is one-off: a tracker the user adds to the registry later is not
    # swept by the next update.
    reg("device_tracker", "skyradar_fusion_late")
    h.tick(1)
    assert "skyradar_fusion_late" in h.unique_ids()


@pytest.mark.asyncio
async def test_manual_list_is_restored_after_restart(hass: HomeAssistant):
    """The manual list lives in the restored state of the 'Additional tracked' sensor."""
    entry = MockConfigEntry(domain=DOMAIN, entry_id="life_restart", options={})
    entry.add_to_hass(hass)
    coord = MagicMock()
    coord.config_entry = entry
    coord.data = {}
    coord.tracked_list = set()
    coord.add_track = lambda ident: coord.tracked_list.add(ident.strip().upper())

    sensor = SkyRadarFusionTrackedRestoreSensor(coord)
    sensor.hass = hass
    sensor.entity_id = "sensor.skyradar_fusion_additional_tracked"
    mock_restore_cache(
        hass,
        [
            State(
                sensor.entity_id,
                "2",
                {"tracking_list": ["KLM123", "PH-ABC"]},
            )
        ],
    )
    await sensor.async_added_to_hass()

    assert coord.tracked_list == {"KLM123", "PH-ABC"}


@pytest.mark.asyncio
async def test_coordinator_reads_list_attribute_of_existing_state(hass: HomeAssistant):
    """A list attribute must not be mangled into "['A'" style identifiers."""
    entry = MockConfigEntry(domain=DOMAIN, data={"tracking_mode": MODE_ZONE})
    hass.states.async_set(
        "sensor.skyradar_fusion_additional_tracked",
        "2",
        {"tracking_list": ["KLM123", "PH-ABC"]},
    )
    with patch("custom_components.skyradar_fusion.coordinator.SkyRadarFusionAPI"):
        coord = SkyRadarFusionCoordinator(hass, entry)
    assert coord.tracked_list == {"KLM123", "PH-ABC"}


@contextmanager
def coord_with_api(hass: HomeAssistant):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"tracking_mode": MODE_ZONE, "latitude": 52.0, "longitude": 5.0},
        options={"global_emergency": True, "global_military": True},
    )
    with patch(
        "custom_components.skyradar_fusion.coordinator.SkyRadarFusionAPI"
    ) as cls:
        api = MagicMock()
        api.get_aircraft_in_zone = AsyncMock(return_value=[])
        api.get_planespotters_photo = AsyncMock(return_value=None)
        api.get_global_emergencies = AsyncMock(return_value=[])
        api.get_global_military = AsyncMock(return_value=[])
        cls.return_value = api
        coord = SkyRadarFusionCoordinator(hass, entry)
        coord.config_entry = entry
        yield coord, api


@pytest.mark.asyncio
async def test_empty_global_lists_clear_but_failures_keep_data(hass: HomeAssistant):
    with coord_with_api(hass) as (coord, api):
        await _check_global_lists(coord, api)


async def _check_global_lists(coord, api):
    emergency = {"hex": "abc123", "flight": "MAYDAY1", "lat": 52.1, "lon": 5.1}
    api.get_global_emergencies.return_value = [emergency]
    api.get_global_military.return_value = [MIL]
    coord.data = await coord._async_update_data()
    assert {a["hex"] for a in coord.data["tracked_aircraft"]} == {"abc123", "ae293b"}

    # Request failure (None): keep what we had.
    api.get_global_emergencies.return_value = None
    api.get_global_military.return_value = None
    coord.data = await coord._async_update_data()
    assert {a["hex"] for a in coord.data["tracked_aircraft"]} == {"abc123", "ae293b"}

    # A real "nothing right now" answer clears the lists, so trackers can expire.
    api.get_global_emergencies.return_value = []
    api.get_global_military.return_value = []
    coord.data = await coord._async_update_data()
    assert coord.data["tracked_aircraft"] == []


@pytest.mark.asyncio
async def test_end_to_end_real_platform_adds_and_expires_tracker(hass: HomeAssistant):
    """Through Home Assistant's real entity platform (regression for the
    ``'function' object has no attribute 'append'`` crash, plus expiry)."""
    hass.http = AsyncMock()
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={"tracking_mode": MODE_ZONE, "latitude": 52.0, "longitude": 5.0},
        options={"global_military": True},
    )
    entry.add_to_hass(hass)
    military = [
        {"hex": "ae293b", "flight": "RCH123", "lat": 52.1, "lon": 5.1, "desc": "C-17"}
    ]

    with (
        patch("custom_components.skyradar_fusion.coordinator.SkyRadarFusionAPI") as cls,
        patch.object(dt, "_now") as now,
    ):
        now.return_value = 1000.0
        api = MagicMock()
        api.get_aircraft_in_zone = AsyncMock(return_value=[])
        api.get_planespotters_photo = AsyncMock(return_value=None)
        api.get_global_emergencies = AsyncMock(return_value=[])
        api.get_global_military = AsyncMock(return_value=military)
        cls.return_value = api

        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id(
            "device_tracker", DOMAIN, "skyradar_fusion_ae293b"
        )
        assert entity_id is not None
        assert hass.states.get(entity_id) is not None

        # The plane leaves the data and stays away long enough.
        api.get_global_military.return_value = []
        coordinator = hass.data[DOMAIN][entry.entry_id]
        await coordinator.async_refresh()
        now.return_value = 1000.0 + AUTO_TRACKER_EXPIRY_SECONDS + 1
        await coordinator.async_refresh()
        await hass.async_block_till_done()

        assert registry.async_get(entity_id) is None
        assert hass.states.get(entity_id) is None

        # And it comes back.
        api.get_global_military.return_value = military
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        assert hass.states.get(entity_id) is not None

        assert await hass.config_entries.async_unload(entry.entry_id)
