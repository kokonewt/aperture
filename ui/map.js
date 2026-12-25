// Minimal slippy map: drag to pan, wheel / double-click to zoom, click to drop a pin.
// Uses the same Google tile server the previous map widget used.
class SlippyMap {
  constructor(el, { interactive = true, onPick = null, lang = 'en', layer = 'm' } = {}) {
    this.el = el;
    this.interactive = interactive;
    this.onPick = onPick;
    this.lang = lang;
    this.layer = layer;
    this.lat = 35.6762;
    this.lon = 139.6503;
    this.zoom = 4;
    this.pin = null;
    this.tiles = new Map();
    el.classList.add('map');
    if (!interactive) el.classList.add('static');
    this.tilesEl = document.createElement('div');
    this.tilesEl.className = 'map-tiles';
    this.pinEl = document.createElement('div');
    this.pinEl.className = 'map-pin';
    this.pinEl.append(icon('pin'));
    const attrib = document.createElement('div');
    attrib.className = 'map-attrib';
    attrib.textContent = 'Map data \u00a9 Google';
    el.append(this.tilesEl, this.pinEl, attrib);
    if (interactive) this._bind();
    this._observer = new ResizeObserver(() => this.render());
    this._observer.observe(el);
  }

  static project(lat, lon, z) {
    const size = 256 * 2 ** z;
    const rad = Math.max(-85.05, Math.min(85.05, lat)) * Math.PI / 180;
    return [(lon + 180) / 360 * size, (1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2 * size];
  }

  static unproject(x, y, z) {
    const size = 256 * 2 ** z;
    const n = Math.PI - 2 * Math.PI * y / size;
    let lon = x / size * 360 - 180;
    lon = ((lon + 540) % 360) - 180;
    return [180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))), lon];
  }

  setView(lat, lon, zoom = this.zoom) {
    this.lat = lat; this.lon = lon; this.zoom = Math.max(2, Math.min(20, Math.round(zoom)));
    this.render();
  }

  setPin(lat, lon) {
    this.pin = (lat == null || lon == null) ? null : [lat, lon];
    this.pinEl.classList.toggle('on', !!this.pin);
    if (this.pin) { this.pinEl.style.animation = 'none'; void this.pinEl.offsetWidth; this.pinEl.style.animation = ''; }
    this.render();
  }

  setLayer(layer) {
    this.layer = layer;
    this.tiles.forEach(img => img.remove());
    this.tiles.clear();
    this.render();
  }

  destroy() { this._observer.disconnect(); }

  tileUrl(x, y, z) {
    return `https://mt${(x + y) % 4}.google.com/vt/lyrs=${this.layer}&hl=${this.lang}&x=${x}&y=${y}&z=${z}`;
  }

  render() {
    const w = this.el.clientWidth, h = this.el.clientHeight;
    if (!w || !h) return;
    const z = this.zoom, n = 2 ** z;
    const [cx, cy] = SlippyMap.project(this.lat, this.lon, z);
    // Whole-pixel origin: fractional offsets leave hairline seams between tiles.
    const left = Math.round(cx - w / 2), top = Math.round(cy - h / 2);
    const needed = new Set();
    for (let x = Math.floor(left / 256); x <= Math.floor((left + w) / 256); x++) {
      for (let y = Math.floor(top / 256); y <= Math.floor((top + h) / 256); y++) {
        if (y < 0 || y >= n) continue;
        const key = `${z}/${x}/${y}`;
        needed.add(key);
        let img = this.tiles.get(key);
        if (!img) {
          img = new Image();
          img.className = 'map-tile';
          img.draggable = false;
          img.src = this.tileUrl(((x % n) + n) % n, y, z);
          this.tilesEl.append(img);
          this.tiles.set(key, img);
        }
        img.style.transform = `translate(${x * 256 - left}px, ${y * 256 - top}px)`;
      }
    }
    for (const [key, img] of this.tiles) {
      if (!needed.has(key)) { img.remove(); this.tiles.delete(key); }
    }
    if (this.pin) {
      let [px, py] = SlippyMap.project(this.pin[0], this.pin[1], z);
      const world = 256 * n;
      while (px - left < -world / 2) px += world;   // nearest copy of the world
      while (px - left > world / 2) px -= world;
      this.pinEl.style.transform = `translate(${px - left}px, ${py - top}px)`;
    }
  }

  _pointToLatLon(clientX, clientY) {
    const rect = this.el.getBoundingClientRect();
    const [cx, cy] = SlippyMap.project(this.lat, this.lon, this.zoom);
    return SlippyMap.unproject(cx - rect.width / 2 + (clientX - rect.left), cy - rect.height / 2 + (clientY - rect.top), this.zoom);
  }

  _zoomAt(clientX, clientY, delta) {
    const target = Math.max(2, Math.min(20, this.zoom + delta));
    if (target === this.zoom) return;
    const rect = this.el.getBoundingClientRect();
    const ox = clientX - rect.left - rect.width / 2, oy = clientY - rect.top - rect.height / 2;
    const [lat, lon] = this._pointToLatLon(clientX, clientY);
    const [px, py] = SlippyMap.project(lat, lon, target);
    [this.lat, this.lon] = SlippyMap.unproject(px - ox, py - oy, target);
    this.zoom = target;
    this.render();
  }

  zoomBy(delta) {
    const rect = this.el.getBoundingClientRect();
    this._zoomAt(rect.left + rect.width / 2, rect.top + rect.height / 2, delta);
  }

  _bind() {
    let drag = null;
    this.el.addEventListener('pointerdown', e => {
      if (e.button !== 0 || e.target.closest('.map-search, .map-controls, .map-coords')) return;
      const [cx, cy] = SlippyMap.project(this.lat, this.lon, this.zoom);
      drag = { x: e.clientX, y: e.clientY, cx, cy, moved: false };
      this.el.setPointerCapture(e.pointerId);
    });
    this.el.addEventListener('pointermove', e => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) < 4) return;
      drag.moved = true;
      this.el.classList.add('dragging');
      [this.lat, this.lon] = SlippyMap.unproject(drag.cx - dx, drag.cy - dy, this.zoom);
      this.render();
    });
    this.el.addEventListener('pointerup', e => {
      if (!drag) return;
      const wasClick = !drag.moved;
      drag = null;
      this.el.classList.remove('dragging');
      if (wasClick && this.onPick) {
        const [lat, lon] = this._pointToLatLon(e.clientX, e.clientY);
        this.setPin(lat, lon);
        this.onPick(lat, lon);
      }
    });
    this.el.addEventListener('wheel', e => {
      e.preventDefault();
      const now = performance.now();
      if (this._lastWheel && now - this._lastWheel < 120) return;  // one zoom step per notch burst
      this._lastWheel = now;
      this._zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1 : -1);
    }, { passive: false });
    this.el.addEventListener('dblclick', e => {
      if (e.target.closest('.map-search, .map-controls, .map-coords')) return;
      this._zoomAt(e.clientX, e.clientY, 1);
    });
  }
}
