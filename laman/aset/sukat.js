/* The measure: a cut-open wooden gantang in low-resolution pixels. One grain = one service, ripened by the network's verdict. */
"use strict";
window.Gantang = window.Gantang || {};

window.Gantang.scene = function (canvas, services, onPoint, onPick) {
  const SCALE = 3, INK = "#2a1009", WOOD = ["#5a2c14", "#7d4220", "#a05c2c", "#c17a3e"], BRASS = ["#8a5a12", "#d9a031", "#ffd878"], HOLLOW = "#2f130b";
  const FIELD = ["#ff2f00", "#ee2b00", "#d92600"];
  const COAT = { approved: ["#fffdf4", "#f3e3bd", "#c9ae7c"], active: ["#f3bd55", "#d8922a", "#9c6114"], waiting: ["#b9cf7a", "#8bab52", "#5b7a30"],
    refused: ["#7a5b50", "#4a352e", "#251713"], unregistered: ["#c9c4bd", "#9b958d", "#6b665f"] };
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const brush = canvas.getContext("2d");
  let W, H, box, grains = [], back, front, born = 0, near = null, frame = 0, visible = true;

  const noise = (n) => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };
  const sheet = (w, h) => Object.assign(document.createElement("canvas"), { width: w, height: h });
  function block(ctx, colour, x, y, w, h) { ctx.fillStyle = colour; ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h)); }

  function sprite(state, long, thick, angle) {
    const size = Math.ceil(long) + 4, one = sheet(size, size), ctx = one.getContext("2d"), mid = size / 2, cos = Math.cos(angle), sin = Math.sin(angle);
    const inside = (x, y) => {
      const u = ((x - mid) * cos + (y - mid) * sin) / (long / 2), v = ((y - mid) * cos - (x - mid) * sin) / (thick / 2);
      return Math.pow(Math.abs(u), 1.7) + v * v <= 1 ? v : null;
    };
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const v = inside(x + .5, y + .5);
      if (v !== null) block(ctx, COAT[state][v < -.35 ? 0 : v < .45 ? 1 : 2], x, y, 1, 1);
      else if ([[1, 0], [-1, 0], [0, 1], [0, -1]].some(([a, b]) => inside(x + a + .5, y + b + .5) !== null)) block(ctx, INK, x, y, 1, 1);
    }
    return one;
  }

  function layout() {
    const wide = canvas.clientWidth, tall = canvas.clientHeight;
    W = canvas.width = Math.max(60, Math.round(wide / SCALE));
    H = canvas.height = Math.max(60, Math.round(tall / SCALE));
    brush.imageSmoothingEnabled = false;
    const phone = document.querySelector(".phone"), beside = phone.getBoundingClientRect(), own = canvas.getBoundingClientRect();
    const free = beside.top < own.bottom - 60 && beside.left > own.left + 120 ? (beside.left - own.left) / SCALE : W;
    const words = canvas.parentElement.querySelector("figcaption").getBoundingClientRect();
    const low = words.height ? Math.min(H, (words.top - own.top) / SCALE) : H;  // the caption may lie over the scene, or be hidden
    const w = Math.round(Math.min(free * .84, low * .92, 150)), h = Math.round(Math.min(w * 1.06, low * .68));
    box = { w, h, free, x: Math.round((free - w) / 2), y: Math.round(low - h - 14), wall: Math.max(5, Math.round(w * .075)) };
    pile(); paint();
  }

  function pile() {
    const inner = box.w - box.wall * 2 - 2, floor = box.y + box.h - box.wall - 1, room = inner * (box.h - box.wall) * .8;
    const thick = Math.max(4, Math.sqrt(room / services.length / 2.1)), long = thick * 2.1;
    const across = Math.max(2, Math.floor(inner / (long * .9))), step = (inner - long) / (across - 1), rise = thick * 1.02;
    grains = services.map((service, i) => {
      const row = Math.floor(i / (across - .5)), column = i - Math.ceil(row * (across - .5)), shift = row % 2 ? .5 : 0;
      const angle = (noise(i) - .5) * .9;
      const x = box.x + box.wall + 1 + long / 2 + Math.min(across - 1, column + shift) * step + (noise(i + 90) - .5) * 2;
      return { service, x, y: floor - thick / 2 - row * rise + (noise(i + 40) - .5) * 1.5, picture: sprite(service.state, long, thick, angle), after: i * 34 + noise(i) * 60, long };
    });
  }

  function paint() {
    const { x, y, w, h, wall } = box, lip = Math.round(w * .06);
    back = sheet(W, H); front = sheet(W, H);
    let ctx = back.getContext("2d");
    // The field darkens towards the floor in ordered dots, then a woven mat.
    const ground = y + h + 4;
    const field = ctx.createImageData(W, H), tones = FIELD.map((colour) => [1, 3, 5].map((k) => parseInt(colour.slice(k, k + 2), 16)));
    for (let py = 0, k = 0; py < H; py++) for (let px = 0; px < W; px++, k += 4) {
      const depth = Math.max(0, (py / H - .35) / .65), dot = ((px % 2) * 2 + (py % 2) * 3) % 4 / 4;
      let tone = depth > dot + .15 ? 1 : 0;
      if (py > ground) tone = (Math.floor(px / 5) + Math.floor((py - ground) / 3)) % 2 ? 2 : 1;
      field.data.set(tones[tone], k); field.data[k + 3] = 255;
    }
    ctx.putImageData(field, 0, 0);
    for (let i = 0; i < 5; i++) block(ctx, "#a81d00", x - 6 - i, ground - 1 + i, w + 12 + i * 2, 1);
    block(ctx, HOLLOW, x + wall, y, w - wall * 2, h - wall);
    for (let i = 0; i < w - wall * 2; i += 2) for (let j = 0; j < h - wall; j += 2) if ((i + j) % 4 === 0) block(ctx, "#3d1a0f", x + wall + i, y + j, 1, 1);
    ctx = front.getContext("2d");
    // Cut walls show the end grain; the bottom board is one piece.
    for (const left of [x, x + w - wall]) for (let j = 0; j < h; j++) for (let i = 0; i < wall; i++) {
      const edge = i === 0 || i === wall - 1;
      block(ctx, edge ? INK : WOOD[(Math.floor(noise(Math.floor(j / 7) + i * 13 + left) * 3) + (i < wall / 2 ? 1 : 0)) % 4], left + i, y + j, 1, 1);
    }
    for (let i = 0; i < w; i++) for (let j = 0; j < wall; j++) block(ctx, j === 0 || j === wall - 1 ? INK : WOOD[1 + Math.floor(noise(Math.floor(i / 9) + j * 7) * 3)], x + i, y + h - wall + j, 1, 1);
    for (const band of [Math.round(h * .16), Math.round(h * .74)]) for (const left of [x - 1, x + w - wall - 1]) {
      block(ctx, INK, left, y + band - 1, wall + 2, 7); block(ctx, BRASS[1], left + 1, y + band, wall, 5);
      block(ctx, BRASS[2], left + 1, y + band + 1, wall, 1); block(ctx, BRASS[0], left + 1, y + band + 4, wall, 1);
    }
    for (const left of [x - 2, x + w - wall - 1]) { block(ctx, INK, left, y - lip, wall + 3, lip); block(ctx, WOOD[3], left + 1, y - lip + 1, wall + 1, Math.max(1, lip - 2)); }
  }

  // The leveller: a round stick drawn once across the rim when the measure is full.
  function stick(t) {
    const long = box.w * .34, from = box.x - long * .4, to = Math.min(box.x + box.w - long * .7, box.free - long - 3), part = 1 - Math.pow(1 - Math.min(1, t), 3);
    const x = Math.round(from + (to - from) * part), y = box.y - Math.round(box.w * .06) - 5;
    block(brush, INK, x - 1, y - 1, long + 2, 7); block(brush, WOOD[2], x, y, long, 5); block(brush, WOOD[3], x, y + 1, long, 1); block(brush, WOOD[0], x, y + 4, long, 1);
    block(brush, BRASS[1], x + 3, y, 2, 5); block(brush, BRASS[1], x + long - 5, y, 2, 5);
  }

  function draw(now) {
    if (!born) born = now;
    const age = still.matches ? 1e6 : now - born, full = services.length * 34 + 900;
    brush.drawImage(back, 0, 0);
    for (const grain of grains) {
      const t = Math.max(0, age - grain.after) / 520, half = grain.picture.width / 2;
      if (t <= 0) continue;
      const y = t < 1 ? -10 + (grain.y + 10) * t * t : grain.y - Math.max(0, Math.sin((t - 1) * 9) * 3 * Math.exp(-(t - 1) * 5));
      brush.drawImage(grain.picture, Math.round(grain.x - half), Math.round(y - half - (grain === near ? 2 : 0)));
    }
    brush.drawImage(front, 0, 0);
    if (age > full - 500) stick((age - full + 500) / 1300);
    if (age > full + 800) canvas.dataset.full = "yes";
    if (!still.matches) for (let i = 0; i < 16; i++) {  // husk dust in the light
      const drop = (now / (70 + noise(i) * 60) + noise(i + 5) * H) % H, sway = Math.sin(now / 1700 + i) * 5;
      block(brush, i % 3 ? "#ff8a4d" : "#ffd878", (noise(i + 9) * W + sway + W) % W, drop, 1, 1);
    }
    if (near) {
      const size = near.long / 2 + 3, x = Math.round(near.x), y = Math.round(near.y - 2);
      for (const side of [-1, 1]) { block(brush, "#ffffff", x + side * size, y - 3, 1, 7); block(brush, "#ffffff", x + side * size - (side > 0 ? 2 : 0), y - 3, 3, 1); block(brush, "#ffffff", x + side * size - (side > 0 ? 2 : 0), y + 3, 3, 1); }
    }
    frame = visible && !still.matches ? requestAnimationFrame(draw) : 0;
  }
  function wake() { if (!frame) frame = requestAnimationFrame(draw); }

  function at(event) {
    const own = canvas.getBoundingClientRect(), x = (event.clientX - own.left) * W / own.width, y = (event.clientY - own.top) * H / own.height;
    let best = null, least = 11;
    for (const grain of grains) { const far = Math.hypot((grain.x - x) * .7, grain.y - y); if (far < least) { least = far; best = grain; } }
    return best;
  }
  function point(grain) { near = grain; onPoint(grain && grain.service); wake(); }
  canvas.addEventListener("pointermove", (event) => { if (event.pointerType === "mouse") point(at(event)); });
  canvas.addEventListener("pointerleave", () => { if (near) point(null); });
  canvas.addEventListener("click", (event) => { const grain = at(event); if (grain) { point(grain); onPick(grain.service); } });
  new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; if (visible) wake(); }).observe(canvas);
  new ResizeObserver(() => { layout(); wake(); }).observe(canvas);
  still.addEventListener("change", wake);
  return { mark: (name) => { near = grains.find((grain) => grain.service.name === name) || null; wake(); } };
};
