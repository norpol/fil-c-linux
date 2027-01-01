// Small line illustrations share the layer angles and palette of the project mark.
const icons = {
  left: "M20 12H4m7-7-7 7 7 7",
  right: "M4 12h16m-7-7 7 7-7 7",
  down: "m6 9 6 6 6-6",
  close: "M6 6l12 12M6 18 18 6",
  external: "M6 18 18 6M7 6h11v11",
  copy: "M9 8h11v13H9zM15 5V3H4v13h2",
  save: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  book: "M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15",
  git: "M9 21v-3.5q0-1 .6-1.6C5 15.4 3 13 3 9.5q0-2 1.5-3.5a5 5 0 0 1 0-4Q6 2 8.5 3.5a14 14 0 0 1 7 0Q18 2 19.5 2a5 5 0 0 1 0 4Q21 7.5 21 9.5q0 5.5-6.6 6.4.6.6.6 1.6V21M9 19q-4 1-5-1.5L2 16",
  terminal: "M3 4h18v16H3zM6 9l3 3-3 3m6 0h5",
  check: "m4 12 5 5L20 6",
  c: '<path fill="#4074a2" stroke="none" d="M12 0 22.5 6v12L12 24 1.5 18V6Z"/><path stroke="white" stroke-width="3" d="M16 8a5.6 5.6 0 1 0 0 8"/>',
  python: '<g stroke="none"><path fill="#346d9b" d="M12 1C6 1 6 2 6 6h6v1H4C0 7 0 17 4 17h1v-3q0-3 4-3h6q3 0 3-3V4q0-3-6-3"/><path fill="#e7ae2e" d="M12 23q6 0 6-5h-6v-1h8c4 0 4-10 0-10h-1v3q0 3-4 3H9q-3 0-3 3v4q0 3 6 3"/><g fill="white"><circle cx="9" cy="4" r="1"/><circle cx="15" cy="20" r="1"/></g></g>',
};
function icon(name) {
  const shape = icons[name];
  return `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    ${shape.startsWith("<") ? shape : `<path d="${shape}"/>`}</svg>`;
}

function illustration(name) {
  const ink = "#242721", paper = "#fffef8", focus = "var(--tile)", edge = "#aaaea5";
  const path = (d, fill = "none", stroke = ink, width = 1.6) =>
    `<path d="${d}" fill="${fill}" stroke="${stroke}" stroke-width="${width}"/>`;
  const dot = (x, y, r = 1.5, fill = ink) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}"/>`;
  function plate(y, r, h, color) {
    return `<g transform="translate(60 ${y})">` +
      path(`M-${r} 0v${h}l${r} ${r/2}v-${h}Z`, edge) +
      path(`M${r} 0v${h}l-${r} ${r/2}v-${h}Z`, ink) +
      path(`M-${r} 0 0 -${r/2} ${r} 0 0 ${r/2}Z`, color) + "</g>";
  }
  const repeat = (count, draw) => Array.from({length: count}, (_, i) => draw(i)).join("");
  const machine = plate(72, 32, 4, paper) +
    path("M51 71V51h18v20l-7 4Z", edge) + path("M62 75V55l7-4v20Z", ink) +
    path("M20 24 27 20 101 4v50l-7 5L20 73Z", edge) +
    path("M20 24 94 8v51L20 75Z", paper) +
    path("M26 29 88 16v35L26 64Z", ink) +
    path("m36 38 8 5-8 9m14-3 12-3", "none", "#ff784f", 3.5) + dot(85, 56, 1.7, "#ec4b29") +
    path("M51 83 92 70l16 7-41 14Z", paper) +
    repeat(7, i => path(`M${58+5*i} ${82-1.55*i}l9 4`, "none", ink, 1.2));
  const terminal = plate(67, 38, 5, edge) +
    path("M26 19 31 16 97 5v59l-5 4-66 10Z", edge) +
    path("M26 19 92 8v60L26 79Z", paper) +
    path("M26 19 92 8v13L26 32Z", focus) +
    repeat(3, i => dot(33+i*6, 24-i)) +
    path("m34 41 6 4-6 6m14-6 25-4m-25 12 32-5M35 64l25-4", "none", ink, 2.4) +
    path("m69 59 12-2", "none", "#ed4a26", 3);
  const chip = repeat(7, i => {
    const x = 26+5*i, y = 33-2.5*i;
    return path(`M${x} ${y}l-9-5v4l10 5m${120-2*x-2} -5 9-5v4l-10 5`, edge);
  }) + plate(44, 43, 10, ink) + plate(39, 36, 4, paper) +
    plate(37, 28, 2, focus) + path("M45 37 60 29 75 37 60 45Z", ink) +
    repeat(7, i => {
      const x = 24+5*i, y = 52+2.5*i;
      return path(`M${x} ${y}l-10 5v4l10-5Zm${120-2*x} 0 10 5v4l-10-5Z`, paper);
    });
  const layers = plate(61, 43, 7, ink) + plate(46, 43, 6, paper) + plate(31, 43, 6, focus) +
    path("M32 31 60 17 88 31 60 45Z", "none", ink, 1) +
    path("m50 30 9 5 13-7", "none", ink, 2.6);
  const memory = plate(58, 41, 5, paper) + repeat(4, i =>
    `<g transform="translate(${-24+16*i} ${12-8*i})">${plate(39, 14, 17, i===2?focus:paper)}</g>`);
  const disk = repeat(3, i =>
    `<g transform="translate(0 ${-17*i})">` +
    path("M24 59v14a36 14 0 1 0 72 0V59Z", i === 1 ? focus : edge) +
    `<ellipse cx="60" cy="59" rx="36" ry="14" fill="${paper}" stroke="${ink}" stroke-width="1.6"/>` +
    dot(82, 77, 2) + "</g>") + `<ellipse cx="60" cy="25" rx="14" ry="5" fill="${ink}"/>`;
  const shapes = {
    machine, terminal, chip, layers, memory, disk,
    link: plate(68, 34, 4, paper) +
      path("M23 51C9 11 77 5 90 23l-9 1m9-1-1-9M93 45c10 31-52 37-66 19m0 0 8-2m-8 2 1 9") +
      `<g transform="translate(-22 5)">${plate(38, 20, 12, focus)}</g><g transform="translate(24 -7)">${plate(38, 20, 12, paper)}</g>`,
    tag: plate(65, 36, 5, paper) + path("M16 47 71 13 96 17 103 41 49 75Z", focus) + dot(86, 28, 5, ink) +
      path("m86 28c10-35 42-7 15 1M38 47l27-17M45 55l27-17", "none", ink, 2.5),
    shield: plate(69, 33, 5, paper) +
      path("M30 22 58 7 90 14Q96 60 62 81Q24 68 30 22Z", ink) +
      path("M26 20 56 6 86 13Q90 57 60 78Q22 64 26 20Z", focus) +
      path("m41 41 11 10 20-25", "none", ink, 4),
    envelope: plate(67, 38, 4, edge) +
      path("M19 30 97 13l4 4v45L23 80l-4-4Z", focus) + path("M19 30 97 13v45L19 76Z", paper) +
      path("M19 76 57 41 97 58") + path("M19 30 58 48 97 13Z", focus),
  };
  return `<svg class="art" viewBox="0 0 120 98" aria-hidden="true" stroke-linejoin="round" stroke-linecap="round">
    <path d="M13 72 60 49 110 72 64 96Z" fill="#22251f" opacity=".09"/>${shapes[name]}</svg>`;
}
