// Line icons (24x24, stroked). Most shapes follow the MIT-licensed Feather icon set.
const ICONS = {
  aperture: '<circle cx="12" cy="12" r="10"/><line x1="14.31" y1="8" x2="20.05" y2="17.94"/><line x1="9.69" y1="8" x2="21.17" y2="8"/><line x1="7.38" y1="12" x2="13.12" y2="2.06"/><line x1="9.69" y1="16" x2="3.95" y2="6.06"/><line x1="14.31" y1="16" x2="2.83" y2="16"/><line x1="16.62" y1="12" x2="10.88" y2="21.94"/>',
  grid: '<rect x="3" y="3" width="7.5" height="7.5" rx="1.6"/><rect x="13.5" y="3" width="7.5" height="7.5" rx="1.6"/><rect x="13.5" y="13.5" width="7.5" height="7.5" rx="1.6"/><rect x="3" y="13.5" width="7.5" height="7.5" rx="1.6"/>',
  share: '<path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/><polyline points="16 6 12 2 8 6"/><line x1="12" y1="2" x2="12" y2="15"/>',
  tray: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  sd: '<path d="M8 2h9a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V7z"/><line x1="9.5" y1="5" x2="9.5" y2="8"/><line x1="12.5" y1="5" x2="12.5" y2="8"/><line x1="15.5" y1="5" x2="15.5" y2="8"/>',
  camera: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  folder: '<path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/>',
  refresh: '<polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  checkCircle: '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>',
  x: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
  chevronRight: '<polyline points="9 18 15 12 9 6"/>',
  chevronLeft: '<polyline points="15 18 9 12 15 6"/>',
  chevronDown: '<polyline points="6 9 12 15 18 9"/>',
  trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/>',
  info: '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/>',
  frame: '<rect x="3" y="3" width="18" height="18" rx="2.5"/><rect x="7" y="7" width="10" height="10" rx="1"/>',
  stitch: '<rect x="4" y="3" width="16" height="8" rx="1.8"/><rect x="4" y="13" width="16" height="8" rx="1.8"/>',
  pin: '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
  search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
  heart: '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78L12 21.23l8.84-8.84a5.5 5.5 0 0 0 0-7.78z"/>',
  comment: '<path d="M20.5 17.2A9.6 9.6 0 1 0 17 20.6l4.2 1.1z"/>',
  repost: '<polyline points="17 2 21 6 17 10"/><path d="M3 12v-2a4 4 0 0 1 4-4h14"/><polyline points="7 22 3 18 7 14"/><path d="M21 12v2a4 4 0 0 1-4 4H3"/>',
  send: '<line x1="22" y1="3" x2="10" y2="13.5"/><polygon points="22 3 2 3 10 13.5 12.5 21.5"/>',
  bookmark: '<path d="M19 21l-7-6-7 6V4a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1z"/>',
  fmt_classic: '<rect x="3" y="3" width="18" height="18" rx="1.5"/><rect x="3" y="8" width="18" height="8" rx="0"/>',
  fmt_postcard: '<rect x="2" y="5" width="20" height="14" rx="1"/><rect x="5" y="8" width="8" height="8" rx="0"/><circle cx="17.5" cy="9.5" r="1.8"/><line x1="15.5" y1="14" x2="19.5" y2="14"/><line x1="15.5" y1="16" x2="19.5" y2="16"/>',
  fmt_instant: '<rect x="4" y="2.5" width="16" height="19" rx="1.2"/><rect x="7" y="5.5" width="10" height="10" rx="0"/>',
  fmt_film: '<rect x="2" y="4" width="20" height="16" rx="1"/><rect x="5" y="8.5" width="14" height="7" rx="0.5"/><line x1="5" y1="6.3" x2="6" y2="6.3"/><line x1="5" y1="17.8" x2="6" y2="17.8"/><line x1="9.5" y1="6.3" x2="10.5" y2="6.3"/><line x1="9.5" y1="17.8" x2="10.5" y2="17.8"/><line x1="14" y1="6.3" x2="15" y2="6.3"/><line x1="14" y1="17.8" x2="15" y2="17.8"/><line x1="18" y1="6.3" x2="19" y2="6.3"/><line x1="18" y1="17.8" x2="19" y2="17.8"/>',
  fmt_slide: '<rect x="3" y="3" width="18" height="18" rx="2.5"/><rect x="6.5" y="8.5" width="11" height="7" rx="1"/>',
  fmt_postage: '<path d="M4 3h2.5a1.5 1.5 0 0 0 3 0h5a1.5 1.5 0 0 0 3 0H20v3.5a1.5 1.5 0 0 0 0 3v5a1.5 1.5 0 0 0 0 3V21h-2.500a1.500 1.500 0 0 0-3 0h-5a1.500 1.500 0 0 0-3 0H4v-3.500a1.500 1.500 0 0 0 0-3v-5a1.500 1.500 0 0 0 0-3z"/><rect x="8" y="7.5" width="8" height="9" rx="0"/>',
  fmt_gallery: '<rect x="3" y="2.5" width="18" height="14.5" rx="0"/><rect x="7" y="6" width="10" height="7.5" rx="0"/><line x1="9" y1="21" x2="15" y2="21"/>',
  fmt_album: '<rect x="3" y="3" width="18" height="18" rx="1.5"/><rect x="7" y="8" width="10" height="8" rx="0"/><path d="M5.5 10V6.500H9M15 6.500h3.500V10M18.500 14v3.500H15M9 17.500H5.500V14"/>',
  undo: '<polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>',
  plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
  minus: '<line x1="5" y1="12" x2="19" y2="12"/>',
  more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
  handle: '<line x1="5" y1="9" x2="19" y2="9"/><line x1="5" y1="15" x2="19" y2="15"/>',
  eye: '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
  external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="2.5"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
  type: '<polyline points="4 7 4 4 20 4 20 7"/><line x1="9" y1="20" x2="15" y2="20"/><line x1="12" y1="4" x2="12" y2="20"/>',
  clock: '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
  alert: '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  arrowRight: '<line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/>',
  globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
  sun: '<circle cx="12" cy="12" r="4.5"/><line x1="12" y1="1.5" x2="12" y2="3.5"/><line x1="12" y1="20.5" x2="12" y2="22.5"/><line x1="4.6" y1="4.6" x2="6" y2="6"/><line x1="18" y1="18" x2="19.4" y2="19.4"/><line x1="1.5" y1="12" x2="3.5" y2="12"/><line x1="20.5" y1="12" x2="22.5" y2="12"/><line x1="4.6" y1="19.4" x2="6" y2="18"/><line x1="18" y1="6" x2="19.4" y2="4.6"/>',
  layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
  sidebar: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><line x1="9.5" y1="4" x2="9.5" y2="20"/>',
  compare: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><line x1="12" y1="2" x2="12" y2="22"/><path d="M12 4h6.5A2.5 2.5 0 0 1 21 6.5v11a2.5 2.5 0 0 1-2.5 2.5H12z" fill="currentColor" stroke="none" opacity=".35"/>',
  help: '<circle cx="12" cy="12" r="10"/><path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  paste: '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><rect x="8" y="2" width="8" height="4" rx="1"/>',
  crop: '<path d="M6.13 1L6 16a2 2 0 0 0 2 2h15"/><path d="M1 6.13L16 6a2 2 0 0 1 2 2v15"/>',
  rotate: '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
  pipette: '<path d="m2 22 1-1h3l9-9"/><path d="M3 21v-3l9-9"/><path d="m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4.4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3l.4.4Z"/>',
  flag: '<path d="M5 22V4"/><path d="M5 4c4-2.500 7 2.500 14 0v11c-7 2.500-10-2.500-14 0"/>',
  todo: '<polyline points="3 6 4.500 7.500 7 4.500"/><polyline points="3 12.500 4.500 14 7 11"/><line x1="11" y1="6" x2="21" y2="6"/><line x1="11" y1="12.500" x2="21" y2="12.500"/><line x1="11" y1="19" x2="21" y2="19"/><line x1="4" y1="19" x2="6" y2="19"/>',
  level: '<line x1="2" y1="12" x2="22" y2="12"/><path d="M8 12a4 4 0 0 0 8 0"/>',
  wand: '<path d="M4 20L15 9"/><path d="M17.500 3v4M15.500 5h4"/><path d="M20 12v3M18.500 13.500h3"/><path d="M9.500 3v3M8 4.500h3"/>',
  mask: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="12" cy="12" r="4.2" stroke-dasharray="2.6 2.6"/>',
  person: '<circle cx="12" cy="8" r="4"/><path d="M4.5 21a7.5 7.5 0 0 1 15 0"/>',
  backdrop: '<rect x="3" y="3" width="18" height="18" rx="2.5"/><circle cx="12" cy="10.500" r="2.800"/><path d="M6.500 21a5.500 5.500 0 0 1 11 0"/><path d="M3 9l5-6M3 15l4.500-5.400M16 3l-1.500 1.800M21 5l-4 4.800M21 11l-3.500 4.200"/>',
  linear: '<rect x="3" y="3" width="18" height="18" rx="2.5"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="3" y1="13" x2="21" y2="13" stroke-dasharray="3 2.4"/><line x1="3" y1="17" x2="21" y2="17" stroke-dasharray="1 3"/>',
  radial: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4" stroke-dasharray="2.500 2.500"/>',
  brush: '<path d="M20.500 3.500c-1.400-1.400-3.500 0-4.800 1.200L8.500 12l3.500 3.500 7.300-7.200c1.200-1.300 2.600-3.400 1.200-4.800z"/><path d="M8.500 12c-3 0-4 2-4 4.200 0 1.800-1 2.800-2 3.300 3.500 1.500 9.500 1 9.500-4"/>',
  invert: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
  surround: '<rect x="2.500" y="3.500" width="19" height="17" rx="2.500"/><rect x="7" y="8" width="10" height="8" rx="0.500" fill="currentColor"/>',
  sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
};

const ICON_TEMPLATES = new Map();   // parsed once per name, then cloned (parsing markup per call is slow)

function icon(name, cls) {
  let tpl = ICON_TEMPLATES.get(name);
  if (!tpl) {
    tpl = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    tpl.setAttribute('viewBox', '0 0 24 24');
    tpl.innerHTML = ICONS[name] || '';
    ICON_TEMPLATES.set(name, tpl);
  }
  const svg = tpl.cloneNode(true);
  svg.setAttribute('class', 'icon' + (cls ? ' ' + cls : ''));
  return svg;
}
