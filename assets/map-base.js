// Shared base map for the MapLibre pages: counties, neighboring states, main roads and towns,
// all from assets/lens-base.json (U.S. Census Bureau). No outside map tiles, no key.
window.FSLMap = (function () {
  const none = { type: 'FeatureCollection', features: [] };
  const TOWNS = ['Wilmington', 'Newark', 'Middletown', 'Smyrna', 'Dover', 'Milford', 'Lewes', 'Georgetown', 'Seaford', 'Rehoboth Beach'];
  const credit = 'Map: U.S. Census Bureau';
  function style() {
    const src = () => ({ type: 'geojson', data: none, attribution: credit });
    return {
      version: 8,
      sources: { neighbors: src(), counties: src(), roads: src() },
      layers: [
        { id: 'sea', type: 'background', paint: { 'background-color': '#d3e4ea' } },
        { id: 'neighbors', type: 'fill', source: 'neighbors', paint: { 'fill-color': '#eceeec' } },
        { id: 'counties', type: 'fill', source: 'counties', paint: { 'fill-color': '#ffffff' } },
        { id: 'county-lines', type: 'line', source: 'counties', paint: { 'line-color': '#7f979f', 'line-width': 1 } },
        { id: 'roads', type: 'line', source: 'roads', paint: { 'line-color': '#c3cdd0', 'line-width': ['case', ['get', 'big'], 1.6, 0.8] } },
      ],
    };
  }
  const poly = (rings) => ({ type: 'Feature', properties: {}, geometry: { type: 'MultiPolygon', coordinates: rings.map((r) => [r]) } });
  async function fill(map) {
    const res = await fetch('/assets/lens-base.json');
    if (!res.ok) return;
    const b = await res.json();
    const set = (id, features) => map.getSource(id).setData({ type: 'FeatureCollection', features });
    // The Census outlines are clipped to a box around Delaware; carry the land on past its west and north edges.
    const pts = b.nb.flat(), west = Math.min(...pts.map((q) => q[0])), north = Math.max(...pts.map((q) => q[1]));
    const box = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]];
    set('neighbors', [poly(b.nb), poly([box(-90, 30, west, 50)]), poly([box(west, north, -74, 50)]), poly([box(-90, 30, -76.95, 39.05)])]);
    set('counties', b.co.map((c) => poly(c.r)));
    set('roads', b.roads.map((r) => ({ type: 'Feature', properties: { big: !!r[0] }, geometry: { type: 'LineString', coordinates: r[1] } })));
    for (const t of b.T.filter((x) => TOWNS.includes(x[0]))) {
      const el = document.createElement('div');
      el.textContent = t[0];
      el.style.cssText = 'font:600 13px Overpass,Arial,sans-serif;color:#0a2834;text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff;pointer-events:none';
      new maplibregl.Marker({ element: el }).setLngLat([t[2], t[3]]).addTo(map);
    }
  }
  return { style, fill };
})();
