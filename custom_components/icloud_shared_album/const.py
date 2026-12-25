"""Constants for iCloud Shared Album integration."""

DOMAIN = "icloud_shared_album"

# Configuration keys
CONF_NAME = "name"
CONF_ALBUM_URL = "album_url"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_SLIDESHOW_MODE = "slideshow_mode"
CONF_IMAGE_QUALITY = "image_quality"
CONF_INCLUDE_VIDEOS = "include_videos"
CONF_VIDEO_FREQUENCY = "video_frequency"

# Slideshow modes
MODE_RANDOM = "random"
MODE_SEQUENTIAL = "sequential"

# Image quality options
QUALITY_ORIGINAL = "original"
QUALITY_MEDIUM = "medium"
QUALITY_SMALL = "small"

# Defaults
DEFAULT_SCAN_INTERVAL = 15          # seconds between photo rotations
MIN_SCAN_INTERVAL = 5               # fastest rotation the config flow allows
MAX_SCAN_INTERVAL = 86400           # slowest rotation the config flow allows
DEFAULT_INCLUDE_VIDEOS = False      # videos are opt-in
DEFAULT_VIDEO_FREQUENCY = 0         # every Nth item is a video; 0 = no fixed spacing
MAX_VIDEO_FREQUENCY = 100
DEFAULT_ALBUM_REFRESH_HOURS = 1     # hours between full album metadata refreshes

# Extra state attributes
ATTR_PHOTO_COUNT = "photo_count"
ATTR_VIDEO_COUNT = "video_count"
ATTR_CURRENT_GUID = "current_guid"
ATTR_MEDIA_TYPE = "media_type"
ATTR_VIDEO_URL = "video_url"
ATTR_ROTATION_INTERVAL = "rotation_interval"
ATTR_LAST_CHANGE = "last_change"
ATTR_NEXT_CHANGE = "next_change"

# Media types
MEDIA_TYPE_IMAGE = "image"
MEDIA_TYPE_VIDEO = "video"

# Bundled Lovelace card
CARD_VERSION = "1.3.0"
CARD_FILENAME = "icloud-slideshow-card.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"

# iCloud API
ICLOUD_BASE_HOST = "p101-sharedstreams.icloud.com"
ICLOUD_WEBSTREAM_PATH = "sharedstreams/webstream"
ICLOUD_WEBASSETURLS_PATH = "sharedstreams/webasseturls"

# Derivative keys Apple uses for videos. The playable ones are H.264 MP4s, in
# order of preference; the poster is a still image.
VIDEO_DERIVATIVES = ("720p", "360p")
POSTER_DERIVATIVE = "PosterFrame"
