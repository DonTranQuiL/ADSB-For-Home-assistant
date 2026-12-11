"""Constants for the SkyRadar Fusion integration."""

DOMAIN = "skyradar_fusion"
NAME = "SkyRadar Fusion"
VERSION = "2.2.0-beta.1"

# adsb.fi Open Data API base URL (without trailing slash to prevent double-slash path routing)
API_BASE_URL = "https://opendata.adsb.fi/api"

CONF_TRACKING_MODE = "tracking_mode"
CONF_IDENTIFIER_TYPE = "identifier_type"
CONF_IDENTIFIER = "identifier"
CONF_RADIUS = "radius"
CONF_LATITUDE = "latitude"
CONF_LONGITUDE = "longitude"
CONF_ENABLE_FR24_ENRICHMENT = "enable_fr24_enrichment"
CONF_FR24_RADIUS = "fr24_radius"

CONF_FR24_COMMERCIAL = "fr24_commercial"
CONF_FR24_PRIVATE = "fr24_private"
CONF_FR24_HELICOPTER = "fr24_helicopter"
CONF_ADVANCED_ADSB_FILTER = "advanced_adsb_filter"

CONF_TRACKED_LIST = "tracked_list"
CONF_GLOBAL_EMERGENCY = "global_emergency"
CONF_GLOBAL_MILITARY = "global_military"

CONF_ENABLE_TRACKER = "enable_tracker"

# Special categories (extra local "in area" counters, off by default)
CONF_SPECIAL_CATEGORIES = "special_categories"
CONF_FIREFIGHTING_SQUAWKS = "firefighting_squawks"
# 1255 is the US firefighting squawk. Europe has no standard one.
DEFAULT_FIREFIGHTING_SQUAWKS = "1255"

MODE_SINGLE = "single_aircraft"
MODE_ZONE = "zone_radius"

DEFAULT_SCAN_INTERVAL = 10

# Automatic trackers (worldwide 7700 emergencies / military aircraft that are
# not on the manual track list) are removed once they have been absent from the
# data for this long. Manually tracked aircraft are never expired.
AUTO_TRACKER_EXPIRY_SECONDS = 600
PLATFORMS = ["sensor", "device_tracker", "text", "button"]
