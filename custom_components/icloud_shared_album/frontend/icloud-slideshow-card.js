/**
 * iCloud Slideshow Card
 *
 * Renders the rotating camera image with a thin progress bar showing how long
 * is left before the next photo, and a fullscreen mode that keeps rotating.
 * When the album item is a video, it plays muted over its still frame.
 *
 * Shipped with the icloud_shared_album integration and registered
 * automatically — no Lovelace resource entry needed.
 */

const CARD_VERSION = "1.4.1";
const CARD_TAG = "icloud-slideshow-card";

const DEFAULTS = {
  fit: "cover",
  aspect_ratio: "16:9",
  show_progress: true,
  progress_position: "bottom",
  progress_height: 4,
  transition: 700,
  tap_action: "fullscreen",
};

const TEMPLATE = `
  <style>
    :host { display: block; }
    ha-card { overflow: hidden; position: relative; }
    .frame {
      position: relative;
      width: 100%;
      aspect-ratio: var(--ics-ratio, 16 / 9);
      background: #000;
      overflow: hidden;
    }
    .frame.tappable { cursor: pointer; }
    .layer {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      object-fit: var(--ics-fit, cover);
      opacity: 0;
      transition: opacity var(--ics-transition, 700ms) ease-in-out;
    }
    .layer.show { opacity: 1; }
    .progress {
      position: absolute;
      left: 0;
      right: 0;
      height: var(--ics-progress-height, 4px);
      background: rgba(0, 0, 0, 0.35);
      box-shadow: inset 0 0 0 9999px rgba(255, 255, 255, 0.12);
      pointer-events: none;
      z-index: 1;
      will-change: transform;
    }
    .progress.bottom { bottom: 0; }
    .progress.top { top: 0; }
    .progress[hidden] { display: none; }
    .bar {
      height: 100%;
      width: 0%;
      background: var(--ics-progress-color, var(--primary-color, #03a9f4));
    }
    .message {
      position: absolute;
      inset: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 16px;
      text-align: center;
      color: var(--primary-text-color, #fff);
      background: var(--card-background-color, #111);
      font-family: var(--paper-font-body1_-_font-family, sans-serif);
    }
    .message[hidden] { display: none; }
    /* Fullscreen: fill the screen and letterbox instead of cropping. */
    .frame:fullscreen,
    .frame:-webkit-full-screen {
      aspect-ratio: auto;
      width: 100vw;
      height: 100vh;
    }
    .frame:fullscreen .layer,
    .frame:-webkit-full-screen .layer { object-fit: contain; }
  </style>
  <ha-card>
    <div class="frame" id="frame">
      <img class="layer" id="layer-a" alt="">
      <img class="layer" id="layer-b" alt="">
      <video class="layer" id="video" muted loop playsinline></video>
      <div class="progress" id="progress"><div class="bar" id="bar"></div></div>
      <div class="message" id="message" hidden></div>
    </div>
  </ha-card>
`;

class ICloudSlideshowCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._built = false;
    this._raf = null;
    this._src = null;
    this._front = null;
    this._videoUrl = null;
    this._videoTimer = null;
    this._onVisibility = () => this._syncVideo();
    this._windowStart = null;
    this._windowEnd = null;
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass.states || {}).find(
      (id) =>
        id.startsWith("camera.") &&
        hass.states[id].attributes.rotation_interval !== undefined
    );
    return { entity: entity || "camera.icloud_shared_album" };
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("You need to define an entity");
    }
    if (!config.entity.startsWith("camera.")) {
      throw new Error("Entity must be a camera");
    }
    this._config = { ...DEFAULTS, ...config };
    this._build();
    this._applyStyle();
    if (this._hass) this._render();
  }

  getCardSize() {
    return 6;
  }

  set hass(hass) {
    this._hass = hass;
    if (this._built) this._render();
  }

  connectedCallback() {
    this._startTicking();
    document.addEventListener("visibilitychange", this._onVisibility);
    this._syncVideo();
  }

  disconnectedCallback() {
    this._stopTicking();
    document.removeEventListener("visibilitychange", this._onVisibility);
    this._syncVideo();
  }

  // ------------------------------------------------------------------
  // DOM
  // ------------------------------------------------------------------

  _build() {
    if (this._built) return;
    this.shadowRoot.innerHTML = TEMPLATE;
    const $ = (id) => this.shadowRoot.getElementById(id);
    this._frame = $("frame");
    this._a = $("layer-a");
    this._b = $("layer-b");
    this._video = $("video");
    // The muted attribute is ignored on markup inserted by script, and
    // browsers only allow autoplay when the property is set.
    this._video.muted = true;
    // Only cover the still frame once frames are actually being drawn.
    this._video.addEventListener("playing", () => {
      if (this._video.hasAttribute("src")) this._video.classList.add("show");
    });
    this._video.addEventListener("error", () => this._unloadVideo());
    this._progress = $("progress");
    this._bar = $("bar");
    this._message = $("message");
    this._frame.addEventListener("click", () => this._onTap());
    this._built = true;
    this._startTicking();
  }

  _applyStyle() {
    const c = this._config;
    this.style.setProperty("--ics-ratio", this._parseRatio(c.aspect_ratio));
    this.style.setProperty("--ics-fit", c.fit);
    this.style.setProperty("--ics-transition", `${c.transition}ms`);
    this.style.setProperty("--ics-progress-height", `${c.progress_height}px`);
    if (c.progress_color) {
      this.style.setProperty("--ics-progress-color", c.progress_color);
    }
    this._progress.className = `progress ${
      c.progress_position === "top" ? "top" : "bottom"
    }`;
    this._progress.hidden = c.show_progress === false;

    // Some Android kiosk browsers draw video above everything on the page,
    // whatever its z-index. Keep the video clear of the progress bar instead.
    const barHeight = this._progress.hidden ? 0 : Number(c.progress_height) || 0;
    this._video.style.height = `calc(100% - ${barHeight}px)`;
    this._video.style.top = c.progress_position === "top" ? `${barHeight}px` : "0";
    this._frame.classList.toggle("tappable", c.tap_action !== "none");
  }

  _parseRatio(ratio) {
    if (typeof ratio === "number") return String(ratio);
    const match = String(ratio || "").match(/^\s*(\d*\.?\d+)\s*[:/]\s*(\d*\.?\d+)\s*$/);
    return match ? `${match[1]} / ${match[2]}` : "16 / 9";
  }

  // ------------------------------------------------------------------
  // State
  // ------------------------------------------------------------------

  _render() {
    const stateObj = this._hass.states[this._config.entity];

    if (!stateObj) {
      this._showMessage(`Entity not found: ${this._config.entity}`);
      return;
    }
    if (stateObj.state === "unavailable") {
      this._showMessage("Slideshow unavailable");
      return;
    }

    const picture = stateObj.attributes.entity_picture;
    if (!picture) {
      this._showMessage("Waiting for the first photo…");
      return;
    }

    this._showMessage(null);

    const changed = picture !== this._src;
    if (changed) this._swap(picture, stateObj.attributes.video_url || null);
    this._syncTiming(stateObj.attributes, changed);
  }

  _showMessage(text) {
    this._message.hidden = !text;
    if (text) this._message.textContent = text;
  }

  _swap(src, videoUrl) {
    this._src = src;
    const incoming = this._front === this._a ? this._b : this._a;
    const outgoing = this._front;

    incoming.onload = () => {
      incoming.classList.add("show");
      if (outgoing && outgoing !== incoming) outgoing.classList.remove("show");
      this._front = incoming;
      this._setVideo(videoUrl);
    };
    incoming.onerror = () => {
      // Keep the previous photo on screen rather than flashing a broken image.
      incoming.onload = null;
      this._setVideo(videoUrl);
    };
    incoming.src = src;
  }

  // ------------------------------------------------------------------
  // Video
  // ------------------------------------------------------------------

  _setVideo(url) {
    // The picture URL also changes when Home Assistant renews its access
    // token, so don't restart a video that is already the current one.
    if (url === this._videoUrl) return;
    this._videoUrl = url;
    this._syncVideo();
  }

  /**
   * Make the <video> element match the current item.
   *
   * Nothing is loaded while the page is hidden or the card is detached, so a
   * kiosk with its screen off doesn't keep streaming.
   */
  _syncVideo() {
    if (!this._video) return;
    clearTimeout(this._videoTimer);

    const start = () => {
      this._unloadVideo();
      const url = this._videoUrl;
      if (!url || document.hidden || !this.isConnected) return;
      this._video.src = url;
      this._video.play().catch(() => {
        // Blocked or unplayable: leave the still frame up until the next item.
        if (this._video.getAttribute("src") === url) this._unloadVideo();
      });
    };

    if (this._video.classList.contains("show") && !document.hidden && this.isConnected) {
      // Let the outgoing video fade before its frames are thrown away.
      this._video.classList.remove("show");
      this._videoTimer = setTimeout(start, Number(this._config.transition) || 0);
    } else {
      start();
    }
  }

  /** Hide the video and release its decoder and buffers. */
  _unloadVideo() {
    this._video.classList.remove("show");
    if (!this._video.hasAttribute("src")) return;
    this._video.pause();
    this._video.removeAttribute("src");
    this._video.load();
  }

  /**
   * Work out the window the progress bar spans.
   *
   * On an actual photo change we anchor to the browser clock so the bar stays
   * accurate even if the HA host and this device disagree about the time; on
   * first paint we fall back to the timestamps the entity reports.
   */
  _syncTiming(attrs, changed) {
    const interval = Number(attrs.rotation_interval);
    if (!interval || interval <= 0) {
      this._windowStart = this._windowEnd = null;
      return;
    }

    if (changed || this._windowStart === null) {
      const start = Date.parse(attrs.last_change || "");
      const end = Date.parse(attrs.next_change || "");
      if (!changed && !Number.isNaN(start) && !Number.isNaN(end) && end > start) {
        this._windowStart = start;
        this._windowEnd = end;
      } else {
        this._windowStart = Date.now();
        this._windowEnd = this._windowStart + interval * 1000;
      }
    }
  }

  // ------------------------------------------------------------------
  // Progress bar
  // ------------------------------------------------------------------

  _startTicking() {
    if (this._raf !== null || !this._built) return;
    const tick = () => {
      this._paint();
      this._raf = requestAnimationFrame(tick);
    };
    this._raf = requestAnimationFrame(tick);
  }

  _stopTicking() {
    if (this._raf !== null) {
      cancelAnimationFrame(this._raf);
      this._raf = null;
    }
  }

  _paint() {
    if (!this._bar || this._windowStart === null || this._windowEnd === null) return;
    const span = this._windowEnd - this._windowStart;
    if (span <= 0) return;
    const progress = Math.min(1, Math.max(0, (Date.now() - this._windowStart) / span));
    this._bar.style.width = `${(progress * 100).toFixed(2)}%`;
  }

  // ------------------------------------------------------------------
  // Interaction
  // ------------------------------------------------------------------

  _onTap() {
    const action = this._config.tap_action;
    if (action === "none") return;
    if (action === "more-info") {
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          detail: { entityId: this._config.entity },
          bubbles: true,
          composed: true,
        })
      );
      return;
    }
    this._toggleFullscreen();
  }

  _toggleFullscreen() {
    const active = document.fullscreenElement || document.webkitFullscreenElement;
    if (active) {
      const exit = document.exitFullscreen || document.webkitExitFullscreen;
      if (exit) exit.call(document);
      return;
    }
    const request =
      this._frame.requestFullscreen || this._frame.webkitRequestFullscreen;
    if (request) request.call(this._frame);
  }
}

const defineCard = () => {
  if (customElements.get(CARD_TAG)) return;
  customElements.define(CARD_TAG, ICloudSlideshowCard);

  window.customCards = window.customCards || [];
  window.customCards.push({
    type: CARD_TAG,
    name: "iCloud Slideshow",
    description:
      "Photo slideshow with a rotation progress bar and a fullscreen view that keeps rotating.",
    documentationURL: "https://github.com/Stephonomon/icloud_slideshow_hacs#lovelace-dashboard",
  });

  console.info(
    `%c ICLOUD-SLIDESHOW-CARD %c ${CARD_VERSION} `,
    "color:#fff;background:#3a7bd5;font-weight:700",
    "color:#3a7bd5;background:#fff;font-weight:700"
  );
};

// Home Assistant's frontend (2026.9+) replaces window.customElements with a
// scoped-registry wrapper while its app bundle boots. This module is loaded
// via extra_module_url and is small enough to execute *before* that swap, in
// which case a define() here lands in the native registry and the wrapper
// never sees it — the dashboard then reports "Custom element doesn't exist".
// The <home-assistant> root element is always defined after the wrapper is
// installed, so wait for it before defining ours.
if (customElements.get("home-assistant")) {
  defineCard();
} else {
  customElements.whenDefined("home-assistant").then(defineCard);
}
