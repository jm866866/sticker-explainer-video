/* 彩色贴纸风 · 图形基座
 * 全部素材为内联 SVG，刀模白边用 paint-order:stroke fill 实现，
 * 不依赖任何图片文件，因此可逐帧精确复现。 */
'use strict';

const PAL = {
  cream: '#f7f1e3',
  creamDeep: '#efe6d2',
  green: '#29432f',
  greenMid: '#3d5c42',
  tomato: '#c3422c',
  tomatoDark: '#9e3220',
  lemon: '#f6d76b',
  lemonDeep: '#e7c14a',
  lawn: '#b9cd9a',
  lawnDeep: '#9fb884',
  brown: '#a4632e',
  brownDeep: '#7d4a20',
  sea: '#4a90a4',
  seaDeep: '#356980',
  pink: '#e899a8',
  pinkDeep: '#c9768a',
  white: '#ffffff',
  ink: '#1f2b22',
  grey: '#8b8878',
};

const FONT = `"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif`;
const MONO = `Consolas,"Courier New",monospace`;

/* 地址一律取自 unified model（project/js/model.js），此处不再复制一份，
 * 避免画面与状态模型出现两套数字。 */
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const easeOut = (p) => 1 - Math.pow(1 - clamp(p), 3);
const easeInOut = (p) => {
  p = clamp(p);
  return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
};
const lerp = (a, b, p) => a + (b - a) * clamp(p);
/** 在 [t0,t1] 上把 p 从 0 映射到 1 */
const seg = (t, t0, t1) => clamp((t - t0) / (t1 - t0));
/** 弹入：0→1.12→1，用于贴纸落位 */
const popIn = (p) => {
  p = clamp(p);
  if (p >= 1) return 1;
  return 1 + 0.12 * Math.sin(p * Math.PI) * (1 - p);
};
/** 0→1→0 的脉冲，用于强调闪烁 */
const pulse = (t, center, width) => {
  const d = Math.abs(t - center) / width;
  return d >= 1 ? 0 : 1 - d;
};

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** 贴纸组：白色刀模边 + 投影。x,y 为中心点。 */
function sticker(x, y, scale, body, opts = {}) {
  const rot = opts.rotate || 0;
  const extra = opts.class ? ` class="${opts.class}"` : '';
  return `<g transform="translate(${x.toFixed(2)} ${y.toFixed(2)}) rotate(${rot}) scale(${scale.toFixed(4)})"${extra}>${body}</g>`;
}

const EDGE = {
  stroke: PAL.white,
  'stroke-width': 13,
  'stroke-linejoin': 'round',
  'stroke-linecap': 'round',
  'paint-order': 'stroke fill',
};

function txt(x, y, content, o = {}) {
  const size = o.size || 40;
  const weight = o.weight || 700;
  const fill = o.fill || PAL.ink;
  const anchor = o.anchor || 'middle';
  const font = o.mono ? MONO : FONT;
  const ls = o.ls === undefined ? 0 : o.ls;
  const op = o.opacity === undefined ? 1 : o.opacity;
  const stroke = o.stroke
    ? ` stroke="${o.stroke}" stroke-width="${o.strokeWidth || 8}" paint-order="stroke" stroke-linejoin="round"`
    : '';
  return `<text x="${x}" y="${y}" font-family='${font}' font-size="${size}" font-weight="${weight}"`
    + ` fill="${fill}" text-anchor="${anchor}" letter-spacing="${ls}" opacity="${op}"${stroke}`
    + ` dominant-baseline="${o.baseline || 'auto'}">${esc(content)}</text>`;
}

/** 多行文字块，返回 tspan 组装的 <text>（lineHeight 默认 1.34 倍） */
function txtLines(x, y, lines, o = {}) {
  const size = o.size || 40;
  const lh = o.lineHeight || Math.round(size * 1.34);
  const weight = o.weight || 700;
  const fill = o.fill || PAL.ink;
  const anchor = o.anchor || 'middle';
  const stroke = o.stroke
    ? ` stroke="${o.stroke}" stroke-width="${o.strokeWidth || 9}" paint-order="stroke" stroke-linejoin="round"`
    : '';
  const spans = lines.map((ln, i) =>
    `<tspan x="${x}" y="${y + i * lh}">${esc(ln)}</tspan>`).join('');
  return `<text font-family='${FONT}' font-size="${size}" font-weight="${weight}" fill="${fill}"`
    + ` text-anchor="${anchor}"${stroke}>${spans}</text>`;
}

/** 贴纸标签：圆角矩形 + 白边 + 可选左端小圆点 */
function tag(x, y, w, h, label, o = {}) {
  const fill = o.fill || PAL.lemon;
  const color = o.color || PAL.green;
  const size = o.size || 40;
  const r = o.r === undefined ? h / 2 : o.r;
  const rot = o.rotate || 0;
  const sw = o.noEdge ? 0 : 13;
  const edge = sw ? ` stroke="${PAL.white}" stroke-width="${sw}" paint-order="stroke"` : '';
  const dot = o.dot
    ? `<circle cx="${-w / 2 + h / 2}" cy="0" r="${h * 0.16}" fill="${o.dot}"/>`
    : '';
  return `<g transform="translate(${x} ${y}) rotate(${rot})">`
    + `<rect x="${-w / 2}" y="${-h / 2}" width="${w}" height="${h}" rx="${r}" fill="${fill}"${edge}/>`
    + dot
    + `<text y="${size * 0.35}" font-family='${FONT}' font-size="${size}" font-weight="800"`
    + ` fill="${color}" text-anchor="middle">${esc(label)}</text>`
    + '</g>';
}

/** 手绘感箭头（曲线 + 箭头头部） */
function arrow(x1, y1, x2, y2, o = {}) {
  const color = o.color || PAL.tomato;
  const w = o.width || 7;
  const bend = o.bend === undefined ? 0 : o.bend;
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
  const cx = mx + bend, cy = my - Math.abs(bend) * 0.35;
  const ang = Math.atan2(y2 - cy, x2 - cx);
  const hl = o.head || 22;
  const h1 = ang + Math.PI * 0.82, h2 = ang - Math.PI * 0.82;
  return `<g opacity="${o.opacity === undefined ? 1 : o.opacity}">`
    + `<path d="M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}" fill="none" stroke="${color}"`
    + ` stroke-width="${w}" stroke-linecap="round" stroke-dasharray="${o.dash || 'none'}"/>`
    + `<path d="M${x2} ${y2} L${x2 + Math.cos(h1) * hl} ${y2 + Math.sin(h1) * hl}`
    + ` L${x2 + Math.cos(h2) * hl} ${y2 + Math.sin(h2) * hl} Z" fill="${color}"/></g>`;
}

/** 资金路径：从起点到终点的虚线，progress 控制已画长度 */
function flowPath(x1, y1, x2, y2, progress, o = {}) {
  const color = o.color || PAL.sea;
  const len = Math.hypot(x2 - x1, y2 - y1);
  const cx = o.cx === undefined ? (x1 + x2) / 2 + 40 : o.cx;
  const cy = o.cy === undefined ? (y1 + y2) / 2 : o.cy;
  const path = `M${x1} ${y1} Q${cx} ${cy} ${x2} ${y2}`;
  return `<path d="${path}" fill="none" stroke="${PAL.white}" stroke-width="${(o.width || 8) + 12}"`
    + ` stroke-linecap="round" stroke-dasharray="${len} ${len}" stroke-dashoffset="${(1 - clamp(progress)) * len}"/>`
    + `<path d="${path}" fill="none" stroke="${color}" stroke-width="${o.width || 8}"`
    + ` stroke-linecap="round" stroke-dasharray="${len} ${len}" stroke-dashoffset="${(1 - clamp(progress)) * len}"/>`;
}

/** 金币 */
function coin(x, y, s, o = {}) {
  const edge = `stroke="${PAL.white}" stroke-width="${13 / s}" paint-order="stroke"`;
  return `<g transform="translate(${x} ${y}) scale(${s})" opacity="${o.opacity === undefined ? 1 : o.opacity}">`
    + `<circle r="42" fill="${PAL.lemon}" ${edge}/>`
    + `<circle r="33" fill="none" stroke="${PAL.lemonDeep}" stroke-width="5"/>`
    + `<text y="14" font-family='${FONT}' font-size="42" font-weight="800" fill="${PAL.brownDeep}"`
    + ` text-anchor="middle">¥</text></g>`;
}

/** 纸纹：极轻的颗粒，避免纯色平板 */
function paperGrain(id) {
  return `<filter id="${id}" x="0" y="0" width="100%" height="100%">`
    + '<feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="7" result="n"/>'
    + '<feColorMatrix in="n" type="saturate" values="0"/>'
    + '<feComponentTransfer><feFuncA type="linear" slope="0.05"/></feComponentTransfer>'
    + '</filter>';
}

/** 字符格：逐位核对用。返回一组格子 + 字符 */
function charCells(cx, y, chars, cellW, cellH, gap, o = {}) {
  const n = chars.length;
  const totalW = n * cellW + (n - 1) * gap;
  let x = cx - totalW / 2;
  const fs = o.fontSize || cellH * 0.56;
  let out = '';
  for (let i = 0; i < n; i++) {
    const lit = o.lit ? o.lit(i) : 0;
    const fill = lit > 0
      ? `rgba(41,67,47,${(0.10 + 0.30 * lit).toFixed(3)})`
      : 'rgba(255,255,255,0.55)';
    const stroke = lit > 0 ? PAL.green : 'rgba(41,67,47,0.22)';
    out += `<rect x="${x.toFixed(1)}" y="${(y - cellH / 2).toFixed(1)}" width="${cellW}" height="${cellH}" rx="8"`
      + ` fill="${fill}" stroke="${stroke}" stroke-width="${lit > 0 ? 3 : 2}"/>`;
    out += `<text x="${(x + cellW / 2).toFixed(1)}" y="${(y + cellH * 0.18).toFixed(1)}" font-family='${MONO}'`
      + ` font-size="${fs.toFixed(1)}" font-weight="700" letter-spacing="0"`
      + ` fill="${lit > 0.5 ? PAL.green : PAL.ink}"`
      + ` text-anchor="middle">${esc(chars[i])}</text>`;
    x += cellW + gap;
  }
  return out;
}


/** 账本卡片：贴纸风格（白刀模边 + 圆角 + 深绿标题条），但内页完全由代码排版，
 *  保证地址、时间、金额逐字精确且行行对齐（不依赖生成图里画不对的字）。
 *  x,y 为中心点，w 为宽度，height 由行数推出。 */
function ledgerCard(cx, cy, w, rows, o = {}) {
  const pad = w * 0.055;
  const headH = w * 0.135;
  const rowH = w * 0.175;
  const h = headH + rows.length * rowH + rowH * 0.22;
  const x0 = cx - w / 2;
  const y0 = cy - h / 2;
  const r = w * 0.032;
  let out = `<g>`;
  out += `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}"`
    + ` rx="${r.toFixed(1)}" fill="${PAL.white}" stroke="${PAL.white}" stroke-width="${(w * 0.028).toFixed(1)}"`
    + ` paint-order="stroke"/>`;
  out += `<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${w.toFixed(1)}" height="${headH.toFixed(1)}"`
    + ` rx="${r.toFixed(1)}" fill="${PAL.green}"/>`;
  out += `<rect x="${x0.toFixed(1)}" y="${(y0 + headH * 0.55).toFixed(1)}" width="${w.toFixed(1)}"`
    + ` height="${(headH * 0.45).toFixed(1)}" fill="${PAL.green}"/>`;
  out += `<text x="${(x0 + pad).toFixed(1)}" y="${(y0 + headH * 0.68).toFixed(1)}" font-family='${FONT}'`
    + ` font-size="${(w * 0.062).toFixed(1)}" font-weight="800" fill="${PAL.cream}">${esc(o.title || '历史流水')}</text>`;
  if (o.count) {
    out += `<text x="${(x0 + w - pad).toFixed(1)}" y="${(y0 + headH * 0.68).toFixed(1)}" font-family='${FONT}'`
      + ` font-size="${(w * 0.048).toFixed(1)}" font-weight="700" fill="${PAL.lemon}"`
      + ` text-anchor="end">${esc(o.count)}</text>`;
  }
  rows.forEach((row, i) => {
    const ry = y0 + headH + i * rowH;
    if (row.hl) {
      out += `<rect x="${(x0 + w * 0.022).toFixed(1)}" y="${(ry + rowH * 0.06).toFixed(1)}"`
        + ` width="${(w - w * 0.044).toFixed(1)}" height="${(rowH * 0.88).toFixed(1)}"`
        + ` rx="${(w * 0.016).toFixed(1)}" fill="${row.hl}" opacity="0.34"/>`;
    }
    out += `<text x="${(x0 + pad).toFixed(1)}" y="${(ry + rowH * 0.31).toFixed(1)}" font-family='${FONT}'`
      + ` font-size="${(w * 0.045).toFixed(1)}" font-weight="700" fill="${PAL.grey}">${esc(row.time)}</text>`;
    out += `<text x="${(x0 + pad).toFixed(1)}" y="${(ry + rowH * 0.72).toFixed(1)}" font-family='${MONO}'`
      + ` font-size="${(w * 0.052).toFixed(1)}" font-weight="700" fill="${row.color || PAL.ink}">${esc(row.addr)}</text>`;
    out += `<text x="${(x0 + w - pad).toFixed(1)}" y="${(ry + rowH * 0.66).toFixed(1)}" font-family='${FONT}'`
      + ` font-size="${(w * 0.054).toFixed(1)}" font-weight="800" fill="${row.amtColor || PAL.ink}"`
      + ` text-anchor="end">${esc(row.amount)}</text>`;
    if (i < rows.length - 1) {
      out += `<path d="M${(x0 + pad).toFixed(1)} ${(ry + rowH).toFixed(1)} H${(x0 + w - pad).toFixed(1)}"`
        + ` stroke="${PAL.green}" stroke-width="1.6" opacity="0.16"/>`;
    }
  });
  out += '</g>';
  return out;
}

/** 账本内容区（供外部画高亮框用） */
function ledgerGeom(cx, cy, w, rowCount) {
  const headH = w * 0.135;
  const rowH = w * 0.175;
  const h = headH + rowCount * rowH + rowH * 0.22;
  return {
    x0: cx - w / 2,
    y0: cy - h / 2,
    w,
    h,
    headH,
    rowH,
    rowTop: (i) => cy - h / 2 + headH + i * rowH,
  };
}

/* ---- 界面标记（进度点、勾、叉）：界面上叠加的 UI 元素，不是道具素材 ---- */
/** 估算文本渲染宽度（用于顶部栏防碰撞计算） */
function estimateTextWidth(str, fontSize, o = {}) {
  const s = String(str || '');
  if (!s) return 0;
  const ls = o.ls || 0;
  let w = 0;
  for (const ch of s) {
    const code = ch.charCodeAt(0);
    if (code >= 0x2E80 || (code >= 0xFF01 && code <= 0xFF60)) {
      w += fontSize * 1.02;
    } else if (ch === ' ') {
      w += fontSize * 0.32;
    } else {
      w += fontSize * 0.58;
    }
  }
  if (s.length > 1 && ls) w += (s.length - 1) * ls;
  return w;
}

/** 进度点（限制最大总宽 maxW，句数较多时自适应缩放间距与半径，防止碰撞左侧标题） */
function dots(x, y, total, active, o = {}) {
  if (!total || total <= 0) return '';
  const maxW = o.maxW || 460;
  const baseStep = o.step || 22;
  const rawSpan = Math.max(0, total - 1) * baseStep;
  const step = total > 1 && rawSpan > maxW ? maxW / (total - 1) : baseStep;
  const span = Math.max(0, total - 1) * step;
  const scale = total > 1 ? clamp(step / baseStep, 0.45, 1) : 1;
  const rActive = +(7 * scale).toFixed(2);
  const rIdle = +(4.5 * scale).toFixed(2);
  const startX = o.xRight !== undefined
    ? o.xRight - span
    : (rawSpan > maxW ? x + (rawSpan - span) : x);
  let out = '';
  for (let i = 0; i < total; i++) {
    const cx = startX + i * step;
    out += `<circle cx="${cx.toFixed(1)}" cy="${y}" r="${i === active ? rActive : rIdle}"`
      + ` fill="${i === active ? PAL.green : 'rgba(41,67,47,0.28)'}"/>`;
  }
  return out;
}

/** 检查勾 / 叉 */
function check(x, y, s, color) {
  return `<path d="M${x - 14 * s} ${y} l${10 * s} ${12 * s} l${20 * s} ${-26 * s}"
    fill="none" stroke="${color || PAL.green}" stroke-width="${9 * s}" stroke-linecap="round"
    stroke-linejoin="round" stroke="${PAL.white}" stroke-width="${7 * s}" paint-order="stroke"/>`;
}

function cross(x, y, s, color) {
  const c = color || PAL.tomato;
  return `<path d="M${x - 13 * s} ${y - 13 * s} l${26 * s} ${26 * s} M${x + 13 * s} ${y - 13 * s} l${-26 * s} ${26 * s}"
    fill="none" stroke="${c}" stroke-width="${9 * s}" stroke-linecap="round" stroke="${PAL.white}" stroke-width="${7 * s}" paint-order="stroke"/>`;
}

/** 白刀模边简写：给任意 SVG 元素加白色外描边 */
function E(w) {
  return `stroke="${PAL.white}" stroke-width="${w || 12}" paint-order="stroke" stroke-linejoin="round" stroke-linecap="round"`;
}
