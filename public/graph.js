const canvas = $('graph');
const ctx = canvas.getContext('2d');
const logo = document.querySelector('header img');
const tau = Math.PI * 2;
const step = tau / sections.length;
const topicStep = step * .13;
const iconStep = step * .14;
const polar = (a, r) => [Math.sin(a) * r, -Math.cos(a) * r];
let width, height, radius, scale = 1, offsetX = 0, offsetY = 0;
let groupId = null;
let selected = null, hovered = null, targets = [], frame;

function circle(x, y, r, color, line = 0) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, tau);
  if (line) {
    ctx.strokeStyle = color;
    ctx.lineWidth = line;
    ctx.stroke();
  } else {
    ctx.fillStyle = color;
    ctx.fill();
  }
}
function line(x, y, X, Y, color, thickness = .6) {
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(X, Y);
  ctx.lineWidth = thickness;
  ctx.strokeStyle = color;
  ctx.stroke();
}
function glow(x, y, size, color, opacity) {
  const gradient = ctx.createRadialGradient(x, y, 0, x, y, size);
  gradient.addColorStop(0, color + opacity);
  gradient.addColorStop(1, color + '00');
  circle(x, y, size, gradient);
}
// Keep the stars and the distribution of lights stable on resize.
let seed;
function random() {
  seed = (1664525 * seed + 1013904223) >>> 0;
  return seed / 4294967296;
}

function background() {
  for (let i = 0; i < 1450; i++) {
    const x = (random() - .5) * 4 * radius, y = (random() - .5) * 3 * radius;
    const bright = random() < .045;
    circle(x, y, bright ? 1 : .6, bright ? '#88dcc493' : '#6886ac4a');
    if (bright) glow(x, y, 6, '#5ef7d0', '37');
  }
  for (const r of [.207, .273, .295, .63, .78, .884, .974, 1.058, 1.079, 1.21]) {
    circle(0, 0, r * radius, r === .273 || r === 1.058 ? '#344e6077' : '#233b4d60', .7);
  }
  for (let i = 0; i < 240; i++) {
    const a = i * tau / 240;
    line(...polar(a, .88 * radius), ...polar(a, (i%10 ? .871 : .857) * radius), '#54728777');
    if (i%5 === 0) line(...polar(a,.27*radius), ...polar(a,.278*radius), '#62899688');
  }
}

function glyph(x, y, size, color, type) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(size / 10, size / 10);
  circle(0, 0, 9.2, '#091520');
  circle(0, 0, 9.2, color+'80', .85);
  ctx.strokeStyle = color+'bf';
  ctx.lineWidth = 1.05;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const paths = [
    'M-3 -4H1L3 -2V4H-3ZM1 -4V-2H3M-1 0H1M-1 2H1',
    'M-4 -3H4V2H0L-3 4V2H-4Z',
    'M-4 -4H4V4H-4ZM-4 3L-1 0L1 2L3 0L4 1',
    'M-3 3V0M0 3V-4M3 3V-2',
    'M-4 0L0 -4L4 0L0 4Z',
    'M-4 -3H-1L0 -2H4V3H-4Z',
    'M-2 -2L-4 0L-2 2M2 -2L4 0L2 2M-1 4L1 -4',
    'M-3 -4H3V4L0 2L-3 4Z'
  ];
  ctx.stroke(new Path2D(paths[type]));
  ctx.restore();
}

function outerGroup(section, a) {
  const {color, index, topics} = section;
  const size = radius * iconStep * .435;
  for (let j = 0; j < 6; j++) {
    const angle = a + (j-2.5)*iconStep;
    const [x,y] = polar(angle, .975*radius);
    const start = polar(a + (random()-.5)*.22, radius*(.48+random()*.1));
    line(...start, x, y, color+'24');
    if (j === 1 || j === 4) {
      const t = .48 + random()*.32;
      const X = start[0]+(x-start[0])*t, Y = start[1]+(y-start[1])*t;
      glow(X, Y, 6, color, '66');
      circle(X, Y, 1.15, color);
    }
    glyph(x, y, size, color, (index+j)%8);
    targets.push({x,y,r: size*1.1, section, topic: topics[j]});
    for (const side of [-1,1]) {
      if (random() < .48 && j < 5) {
        const [u,v] = polar(angle+iconStep/2, (.975+.047*side)*radius);
        glyph(u, v, size*.89, color, (index+j+3)%8);
        targets.push({x:u,y:v,r:size,section,topic:topics[j]});
      }
    }
  }
}

function sector(section) {
  const {color, index, topics} = section;
  const a = step * index;
  const active = selected === section || hovered === section;
  const rows = 10 + ((index*3 + 5) % 7);
  const inner = .316, outer = inner + rows * .018;
  const [x,y] = polar(a, .45 * radius);
  glow(x,y,radius*.19,color,active ? '30' : '0b');
  for (let j = 0; j < topics.length; j++) {
    const angle = a + (j-2.5) * topicStep;
    const hot = Math.floor(random() * (rows-1));
    for (let k = 0; k < rows; k++) {
      const [u,v] = polar(angle, radius*(inner+k*.018));
      const bright = k === hot || random() < .06;
      const intensity = random();
      const size = (bright ? .0048 : .0027) * radius * (1+intensity*.36);
      if (bright) glow(u,v,size*4.4,color,'4f');
      circle(u,v,size, color+(bright ? 'fb' : intensity>.7 ? 'aa' : intensity>.33 ? '69' : '39'));
      if (k === hot && (j === index%6 || (active && j%2 === 0))) {
        circle(u,v,size*1.8,color,.95);
        circle(u,v,size*.7,'#edffff');
      }
    }
  }
  const [tx,ty] = polar(a, radius * (outer+.064));
  const font = Math.max(9,Math.min(14,radius*.031, width*.024+1));
  ctx.font = 'bold ' + font + 'px "Courier New", monospace';
  ctx.textAlign = Math.abs(Math.sin(a)) < .15 ? 'center' : tx>0 ? 'left' : 'right';
  ctx.textBaseline = 'middle';
  const label = section.name.toUpperCase();
  ctx.shadowColor = '#020b11';
  ctx.shadowBlur = 5;
  ctx.lineWidth = 3;
  ctx.strokeStyle = '#07121ef0';
  ctx.strokeText(label,tx,ty);
  ctx.fillStyle = active ? '#fff' : color;
  ctx.fillText(label,tx,ty);
  ctx.shadowBlur = 0;
  const length = ctx.measureText(label).width;
  const cx = tx + (ctx.textAlign === 'center' ? 0 : Math.sign(tx)*length/2);
  targets.push({x:cx, y:ty, rx:length/2+6, ry:12, section});
}

function core() {
  const r = radius * .153;
  glow(0,0,r*1.8,'#26ffca','20');
  circle(0,0,r*1.2,'#44e9c834',.8);
  circle(0,0,r*1.075,'#5bf8d779',.8);
  circle(0,0,r,'#081822');
  ctx.shadowBlur = 12;
  ctx.shadowColor = '#45ffd1';
  circle(0,0,r,'#5af5d5',1.45);
  if (logo.naturalWidth) ctx.drawImage(logo,-r*.44,-r*.58,r*.88,r*.88);
  ctx.shadowBlur = 0;
  ctx.font = 'bold '+ r*.162 +'px monospace';
  ctx.textAlign = 'center';
  ctx.fillStyle = '#cafaf0';
  ctx.fillText('TENMIREIKA',0,r*.5);
}

function groupMapActive() {
  return selected === vkSection && vk.groups?.length > 0;
}

function groupRings(count) {
  // Distribute circles by circumference, then bound their size by both gaps.
  const distances = count <= 12 ? [.62] : count <= 32 ? [.42,.78] :
    count <= 62 ? [.36,.595,.83] : [.32,.495,.67,.845];
  let remaining = count;
  return distances.map((distance,i) => {
    const total = distances.slice(i).reduce((a,b) => a+b,0);
    const n = Math.round(remaining*distance/total);
    remaining -= n;
    return {distance, n};
  });
}
function drawGroups() {
  const count = vk.groups.length;
  const rings = groupRings(count);
  const gap = rings.length === 1 ? .42 : rings[1].distance-rings[0].distance;
  const chord = Math.min(...rings.map(({distance,n}) =>
    n === 1 ? 1 : 2*distance*Math.sin(Math.PI/n)));
  const size = radius*Math.min(.125,.424*gap,.424*chord);
  const r = radius * .18;
  glow(0,0,r*1.6,'#277fff','38');
  circle(0,0,r,'#0e253b');
  circle(0,0,r,'#70aaff',1.5);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#b7d8ff';
  ctx.font = 'bold '+r*.46+'px Arial';
  ctx.fillText('ВК',0,-r*.15);
  ctx.font = r*.22+'px Arial';
  ctx.fillText(count+' / 100',0,r*.38);
  let index = 0;
  for (const [ring, layout] of rings.entries()) {
    const distance = radius*layout.distance;
    const n = layout.n;
    circle(0,0,distance,'#38618a88',.8);
    for (let j = 0; j < n; j++) {
      const group = vk.groups[index];
      const angle = tau*(j + (ring%2 ? .5 : 0))/n;
      const [x,y] = polar(angle,distance);
      const current = group.id === groupId;
      const color = current ? '#62f3d0' : '#81baff';
      line(...polar(angle,r),x,y,color+'27');
      glow(x,y,size*1.7,color,current?'59':'22');
      circle(x,y,size,current?'#113a3d':'#0e2035');
      circle(x,y,size,color,current?2:1);
      ctx.fillStyle = color;
      ctx.font = 'bold '+Math.max(7,Math.min(19,size*.77))+'px Arial';
      ctx.fillText(String(index+1),x,y,size*1.7);
      if (count<=12) {
        ctx.font = Math.max(9,Math.min(14,radius*.037))+'px Arial';
        ctx.fillStyle = '#e2efff';
        ctx.fillText(group.name.length>15 ? group.name.slice(0,14)+'…' : group.name,x,y+size+11,radius*.41);
      }
      targets.push({x,y,r:size*1.12,group,section:vkSection});
      index++;
    }
  }
}

function draw() {
  frame = null;
  if (!radius) return;
  seed = 267;
  targets = [];
  ctx.clearRect(0,0,width,height);
  ctx.save();
  ctx.translate(width/2 + offsetX,height/2 + offsetY);
  ctx.scale(scale,scale);
  background();
  if (groupMapActive()) {
    drawGroups();
  } else {
    sections.forEach(s => {
      ctx.globalAlpha = selected && selected !== s ? .38 : .92;
      outerGroup(s,s.index*step);
    });
    const focus = hovered || selected;
    if (focus) {
      ctx.globalAlpha = 1;
      for (const other of focus.related) {
        ctx.beginPath();
        ctx.moveTo(...polar(focus.index*step,.32*radius));
        ctx.quadraticCurveTo(0,0,...polar(other*step,.32*radius));
        ctx.strokeStyle = focus.color+'99';
        ctx.lineWidth = 1.2;
        ctx.stroke();
      }
    }
    sections.forEach(s => {
      ctx.globalAlpha = focus && focus !== s && !focus.related.includes(s.index) ? .46 : 1;
      sector(s);
    });
    ctx.globalAlpha = 1;
    core();
  }
  ctx.restore();
  $('percent').textContent = Math.round(scale*100)+'%';
}
function render() {
  if (!frame) frame = requestAnimationFrame(draw);
}
new ResizeObserver(() => {
  if (!canvas.clientWidth) return;
  width = canvas.clientWidth;
  height = canvas.clientHeight;
  radius = Math.min(width*.463,height*.449);
  const ratio = Math.min(devicePixelRatio, 2.5);
  canvas.width = width*ratio;
  canvas.height = height*ratio;
  ctx.setTransform(ratio,0,0,ratio,0,0);
  home();
}).observe(canvas);
logo.addEventListener('load', render);

function hit(x,y) {
  const X = (x-width/2-offsetX)/scale, Y = (y-height/2-offsetY)/scale;
  const r = Math.hypot(X,Y)/radius;
  if (r < .18) return {core:true};
  const match = targets.find(t => t.r ? Math.hypot(t.x-X,t.y-Y) < t.r :
    Math.abs(t.x-X)<t.rx && Math.abs(t.y-Y)<t.ry);
  if (match) return match;
  if (groupMapActive()) return;
  const angle = (Math.atan2(X,-Y)+tau)/step;
  if (r>.3 && r<.62 && Math.abs(angle-Math.round(angle))<.43) {
    const section = sections[Math.round(angle)%sections.length];
    const topic = section.topics[Math.round((angle-Math.round(angle))*step/topicStep+2.5)];
    return {section,topic};
  }
}
function choose(section) {
  selected = section;
  $('selection').hidden = !section;
  $('total').textContent = groupMapActive() ? 'Группы ВК' : sections.reduce((n,s)=>n+s.topics.length,0)+' тем';
  $('count').textContent = groupMapActive() ? vk.groups.length+' / 100' : sections.length+' разделов';
  $('configureSection').lastChild.textContent = section === vkSection ? 'Группы' : 'Настроить';
  $('configureSection').hidden = section !== personalitySection && section !== vkSection;
  $('discuss').innerHTML = icon('chat');
  $('discuss').append('Обсудить' + (section ? ' · '+section.name : ''));
  $('scope').querySelector('span').textContent = section?.name || 'Вся карта';
  clearHover();
  render();
}
function clearHover() {
  if (hovered) render();
  hovered = null;
  $('tooltip').hidden = true;
  canvas.style.cursor = 'grab';
}
function clampOffset() {
  offsetX = Math.max(-radius*scale, Math.min(radius*scale,offsetX));
  offsetY = Math.max(-radius*scale, Math.min(radius*scale,offsetY));
}
function zoom(factor, x=width/2, y=height/2) {
  const next = Math.max(.55, Math.min(4,scale*factor));
  offsetX += (x-width/2-offsetX)*(1-next/scale);
  offsetY += (y-height/2-offsetY)*(1-next/scale);
  scale = next;
  clampOffset();
  clearHover();
  render();
}
function home() {
  scale = 1;
  offsetX = offsetY = 0;
  clearHover();
  render();
}
$('minus').onclick = () => zoom(1/1.2);
$('plus').onclick = () => zoom(1.2);
$('reset').onclick = home;
$('percent').onclick = home;
$('clear').onclick = () => choose(null);
const main = document.querySelector('main');
function expand() {
  const wide = main.classList.toggle('wide');
  $('expand').innerHTML = icon(wide ? 'shrink':'expand');
  $('expand').title = $('expand').ariaLabel = wide ? 'Свернуть карту':'Развернуть карту';
}
$('expand').onclick = expand;
canvas.onwheel = e => {
  e.preventDefault();
  zoom(Math.exp(-e.deltaY*.0015),e.offsetX,e.offsetY);
};
let drag;
canvas.onpointerdown = e => {
  if (!e.isPrimary || e.button !== 0) return;
  canvas.setPointerCapture(e.pointerId);
  drag = {x:e.offsetX,y:e.offsetY, ox:offsetX,oy:offsetY,moved:false};
  clearHover();
  canvas.style.cursor = 'grabbing';
};
canvas.onpointermove = e => {
  if (!e.isPrimary) return;
  const x = e.offsetX, y = e.offsetY;
  if (drag) {
    if (Math.hypot(x-drag.x,y-drag.y)>4) drag.moved = true;
    if (drag.moved) {
      offsetX = drag.ox+x-drag.x;
      offsetY = drag.oy+y-drag.y;
      clampOffset();
      render();
    }
    return;
  }
  const match = hit(x,y);
  if (!match) return clearHover();
  if (hovered !== match.section) render();
  hovered = match.section;
  canvas.style.cursor = 'pointer';
  const tip = $('tooltip');
  tip.hidden = false;
  tip.textContent = match.group ? match.group.name + ' · ' + vkNumber(match.group.members) : match.core ? 'Вся карта' : match.section.name+' · '+(match.topic || '6 тем');
  tip.style.left = Math.max(4, Math.min(width-tip.offsetWidth-8,x+14))+'px';
  tip.style.top = (y < 58 ? y+16 : y-tip.offsetHeight-12)+'px';
};
canvas.onpointerleave = clearHover;
canvas.onpointerup = e => {
  if (!drag || !e.isPrimary) return;
  if (!drag.moved) {
    const match = hit(e.offsetX,e.offsetY);
    if (match?.group) {
      groupId = match.group.id;
      if (!busy) openSettings('vk');
      render();
    } else if (!groupMapActive() || match?.core) {
      choose(match?.section || null);
    }
  }
  drag = null;
  clearHover();
};
canvas.onpointercancel = () => { drag = null; clearHover(); };
canvas.onkeydown = e => {
  if (['+','='].includes(e.key)) zoom(1.2);
  if (e.key === '-') zoom(1/1.2);
  if (e.key === '0') home();
  if (e.key.startsWith('Arrow')) {
    e.preventDefault();
    offsetX += (e.key==='ArrowRight')*30 - (e.key==='ArrowLeft')*30;
    offsetY += (e.key==='ArrowDown')*30 - (e.key==='ArrowUp')*30;
    clampOffset();
    render();
  }
};

// Keep the point between two fingers stationary while scaling.
let pinchDistance;
function distance(touches) {
  const [a,b] = touches;
  return Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY);
}
canvas.ontouchstart = e => {
  if (e.touches.length === 2) {
    drag = null;
    pinchDistance = distance(e.touches);
  }
};
canvas.ontouchmove = e => {
  if (e.touches.length !== 2 || !pinchDistance) return;
  const [a,b] = e.touches;
  const bounds = canvas.getBoundingClientRect();
  const next = distance(e.touches);
  zoom(next/pinchDistance,(a.clientX+b.clientX)/2-bounds.left,(a.clientY+b.clientY)/2-bounds.top);
  pinchDistance = next;
};
canvas.ontouchend = () => { pinchDistance = null; };
