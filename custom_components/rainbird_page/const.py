"""Constants for Rain Bird Page."""

DOMAIN = "rainbird_page"
CONF_TITLE = "title"
CONF_PASSCODE = "passcode"
MIN_PASSCODE = 4
DEFAULT_TITLE = "Rain Bird"
PAGE_URL = "/rainbird"
API_BASE = "/api/rainbird_page"
MAX_MINUTES = 60
# Wrong passcodes allowed within LOCK_SECONDS, from one device and from all devices together.
LOCK_TRIES = 5
LOCK_TRIES_ALL = 50
LOCK_SECONDS = 300
CACHE_SECONDS = 120
