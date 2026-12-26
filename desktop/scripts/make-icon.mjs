// Generates build/icon.png (256x256) and build/icon.ico (PNG-compressed ICO)
// with no external dependencies. The mark is the Genesis "G" on a dark tile.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const buildDir = path.join(root, 'build');
fs.mkdirSync(buildDir, { recursive: true });

const SIZE = 256;

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    c ^= buf[i];
    for (let k = 0; k < 8; k += 1) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
  }
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const typeBuf = Buffer.from(type, 'ascii');
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crc]);
}

function encodePng(width, height, rgba) {
  const raw = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * (width * 4 + 1);
    raw[rowStart] = 0;
    rgba.copy(raw, rowStart + 1, y * width * 4, (y + 1) * width * 4);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8;
  ihdr[9] = 6;
  ihdr[10] = 0;
  ihdr[11] = 0;
  ihdr[12] = 0;
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

function mix(a, b, t) {
  return Math.round(a + (b - a) * t);
}

function distToSegment(px, py, x1, y1, x2, y2) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / len2));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

function distToArc(px, py, cx, cy, r, startDeg, endDeg) {
  const angle = (Math.atan2(py - cy, px - cx) * 180) / Math.PI;
  const norm = (angle + 360) % 360;
  const start = ((startDeg % 360) + 360) % 360;
  const end = ((endDeg % 360) + 360) % 360;
  const inArc = start <= end ? norm >= start && norm <= end : norm >= start || norm <= end;
  return inArc ? Math.abs(Math.hypot(px - cx, py - cy) - r) : Infinity;
}

const rgba = Buffer.alloc(SIZE * SIZE * 4);
for (let y = 0; y < SIZE; y += 1) {
  for (let x = 0; x < SIZE; x += 1) {
    const nx = x / SIZE;
    const ny = y / SIZE;
    // Rounded tile background with subtle vertical gradient.
    const inset = 0.055;
    const radius = 0.2;
    const qx = Math.max(Math.abs(nx - 0.5) - (0.5 - inset - radius), 0);
    const qy = Math.max(Math.abs(ny - 0.5) - (0.5 - inset - radius), 0);
    const tileDist = Math.hypot(qx, qy) - radius;
    const alpha = tileDist <= 0 ? 255 : tileDist < 0.006 ? Math.round(255 * (1 - tileDist / 0.006)) : 0;
    if (alpha === 0) continue;
    const t = ny;
    let r = mix(26, 15, t);
    let g = mix(33, 20, t);
    let b = mix(46, 27, t);

    const X = nx * 32;
    const Y = ny * 32;

    // "G" arc (open on the right), crossbar, and orbiting dot.
    const arc = distToArc(X, Y, 16, 16, 6.6, 43, 317);
    const bar = distToSegment(X, Y, 17.2, 16.6, 22.6, 16.6);
    const dot = Math.hypot(X - 23.4, Y - 10.9) - 1.75;
    const inkDist = Math.min(arc, bar);
    if (inkDist < 1.35) {
      const edge = Math.max(0, Math.min(1, (1.35 - inkDist) / 0.5));
      r = mix(r, 154, edge);
      g = mix(g, 167, edge);
      b = mix(b, 251, edge);
    }
    if (dot < 0.2) {
      const edge = Math.max(0, Math.min(1, (0.2 - dot) / 0.4));
      r = mix(r, 234, edge);
      g = mix(g, 237, edge);
      b = mix(b, 242, edge);
    }

    const i = (y * SIZE + x) * 4;
    rgba[i] = r;
    rgba[i + 1] = g;
    rgba[i + 2] = b;
    rgba[i + 3] = alpha;
  }
}

const png = encodePng(SIZE, SIZE, rgba);
fs.writeFileSync(path.join(buildDir, 'icon.png'), png);

// ICO with a single 256x256 PNG-compressed entry (supported since Windows Vista).
const header = Buffer.alloc(6);
header.writeUInt16LE(0, 0);
header.writeUInt16LE(1, 2);
header.writeUInt16LE(1, 4);
const entry = Buffer.alloc(16);
entry[0] = 0; // 256 px
entry[1] = 0;
entry[2] = 0;
entry[3] = 0;
entry.writeUInt16LE(1, 4);
entry.writeUInt16LE(32, 6);
entry.writeUInt32LE(png.length, 8);
entry.writeUInt32LE(6 + 16, 12);
fs.writeFileSync(path.join(buildDir, 'icon.ico'), Buffer.concat([header, entry, png]));

console.log(`Generated ${path.join(buildDir, 'icon.png')} and icon.ico (${SIZE}x${SIZE})`);
