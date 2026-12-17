const stone = [
  ['#e4d9a5', '#ab966b', '#776459'],
  ['#cec292', '#a28d68', '#685363'],
  ['#dace9b', '#a18367', '#796267'],
  ['#bbaa7d', '#8b735e', '#5f4c60'],
  ['#efe2b0', '#b99d76', '#89715c'],
];
const frame = ['#80976e', '#597968', '#3d5d54'];
const portal = ['#101c21', '#202d31', '#18252c'];
const obsidian = ['#694687', '#4d365d', '#342345'];

function stylePiece(element, className, properties) {
  const piece = document.createElement('span');
  piece.className = `scene-piece ${className}`;
  for (const [name, value] of Object.entries(properties)) {
    piece.style.setProperty(`--${name}`, value);
  }
  element.append(piece);
  return piece;
}

// Project square tiles onto the two visible sides and top of each CSS block.
function paintWorld(scene, tile, originX, originY, layers) {
  layers.sort((a, b) => a.x + a.y - b.x - b.y || a.z - b.z);
  for (const block of layers) {
    const [top, sideA, sideB] = block.color;
    const x = originX + (block.x - block.y) * tile - tile;
    const y = originY + (block.x + block.y) * tile / 2 - block.z;
    const piece = stylePiece(scene, `voxel ${block.kind ?? ''}`, {
      x, y, tile, depth: block.depth, top, 'side-a': sideA, 'side-b': sideB,
    });
    for (const side of ['left', 'right', 'top']) {
      const face = document.createElement('i');
      face.className = `face-${side}`;
      piece.append(face);
    }
  }
}

function portalBlocks(start, lift, depth) {
  const layers = [];
  for (let row = 0; row < 5; row++) {
    for (let column = 0; column < 5; column++) {
      const edge = row === 0 || row === 4 || column === 0 || column === 4;
      const corner = (row === 0 || row === 4) && (column === 0 || column === 4);
      if (corner) continue;
      layers.push({
        x: start + column,
        y: start + row,
        z: edge ? lift : lift - 3,
        depth: edge ? depth : 2,
        kind: edge ? 'frame' : 'portal-water',
        color: edge ? frame : portal,
      });
    }
  }
  return layers;
}

function terrain(radius, depth, jaggedness) {
  const layers = [];
  for (let y = 0; y <= radius * 2; y++) {
    for (let x = 0; x <= radius * 2; x++) {
      const noise = (x * 29 + y * 19 + x * y * 7) % 23;
      const distance = Math.hypot(x - radius, y - radius);
      if (distance > radius + .45 + (noise % 5) / 8) continue;
      layers.push({
        x, y, z: 0,
        depth: Math.round(depth + (radius - distance) * 4 + (noise % 6) * jaggedness),
        color: stone[noise % stone.length],
      });
    }
  }
  return layers;
}

const hero = document.querySelector('[data-scene="hero"]');
for (let i = 0; i < 62; i++) {
  stylePiece(hero, `star ${i % 9 === 0 ? 'bright' : ''}`, {
    x: (i * 83 + i * i * 11 + 7) % 636,
    y: (i * 137 + i * i * 13 + 16) % 321,
    size: i % 9 === 0 ? 4 : i % 7 === 0 ? 2.5 : 1.5,
    'star-color': ['#d9baff', '#8f5cb7', '#e8e4b3'][i % 3],
    alpha: .24 + (i % 5) * .14,
  });
}
paintWorld(hero, 9, 91, 109, terrain(1, 8, 2));
paintWorld(hero, 7, 521, 52, terrain(1, 5, 2));
paintWorld(hero, 6, 557, 183, terrain(1, 7, 1));

const mainIsland = terrain(6, 31, 6);
mainIsland.push(...portalBlocks(4, 8, 8));
for (const [x, y, z] of [[2, 5, 24], [3, 3, 35], [5, 2, 20], [8, 2, 25], [10, 4, 16], [3, 8, 13]]) {
  mainIsland.push({ x, y, z, depth: z, color: obsidian });
}
paintWorld(hero, 16, 336, 42, mainIsland);
for (const [x, y, size] of [[248, 135, 17], [404, 145, 16], [322, 209, 22], [486, 142, 11], [92, 119, 9]]) {
  stylePiece(hero, 'spires', { x, y: y - size * 1.5, size });
}

const hub = document.querySelector('[data-scene="hub"]');
paintWorld(hub, 12, 110, 15, [...terrain(3, 16, 3), ...portalBlocks(1, 7, 7)]);

const organizations = [
  ['Nova Labs', 2, 8], ['Byte Forge', 0, 5], ['Map Foundry', 1, 4],
  ['Build Guild', 3, 2], ['Open Terrains', 0, 7], ['Cache Works', 1, 3],
  ['Layer Nine', 2, 6], ['Night Tools', 0, 4], ['Branch House', 1, 2],
  ['Pixel Commons', 0, 9],
];

const moreOrganizations = [
  ['Render Crew', 1, 7], ['Code Orchard', 2, 1], ['Patch Garden', 0, 3],
  ['Graph Studio', 0, 2], ['Stack Assembly', 1, 5], ['Build Creek', 1, 2],
  ['Quartz Tools', 0, 6], ['Signal Commons', 2, 4],
];

function orgBadge([name, open, merged]) {
  const card = document.createElement('article');
  card.className = 'org-badge';
  card.innerHTML = '<h3></h3><p class="pr-counts"><span class="open"></span><span aria-hidden="true">·</span><span class="merged"></span></p>';
  card.querySelector('h3').textContent = name;
  card.querySelector('.open').textContent = `${open} open`;
  card.querySelector('.merged').textContent = `${merged} merged`;
  return card;
}

const map = document.querySelector('.org-map');
const extraOrgs = document.createElement('div');
extraOrgs.id = 'extra-orgs';
extraOrgs.className = 'extra-orgs';
extraOrgs.hidden = true;
extraOrgs.append(...moreOrganizations.map(orgBadge));
map.append(...organizations.map(orgBadge), extraOrgs);

const toggle = document.querySelector('.expand-map');
const total = document.querySelector('.org-total');
total.textContent = `${organizations.length} organizations`;

toggle.addEventListener('click', () => {
  const expanded = extraOrgs.hidden;
  extraOrgs.hidden = !expanded;
  toggle.setAttribute('aria-expanded', String(expanded));
  toggle.firstChild.textContent = expanded ? 'Show fewer sample orgs ' : 'Show 8 more sample orgs ';
  toggle.lastElementChild.textContent = expanded ? '−' : '+';
  const orgCount = organizations.length + (expanded ? moreOrganizations.length : 0);
  total.textContent = `${orgCount} organizations`;
});
