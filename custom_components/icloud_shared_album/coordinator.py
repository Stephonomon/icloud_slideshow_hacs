"""DataUpdateCoordinator for iCloud Shared Album."""
from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ICloudSharedAlbumAPI, is_video
from .const import (
    ATTR_CURRENT_GUID,
    ATTR_LAST_CHANGE,
    ATTR_MEDIA_TYPE,
    ATTR_NEXT_CHANGE,
    ATTR_PHOTO_COUNT,
    ATTR_ROTATION_INTERVAL,
    ATTR_VIDEO_COUNT,
    ATTR_VIDEO_URL,
    CONF_IMAGE_QUALITY,
    CONF_INCLUDE_VIDEOS,
    CONF_SCAN_INTERVAL,
    CONF_SLIDESHOW_MODE,
    CONF_VIDEO_FREQUENCY,
    DEFAULT_ALBUM_REFRESH_HOURS,
    DEFAULT_INCLUDE_VIDEOS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VIDEO_FREQUENCY,
    DOMAIN,
    MEDIA_TYPE_IMAGE,
    MEDIA_TYPE_VIDEO,
    MODE_RANDOM,
    MODE_SEQUENTIAL,
    QUALITY_ORIGINAL,
)

_LOGGER = logging.getLogger(__name__)


class ICloudAlbumCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Manages periodic image rotation from an iCloud shared album."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._entry = entry
        self._api = ICloudSharedAlbumAPI(
            async_get_clientsession(hass),
            entry.data["token"],
        )

        scan_interval = self._get_option(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=scan_interval),
        )

        # Album metadata cache
        self._photos: list[dict[str, Any]] = []
        self._video_count: int = 0
        self._last_album_refresh: float | None = None

        # Slideshow state
        self._seq_index: dict[str, int] = {}
        self._items_since_video: int = 0
        self._last_guid: str | None = None

        # Current frame
        self.current_image: bytes | None = None
        # Bumped on every successful rotation so the entity picture URL changes
        self.image_revision: int = 0
        self.last_change: datetime | None = None

    # ------------------------------------------------------------------
    # DataUpdateCoordinator interface
    # ------------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        """Rotate to the next image and return metadata."""
        try:
            await self._maybe_refresh_album()

            if not self._photos:
                raise UpdateFailed("iCloud album contains no images")

            photo = self._next_photo()
            video_url: str | None = None

            if is_video(photo):
                # The still frame is the camera image; the card plays the
                # video over it. If only the video URL is missing, the still
                # frame is shown like any other photo.
                cdn_url, video_url = await self._api.async_get_video_urls(photo)
            else:
                quality = self._get_option(CONF_IMAGE_QUALITY, QUALITY_ORIGINAL)
                cdn_url = await self._api.async_get_asset_url(photo, quality)

            if not cdn_url:
                raise UpdateFailed("Could not obtain a signed CDN URL for photo")

            image_bytes = await self._api.async_download_image(cdn_url)
            if not image_bytes:
                raise UpdateFailed("Image download returned no data")

            self.current_image = image_bytes
            self._last_guid = photo.get("photoGuid")
            self.image_revision += 1
            self.last_change = dt_util.utcnow()

            return {
                ATTR_PHOTO_COUNT: len(self._photos) - self._video_count,
                ATTR_VIDEO_COUNT: self._video_count,
                ATTR_CURRENT_GUID: self._last_guid,
                ATTR_MEDIA_TYPE: MEDIA_TYPE_VIDEO if video_url else MEDIA_TYPE_IMAGE,
                ATTR_VIDEO_URL: video_url,
                ATTR_ROTATION_INTERVAL: self.scan_interval,
                ATTR_LAST_CHANGE: self.last_change.isoformat(),
                ATTR_NEXT_CHANGE: (
                    self.last_change + timedelta(seconds=self.scan_interval)
                ).isoformat(),
            }

        except UpdateFailed:
            raise
        except Exception as exc:
            raise UpdateFailed(f"Unexpected error fetching iCloud image: {exc}") from exc

    # ------------------------------------------------------------------
    # Options helpers
    # ------------------------------------------------------------------

    def _get_option(self, key: str, default: Any) -> Any:
        """Return the current option value, preferring options over data."""
        return self._entry.options.get(key, self._entry.data.get(key, default))

    @property
    def scan_interval(self) -> int:
        """Seconds between photo rotations."""
        return int(self._get_option(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))

    def update_scan_interval(self) -> None:
        """Update the polling interval from current options (call after reload)."""
        self.update_interval = timedelta(seconds=self.scan_interval)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _maybe_refresh_album(self) -> None:
        """Re-fetch album metadata when the cache is stale."""
        refresh_seconds = DEFAULT_ALBUM_REFRESH_HOURS * 3600
        now = time.monotonic()
        if (
            self._last_album_refresh is None
            or (now - self._last_album_refresh) >= refresh_seconds
        ):
            _LOGGER.debug("Refreshing iCloud album metadata for %s", self._entry.title)
            self._photos = await self._api.async_get_album(
                self._get_option(CONF_INCLUDE_VIDEOS, DEFAULT_INCLUDE_VIDEOS)
            )
            self._video_count = sum(is_video(p) for p in self._photos)
            self._last_album_refresh = now
            self._seq_index = {}
            _LOGGER.info(
                "iCloud album refreshed: %d items available", len(self._photos)
            )

    def _next_photo(self) -> dict[str, Any]:
        """Pick the next item, spacing videos out if a frequency is set."""
        frequency = int(
            self._get_option(CONF_VIDEO_FREQUENCY, DEFAULT_VIDEO_FREQUENCY)
        )

        # Spacing only makes sense when there are both photos and videos
        if frequency <= 0 or not 0 < self._video_count < len(self._photos):
            return self._pick(self._photos, "all")

        # Count picks rather than successful downloads, so a video that fails
        # to load doesn't hold up the photos behind it.
        if self._items_since_video >= frequency - 1:
            self._items_since_video = 0
            return self._pick([p for p in self._photos if is_video(p)], "videos")

        self._items_since_video += 1
        return self._pick([p for p in self._photos if not is_video(p)], "photos")

    def _pick(self, items: list[dict[str, Any]], pool: str) -> dict[str, Any]:
        """Pick from a pool of items according to the slideshow mode."""
        mode = self._get_option(CONF_SLIDESHOW_MODE, MODE_RANDOM)

        if mode == MODE_SEQUENTIAL:
            index = self._seq_index.get(pool, 0)
            self._seq_index[pool] = index + 1
            return items[index % len(items)]

        # Random mode — avoid immediate repeat when there are multiple items
        if len(items) > 1 and self._last_guid:
            candidates = [p for p in items if p.get("photoGuid") != self._last_guid]
            if candidates:
                return random.choice(candidates)

        return random.choice(items)
