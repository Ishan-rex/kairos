import { useEffect, useRef } from "react";

export default function AmbientBackground({ intensity = "high" }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let rafId = null;
    let width = (canvas.width = window.innerWidth);
    let height = (canvas.height = window.innerHeight);
    const mouse = { x: -1000, y: -1000 };

    const count = intensity === "high" ? Math.min(62, Math.floor((width * height) / 24000)) : 28;
    const particles = Array.from({ length: count }, () => ({
      x: Math.random() * width,
      y: Math.random() * height,
      vx: (Math.random() - 0.5) * 0.28,
      vy: (Math.random() - 0.5) * 0.24,
      r: Math.random() * 1.45 + 0.45,
      hue: Math.random() > 0.35 ? "167,139,250" : "56,189,248",
      a: Math.random() * 0.42 + 0.14,
    }));

    function drawFrame() {
      ctx.clearRect(0, 0, width, height);

      for (let i = 0; i < particles.length; i++) {
        const p = particles[i];
        if (!prefersReduced) {
          p.x += p.vx;
          p.y += p.vy;
          if (p.x < -10) p.x = width + 10;
          if (p.x > width + 10) p.x = -10;
          if (p.y < -10) p.y = height + 10;
          if (p.y > height + 10) p.y = -10;
        }

        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(${p.hue},${intensity === "high" ? p.a : p.a * 0.6})`;
        ctx.fill();

        // Subtle neural links near cursor on high-intensity views
        if (intensity === "high") {
          const dxm = p.x - mouse.x;
          const dym = p.y - mouse.y;
          const dm = Math.hypot(dxm, dym);
          if (dm < 170) {
            ctx.beginPath();
            ctx.moveTo(p.x, p.y);
            ctx.lineTo(mouse.x, mouse.y);
            ctx.strokeStyle = `rgba(139,92,246,${(1 - dm / 170) * 0.22})`;
            ctx.lineWidth = 0.8;
            ctx.stroke();
          }

          for (let j = i + 1; j < particles.length; j++) {
            const q = particles[j];
            const dist = Math.hypot(p.x - q.x, p.y - q.y);
            if (dist < 115) {
              ctx.beginPath();
              ctx.moveTo(p.x, p.y);
              ctx.lineTo(q.x, q.y);
              ctx.strokeStyle = `rgba(129,140,248,${(1 - dist / 115) * 0.1})`;
              ctx.lineWidth = 0.65;
              ctx.stroke();
            }
          }
        }
      }

      if (!prefersReduced) {
        rafId = requestAnimationFrame(drawFrame);
      }
    }

    function onResize() {
      width = canvas.width = window.innerWidth;
      height = canvas.height = window.innerHeight;
    }

    function onMove(e) {
      mouse.x = e.clientX;
      mouse.y = e.clientY;
    }

    function onLeave() {
      mouse.x = -1000;
      mouse.y = -1000;
    }

    window.addEventListener("resize", onResize);
    if (intensity === "high") {
      window.addEventListener("pointermove", onMove, { passive: true });
      window.addEventListener("pointerleave", onLeave);
    }

    drawFrame();

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerleave", onLeave);
    };
  }, [intensity]);

  return (
    <div className={`ambient-root ambient-${intensity}`} aria-hidden="true">
      <div className="ambient-aurora orb-1" />
      <div className="ambient-aurora orb-2" />
      <div className="ambient-aurora orb-3" />
      <div className="ambient-grid" />
      <svg className="ambient-beams" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice">
        <defs>
          <linearGradient id="beamViolet" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="rgba(139,92,246,0)" />
            <stop offset="50%" stopColor="rgba(167,139,250,0.45)" />
            <stop offset="100%" stopColor="rgba(56,189,248,0)" />
          </linearGradient>
          <linearGradient id="beamCyan" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="rgba(56,189,248,0)" />
            <stop offset="50%" stopColor="rgba(96,165,250,0.35)" />
            <stop offset="100%" stopColor="rgba(168,85,247,0)" />
          </linearGradient>
        </defs>
        <path
          className="beam-path b1"
          d="M-120,260 C280,80 620,420 1560,120"
          fill="none"
          stroke="url(#beamViolet)"
          strokeWidth="1.5"
        />
        <path
          className="beam-path b2"
          d="M-100,620 C360,380 860,720 1560,380"
          fill="none"
          stroke="url(#beamCyan)"
          strokeWidth="1.3"
        />
        <path
          className="beam-path b3"
          d="M120,-60 C460,340 980,220 1320,960"
          fill="none"
          stroke="url(#beamViolet)"
          strokeWidth="1"
        />
      </svg>
      <canvas ref={canvasRef} className="ambient-canvas" />
      <div className="ambient-noise" />
    </div>
  );
}
