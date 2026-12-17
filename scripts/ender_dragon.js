// Build-time orthographic renderer. Only the lossless sprite sheet is shipped.
// The model faces +X, +Y is up and +Z is the outside of the turn.
const {cos, sin, PI} = Math;
const add = (a, b) => a.map((v, i) => v + b[i]);
const sub = (a, b) => a.map((v, i) => v - b[i]);
const scale = (a, k) => a.map(v => v * k);
const cross = ([x, y, z], [u, v, w]) => [y * w - z * v, z * u - x * w, x * v - y * u];
const unit = a => scale(a, 1 / Math.hypot(...a));

// A depth buffer lets the two wings pass behind the neck and in front of
// the tail continuously through a turn, including the head-on views.
function raster(width, height, project) {
    const depth = new Float32Array(width * height).fill(-Infinity);
    const frame = new ImageData(width, height);
    const pixels = new Uint32Array(frame.data.buffer);

    function triangle([x, y, z], [u, v, w], [p, q, r], color) {
        const area = (u - x) * (q - y) - (p - x) * (v - y);
        if (Math.abs(area) < 0.001) return;
        const rgb = 0xff000000 | (color >> 16) | (color & 0xff00) | ((color & 255) << 16);
        for (let j = Math.ceil(Math.min(y, v, q)); j <= Math.max(y, v, q); ++j) {
            for (let i = Math.ceil(Math.min(x, u, p)); i <= Math.max(x, u, p); ++i) {
                const a = ((i - x) * (q - y) - (j - y) * (p - x)) / area;
                const b = ((j - y) * (u - x) - (i - x) * (v - y)) / area;
                if (a < -1e-6 || b < -1e-6 || a + b > 1.000001) continue;
                const d = z + a * (w - z) + b * (r - z);
                const k = j * width + i;
                if (d >= depth[k]) {
                    depth[k] = d;
                    pixels[k] = rgb;
                }
            }
        }
    }

    function face(color, ...vertices) {
        const points = vertices.map(project);
        for (let i = 2; i < points.length; i++) {
            triangle(points[0], points[i - 1], points[i], color);
        }
    }

    function finish() {
        // One pixel of contrast against both the bright stone and the void.
        for (let k = 0; k < depth.length; k++) {
            if (depth[k] === -Infinity &&
                (depth[k - 1] > -Infinity || depth[k + 1] > -Infinity ||
                 depth[k - width] > -Infinity || depth[k + width] > -Infinity)) {
                pixels[k] = depth[k + width] > -Infinity ? 0x78978091 : 0xb5140d14;
            }
        }
        return frame;
    }
    return {face, finish};
}

// Lit top, side, end and underside of each cuboid. The darker tones pick up
// a little reflected light from the sky so the silhouette reads over obsidian.
const hide = [0x2b2931, 0x17151c, 0x1a191e, 0x09090c];
const joint = [0x24232a, 0x121017, 0x19171d, 0x09080c];
const plate = [0x76747b, 0x48464e, 0x59575f, 0x29282f];
const spar = [0x99979f, 0x66646b, 0x747279, 0x424046];
const black = [0x121116, 0x0a090d, 0x09080c, 0x07070a];

function dragonPose(width, height, angle, climb, turn, beat, fold) {
    const bank = 0.46 * turn * (1 - 0.6 * fold);
    const pitch = climb - 0.045 * cos(beat - 0.5);
    const elevation = PI / 12;
    function project([x, y, z]) {
        const h = y * cos(bank) + z * sin(bank);
        const lateral = z * cos(bank) - y * sin(bank);
        const forward = x * cos(pitch) - h * sin(pitch);
        const up = h * cos(pitch) + x * sin(pitch);
        const across = forward * cos(angle) + lateral * sin(angle);
        const depth = lateral * cos(angle) - forward * sin(angle);
        const u = width / 2 - 0.475 * across;
        const v = height / 2 + 0.475 * (depth * sin(elevation) - up * cos(elevation));
        if (u < 1 || u > width - 2 || v < 1 || v > height - 2) {
            throw new Error('Dragon exceeds sprite bounds at ' + angle);
        }
        return [u, v, depth * cos(elevation) + up * sin(elevation)];
    }
    const {face, finish} = raster(width, height, project);

    // Tapered rectangular limbs, with a consistent upper and lower face.
    function beam(a, b, size, end, ink, aspect = 1) {
        const vector = unit(sub(b, a));
        const side = unit(cross(vector, [0, 1, 0]));
        const top = cross(side, vector);
        function section(center, radius) {
            return [[1, 1], [1, -1], [-1, -1], [-1, 1]].map(
                ([h, s]) =>
                    add(center, add(scale(side, s * radius * aspect), scale(top, h * radius))));
        }
        const start = section(a, size / 2), stop = section(b, end / 2);
        face(ink[2], ...start);
        face(ink[2], ...stop);
        for (const [i, color] of [ink[0], ink[1], ink[3], ink[1]].entries()) {
            const j = (i + 1) % 4;
            face(color, start[i], start[j], stop[j], stop[i]);
        }
    }
    function box(x, y, z, length, h, w, ink) {
        beam([x - length / 2, y, z], [x + length / 2, y, z], h, h, ink, w / h);
    }

    // Measured in the model's local grid. Each spine plate sits on a
    // particular segment, including through the turns and changes of pitch.
    box(0, 0, 0, 64, 24, 24, hide);
    for (const x of [-21, 0, 21]) box(x, 15, 0, 12, 6, 2.5, plate);

    function spine(count, at) {
        for (let n = 0; n < count; ++n) {
            const a = at(n / count), b = at((n + 1) / count);
            const center = scale(add(a, b), 0.5);
            const axis = scale(unit(sub(b, a)), 3.1);
            const base = add(center, [0, 7, 0]);
            beam(
                sub(a, scale(axis, 0.18)), add(b, scale(axis, 0.18)), 10, 10, n % 2 ? joint : hide);
            beam(sub(base, axis), add(base, axis), 4.4, 4.4, plate, 0.49);
        }
    }
    function neck(t) {
        return [
            31 + 49 * t, -1 - 6 * t + 3.6 * sin(PI * t) + 2.6 * t * sin(beat - 1),
            -12 * turn * t * t + 1.3 * t * sin(angle * 2)
        ];
    }
    spine(5, neck);
    spine(
        12,
        t =>
            [-31 - 120 * t + 19 * turn ** 2 * t ** 3,
             2 + 4 * t + 5 * t * sin(beat - 5 * t) + 1.5 * sin(3 * t),
             -57 * turn * t * t + 8 * t * sin(beat * 0.5 - 4 * t)]);

    // Keep the eyes on the front plane of the skull. The lower jaw pivots
    // independently, and the neck dips slightly as the wings rise.
    const yaw = -0.32 * turn + 0.065 * sin(2 * angle - 0.7);
    const nod = -0.06 + 0.07 * sin(beat - 1.2);
    const hinge = neck(1);
    function head(x, y, z) {
        // Give the face one extra pixel at the size of the profile README.
        x *= 1.08;
        y *= 1.1;
        z *= 1.12;
        const u = x * cos(nod) - y * sin(nod);
        return add(hinge, [
            u * cos(yaw) - z * sin(yaw), x * sin(nod) + y * cos(nod), u * sin(yaw) + z * cos(yaw)
        ]);
    }
    function part(x, y, z, len, h, w, color) {
        beam(head(x - len / 2, y, z), head(x + len / 2, y, z), h, h, color, w / h);
    }
    part(7, 0, 0, 16, 17.6, 18, hide);
    part(22.5, -1.4, 0, 16, 5.6, 13.5, hide);
    const gape = 0.11 + 0.09 * sin(beat - 0.5) + 0.13 * Math.max(0, cos(2 * angle + 0.4)) ** 4;
    beam(
        head(14, -5.7, 0), head(14 + 16 * cos(gape), -5.7 - 16 * sin(gape), 0), 4.4, 4.4, joint, 3);
    for (const s of [-1, 1]) {
        part(3, 10, 5 * s, 6.8, 4, 2.4, plate);
        part(27.5, 2, 4 * s, 4, 2, 2.2, black);
        // A violet border keeps the glint visible on the smaller mobile scene.
        part(14.1, 3.3, 4.6 * s, 3.1, 4.8, 8.2, [0x4a1f53, 0x531061, 0x702586, 0x461147]);
        part(14.7, 3.3, 4.9 * s, 2.8, 3.1, 6.6, [0xd672ef, 0xe54eff, 0xf156ff, 0xac2edc]);
        part(16.1, 3.3, 4.6 * s, 0.5, 3.1, 2.5, [0xffbefb, 0xff91ff, 0xffcfff, 0xfb7df5]);

        // The four folded legs have separate elbows, shanks and blunt feet.
        const sway = 1.5 * sin(beat - 0.9);
        const elbow = [1, -7 + sway, 15 * s];
        const wrist = [-12, -14 + sway, 15 * s];
        beam([21, 1, 13 * s], elbow, 8, 8, hide);
        beam(elbow, wrist, 6, 6, joint);
        box(-12, -19 + sway, 15 * s, 5, 11, 7, hide);
        const knee = [-36, -9 + sway, 13 * s];
        const ankle = [-51, -17 + sway, 13 * s];
        beam([-14, -2, 10 * s], knee, 15, 14, hide, 0.86);
        beam(knee, ankle, 10, 9, joint);
        box(-52, -21 + sway, 13 * s, 7, 14, 12, hide);
        wing(s, beat, fold, beam, face);
    }
    return finish();
}

function wing(side, beat, fold, beam, face) {
    // The two panels share a hinge. The outer spar lags the inner on the
    // upstroke, straightens out under load, then folds under on recovery.
    // Tuck the outer panels back towards the body through narrow openings.
    const stroke = 0.15 + 0.75 * sin(beat);
    const lift = stroke * (1 - fold) + (1.16 + 0.09 * sin(beat)) * fold;
    const bend =
        (stroke - 0.36 - 0.74 * cos(beat - 0.32)) * (1 - fold) - (1.48 + 0.13 * cos(beat)) * fold;
    const sweep = 0.21 + 0.055 * cos(beat) + 0.46 * fold;
    function skin(span, chord = 0) {
        const inner = Math.min(56, span), outer = span - inner;
        const reach = inner * cos(lift) + outer * cos(bend);
        const height = inner * sin(lift) + outer * sin(bend);
        const twist = chord * (0.07 + 0.1 * cos(beat - 0.04 * span));
        return [
            24 - reach * sin(sweep) - chord * cos(sweep), 7 + height + twist,
            side * (11 + reach * cos(sweep) - chord * sin(sweep))
        ];
    }
    const root = skin(0), elbow = skin(56), tip = skin(112);
    for (const panel of [0, 1]) {
        // Shallow scallops in the trailing edges, with an unbroken plane
        // from the shoulder to the first spar and from the spar to the tip.
        const start = panel * 56;
        function edge(t) {
            return skin(start + 56 * t, 55 - 7.5 * sin(PI * t));
        }
        for (let i = 0; i < 10; i++) {
            const a = i / 10, b = (i + 1) / 10;
            const shade = panel ? 0x0e0d13 : 0x131218;
            face(shade, skin(start + 56 * a), skin(start + 56 * b), edge(b), edge(a));
        }
    }
    // The ribs follow the bend and remain visible from either side.
    for (const end of [0, 56, 111]) {
        const strips = 12;
        for (let n = 0; n < strips; n++) {
            const rib = t => skin(56 + (end - 56) * t, 54 * t);
            beam(rib(n / strips), rib((n + 1) / strips), 1.9, 1.9, plate, 1.18);
        }
    }
    beam(root, elbow, 8, 8, spar);
    beam(elbow, tip, 4.5, 4, spar);
}
function dragonSheet(columns, rows, width, height, poses) {
    const sheet = document.createElement('canvas');
    sheet.width = columns * width;
    sheet.height = rows * height;
    const context = sheet.getContext('2d');
    for (let i = 0; i < columns * rows; i++) {
        const frame = dragonPose(width, height, ...poses[i]);
        context.putImageData(frame, (i % columns) * width, Math.floor(i / columns) * height);
    }
    return sheet.toDataURL('image/webp', 1);
}
