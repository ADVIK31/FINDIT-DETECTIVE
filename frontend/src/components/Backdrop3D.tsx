import { useEffect, useRef } from 'react';

interface Backdrop3DProps {
  dimmed: boolean;
}

const CARDS: Array<[string, string, string]> = [
  ['Wallet', 'FOUND', '#d9b97a'],
  ['Keys', 'LOST', '#e8484d'],
  ['Backpack', 'FOUND', '#7fb3d5'],
  ['Phone', 'LOST', '#f4efe6'],
  ['ID card', 'FOUND', '#e8cb87'],
  ['Bottle', 'LOST', '#94dc96'],
  ['Umbrella', 'FOUND', '#e8484d'],
  ['Laptop', 'LOST', '#a9a49b'],
];

function project3D(
  x: number,
  y: number,
  z: number,
  cx: number,
  cy: number,
  fovScale: number,
): [number, number] | null {
  // Camera sits at z = 0 looking along -Z, matching PerspectiveCamera(72deg)
  const depth = -z;
  if (depth <= 0.15) return null;
  const s = fovScale / depth;
  return [cx + x * s, cy - y * s];
}

export function Backdrop3D({ dimmed }: Backdrop3DProps) {
  const glRef = useRef<HTMLCanvasElement | null>(null);
  const dustRef = useRef<HTMLCanvasElement | null>(null);
  const glowRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    document.body.classList.toggle('in', dimmed);
  }, [dimmed]);

  useEffect(() => {
    if (typeof window === 'undefined' || import.meta.env.MODE === 'test') return;
    const reducedMotion = Boolean(
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches,
    );
    const finePointer = Boolean(
      window.matchMedia?.('(hover: hover) and (pointer: fine)').matches,
    );

    const glCanvas = glRef.current;
    const dustCanvas = dustRef.current;
    const glowEl = glowRef.current;
    const gctx = glCanvas?.getContext('2d') ?? null;
    const dctx = dustCanvas?.getContext('2d') ?? null;

    let w = window.innerWidth;
    let h = window.innerHeight;
    let dpr = Math.min(window.devicePixelRatio || 1, 1.75);

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      w = window.innerWidth;
      h = window.innerHeight;
      if (glCanvas && gctx) {
        glCanvas.width = Math.floor(w * dpr);
        glCanvas.height = Math.floor(h * dpr);
        gctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      if (dustCanvas && dctx) {
        dustCanvas.width = Math.floor(w * dpr);
        dustCanvas.height = Math.floor(h * dpr);
        dctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
    };
    resize();

    interface TunnelItem {
      angle: number;
      radius: number;
      baseZ: number;
      cardIdx: number;
      dir: number;
    }

    const items: TunnelItem[] = [];
    const DEPTH = 50;
    [
      [3.4, 10],
      [5.2, 14],
      [7.0, 18],
    ].forEach(([radius, count], ri) => {
      for (let d = 0; d < 10; d++) {
        for (let i = 0; i < count; i++) {
          items.push({
            angle: (i / count) * Math.PI * 2 + d * 0.35 * (ri % 2 ? -1 : 1),
            radius,
            baseZ: -d * 5,
            cardIdx: (i * 3 + d * 5 + ri) % CARDS.length,
            dir: ri % 2 ? -1 : 1,
          });
        }
      }
    });

    const particles = Array.from({ length: 70 }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      r: Math.random() * 1.6 + 0.4,
      s: Math.random() * 0.4 + 0.1,
      a: Math.random() * 0.5 + 0.2,
    }));

    let offset = 0;
    let rotZ = 0;
    let boost = 0;
    let mx = w * 0.5;
    let my = h * 0.4;
    let tx = 0;
    let ty = 0;
    let camX = 0;
    let camY = 0;
    let camRot = 0;
    let last = performance.now();
    let rafId = 0;

    const diveWin = window as unknown as { __finditDive?: () => void };
    diveWin.__finditDive = () => {
      boost = reducedMotion ? 0 : 34;
    };

    const onPointerMove = (e: PointerEvent) => {
      if (e.pointerType === 'mouse') {
        mx = e.clientX;
        my = e.clientY;
        tx = (e.clientX / Math.max(1, w) - 0.5) * 1.2;
        ty = (e.clientY / Math.max(1, h) - 0.5) * -1.2;
      }
      if (!reducedMotion && finePointer) {
        const tiltEl = (e.target as HTMLElement | null)?.closest('.tilt') as HTMLElement | null;
        if (tiltEl) {
          const r = tiltEl.getBoundingClientRect();
          const px = (e.clientX - r.left) / Math.max(1, r.width);
          const py = (e.clientY - r.top) / Math.max(1, r.height);
          tiltEl.style.setProperty('--mx', `${px * 100}%`);
          tiltEl.style.setProperty('--my', `${py * 100}%`);
          tiltEl.style.setProperty('--ry', `${(px - 0.5) * 6}deg`);
          tiltEl.style.setProperty('--rx', `${(0.5 - py) * 6}deg`);
        }

        const pillEl = (e.target as HTMLElement | null)?.closest('.pill') as HTMLElement | null;
        document.querySelectorAll<HTMLElement>('.pill.mg').forEach((q) => {
          if (q !== pillEl) {
            q.style.removeProperty('--bx');
            q.style.removeProperty('--by');
            q.classList.remove('mg');
          }
        });
        if (pillEl && e.pointerType === 'mouse') {
          const r = pillEl.getBoundingClientRect();
          pillEl.classList.add('mg');
          pillEl.style.setProperty('--bx', `${(e.clientX - r.left - r.width / 2) * 0.22}px`);
          pillEl.style.setProperty('--by', `${(e.clientY - r.top - r.height / 2) * 0.3}px`);
        }
      }
    };

    const onPointerOut = (e: PointerEvent) => {
      const tiltEl = (e.target as HTMLElement | null)?.closest?.('.tilt') as HTMLElement | null;
      if (tiltEl && !tiltEl.contains(e.relatedTarget as Node | null)) {
        tiltEl.style.setProperty('--rx', '0deg');
        tiltEl.style.setProperty('--ry', '0deg');
      }
    };

    const onPointerDown = (e: PointerEvent) => {
      if (reducedMotion) return;
      const trg = (e.target as HTMLElement | null)?.closest('button, a, .seg span');
      if (!trg) return;
      const p = document.createElement('i');
      p.className = 'pulse';
      p.style.left = `${e.clientX}px`;
      p.style.top = `${e.clientY}px`;
      document.body.append(p);
      window.setTimeout(() => p.remove(), 750);
    };

    const onWheel = (e: WheelEvent) => {
      if (!reducedMotion) boost = Math.min(40, boost + Math.abs(e.deltaY) * 0.02);
    };

    let lastSy = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      if (!reducedMotion) boost = Math.min(40, boost + Math.abs(y - lastSy) * 0.05);
      lastSy = y;
      const rail = document.querySelector<HTMLElement>('.rail');
      if (rail) {
        const max = document.documentElement.scrollHeight - window.innerHeight;
        rail.style.setProperty('--sc', String(max > 0 ? y / max : 0));
      }
    };

    const drawTunnelFrame = () => {
      if (!gctx) return;
      gctx.clearRect(0, 0, w, h);
      const cx = w * 0.5;
      const cy = h * 0.5;
      // Vertical 72deg FOV matches Three.PerspectiveCamera(72, ...)
      const fovScale = h / (2 * Math.tan((72 * Math.PI) / 360));
      const fov = 72 + boost * 0.6;
      const dynamicScale = h / (2 * Math.tan((fov * Math.PI) / 360));
      const useScale = Number.isFinite(dynamicScale) ? dynamicScale : fovScale;

      // Golden tunnel rings
      for (let d = 0; d < 10; d++) {
        const z = ((((d * -5 - 2.5 + offset) % DEPTH) + DEPTH) % DEPTH) - DEPTH + 4;
        const depth = -z;
        if (depth <= 0.4 || depth > 44) continue;
        const fog = Math.max(0, Math.min(1, 1 - (depth - 6) / 38));
        const rPx = (2.72 * useScale) / depth;
        const dx = -camX * (useScale / depth);
        const dy = camY * (useScale / depth);
        gctx.strokeStyle = `rgba(217, 185, 122, ${(0.55 * fog).toFixed(3)})`;
        gctx.lineWidth = Math.max(0.8, (0.04 * useScale) / depth);
        gctx.beginPath();
        gctx.arc(cx + dx, cy + dy, rPx, 0, Math.PI * 2);
        gctx.stroke();
      }

      // Compute camera-space sorted cards with exact 3D lookAt(0,0,z) perspective quad projection
      const cardsWithDepth = items
        .map((it) => {
          const z = ((((it.baseZ + offset) % DEPTH) + DEPTH) % DEPTH) - DEPTH + 4;
          const depth = -z;
          return { it, z, depth };
        })
        .filter((item) => item.depth > 0.6 && item.depth < 44)
        .sort((a, b) => b.depth - a.depth);

      const hw = 0.85; // Half of PlaneGeometry(1.7, 1.12)
      const hh = 0.56;

      for (const { it, z, depth } of cardsWithDepth) {
        const fog = Math.max(0, Math.min(1, 1 - (depth - 6) / 38));
        if (fog <= 0.03) continue;

        const a = it.angle + rotZ;
        const ca = Math.cos(a);
        const sa = Math.sin(a);
        // Plane center in rotated group
        const px0 = ca * it.radius;
        const py0 = sa * it.radius;

        // PlaneGeometry(1.7, 1.12) facing (0, 0, 0) broadside just like Three.js lookAt(0, 0, 0):
        // local horizontal U runs circumferentially along tangent; local vertical V runs radially inward toward (0,0,0)
        const txVecX = -sa * hw;
        const txVecY = ca * hw;
        const normLen = Math.hypot(it.radius, z) || 1;
        const depthFacing = -z / normLen; // ~0.85-0.98 so cards face camera cleanly broadside
        const radialTiltZ = (it.radius / normLen) * hh;
        const rxVecX = -ca * hh * depthFacing;
        const rxVecY = -sa * hh * depthFacing;

        const pTL = project3D(px0 - txVecX + rxVecX - camX, py0 - txVecY + rxVecY - camY, z + radialTiltZ, cx, cy, useScale);
        const pTR = project3D(px0 + txVecX + rxVecX - camX, py0 + txVecY + rxVecY - camY, z + radialTiltZ, cx, cy, useScale);
        const pBR = project3D(px0 + txVecX - rxVecX - camX, py0 + txVecY - rxVecY - camY, z - radialTiltZ, cx, cy, useScale);
        const pBL = project3D(px0 - txVecX - rxVecX - camX, py0 - txVecY - rxVecY - camY, z - radialTiltZ, cx, cy, useScale);
        if (!pTL || !pTR || !pBR || !pBL) continue;

        const minX = Math.min(pTL[0], pTR[0], pBR[0], pBL[0]);
        const maxX = Math.max(pTL[0], pTR[0], pBR[0], pBL[0]);
        const minY = Math.min(pTL[1], pTR[1], pBR[1], pBL[1]);
        const maxY = Math.max(pTL[1], pTR[1], pBR[1], pBL[1]);
        if (maxX < 0 || minX > w || maxY < 0 || minY > h || maxX - minX < 8) continue;

        const [title, status, color] = CARDS[it.cardIdx];

        gctx.save();
        gctx.globalAlpha = fog;
        gctx.beginPath();
        gctx.moveTo(pTL[0], pTL[1]);
        gctx.lineTo(pTR[0], pTR[1]);
        gctx.lineTo(pBR[0], pBR[1]);
        gctx.lineTo(pBL[0], pBL[1]);
        gctx.closePath();
        gctx.fillStyle = '#141111';
        gctx.fill();
        gctx.save();
        gctx.globalAlpha = fog * 0.16;
        gctx.fillStyle = color;
        gctx.fill();
        gctx.restore();
        gctx.strokeStyle = color;
        gctx.lineWidth = Math.max(0.8, (0.03 * useScale) / depth);
        gctx.stroke();

        // Orient text basis so screen-space determinant is always positive (never mirror-flipped)
        let ux = (pTR[0] - pTL[0]) / 256;
        let uy = (pTR[1] - pTL[1]) / 256;
        let vx = (pBL[0] - pTL[0]) / 168;
        let vy = (pBL[1] - pTL[1]) / 168;
        let ox = pTL[0];
        let oy = pTL[1];
        const rawDet = ux * vy - uy * vx;
        if (rawDet < 0) {
          // Swap left/right edge origin so text reads forward instead of mirrored
          ux = (pTL[0] - pTR[0]) / 256;
          uy = (pTL[1] - pTR[1]) / 256;
          vx = (pBR[0] - pTR[0]) / 168;
          vy = (pBR[1] - pTR[1]) / 168;
          ox = pTR[0];
          oy = pTR[1];
        }
        const det = Math.abs(ux * vy - uy * vx);
        if (det > 0.03) {
          gctx.save();
          gctx.transform(ux, uy, vx, vy, ox, oy);
          gctx.globalAlpha = fog;
          gctx.fillStyle = color;
          gctx.font = '700 15px monospace';
          gctx.fillText(status, 20, 38);
          gctx.fillStyle = '#f4efe6';
          gctx.font = '46px Georgia, serif';
          gctx.fillText(title, 20, 104);
          gctx.fillStyle = 'rgba(255,255,255,0.25)';
          gctx.fillRect(20, 128, 150, 6);
          gctx.fillRect(20, 142, 90, 6);
          gctx.restore();
        }
        gctx.restore();
      }
    };

    const drawDustFrame = () => {
      if (!dctx) return;
      dctx.clearRect(0, 0, w, h);
      for (const p of particles) {
        const dx = p.x - mx;
        const dy = p.y - my;
        const d = Math.hypot(dx, dy) || 1;
        if (d < 140) {
          p.x += (dx / d) * (140 - d) * 0.04;
          p.y += (dy / d) * (140 - d) * 0.04;
        }
        p.y -= p.s + boost * 0.25;
        if (p.y < -5) {
          p.y = h + 5;
          p.x = Math.random() * w;
        }
        dctx.globalAlpha = p.a;
        dctx.fillStyle = '#f6e7bd';
        dctx.beginPath();
        dctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        dctx.fill();
      }
    };

    const loop = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      boost *= 0.95;
      offset = (offset + (2 + boost) * dt) % DEPTH;
      rotZ += (0.1 + boost * 0.03) * dt;
      camRot += (tx * 0.12 - camRot) * 0.05;
      camX += (tx - camX) * 0.04;
      camY += (ty - camY) * 0.04;

      if (glowEl && finePointer) {
        glowEl.style.transform = `translate(${mx}px, ${my}px)`;
      }
      const ttl = document.getElementById('login-title');
      if (ttl && !dimmed && finePointer) {
        ttl.style.transform = `perspective(1200px) rotateY(${(mx / Math.max(1, w) - 0.5) * 8}deg) rotateX(${(my / Math.max(1, h) - 0.5) * -6}deg)`;
      }

      drawTunnelFrame();
      drawDustFrame();
      rafId = requestAnimationFrame(loop);
    };

    window.addEventListener('resize', resize);
    window.addEventListener('pointermove', onPointerMove, { passive: true });
    document.addEventListener('pointerout', onPointerOut);
    document.addEventListener('pointerdown', onPointerDown);
    window.addEventListener('wheel', onWheel, { passive: true });
    window.addEventListener('scroll', onScroll, { passive: true });

    if (reducedMotion) {
      drawTunnelFrame();
    } else {
      rafId = requestAnimationFrame(loop);
    }

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('pointermove', onPointerMove);
      document.removeEventListener('pointerout', onPointerOut);
      document.removeEventListener('pointerdown', onPointerDown);
      window.removeEventListener('wheel', onWheel);
      window.removeEventListener('scroll', onScroll);
    };
  }, [dimmed]);

  return (
    <>
      <canvas id="gl" ref={glRef} aria-hidden="true" />
      <div className="vig" aria-hidden="true" />
      <canvas id="dust" ref={dustRef} aria-hidden="true" />
      <div id="glow" ref={glowRef} aria-hidden="true" />
    </>
  );
}
