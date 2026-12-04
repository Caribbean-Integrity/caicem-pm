// Full-page confetti burst. Call celebrate() to fire it.
// No external libraries; draws on a temporary canvas that removes itself.
(function () {
  const COLORS = ["#0f6e7a", "#2e9e5b", "#e0a106", "#d64545", "#4f8f99", "#7b5cd6", "#f27fb2"];

  window.celebrate = function () {
    // Respect people who have asked their device to reduce motion.
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-hidden", "true");
    Object.assign(canvas.style, {
      position: "fixed", inset: "0", width: "100vw", height: "100vh",
      pointerEvents: "none", zIndex: "9999",
    });
    document.body.appendChild(canvas);
    const ctx = canvas.getContext("2d");
    const dpr = window.devicePixelRatio || 1;
    const W = window.innerWidth, H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.scale(dpr, dpr);

    // Pieces start spread across the top of the screen and from both lower corners,
    // so the whole page is covered.
    const pieces = [];
    const count = Math.min(260, Math.round(W / 4));
    for (let i = 0; i < count; i++) {
      const source = i % 3;
      let x, y, vx, vy;
      if (source === 0) {            // rain from the top
        x = Math.random() * W; y = -20 - Math.random() * H * 0.5;
        vx = (Math.random() - 0.5) * 3; vy = 2 + Math.random() * 3;
      } else {                       // cannons from bottom-left / bottom-right
        const left = source === 1;
        x = left ? 0 : W; y = H;
        vx = (left ? 1 : -1) * (3 + Math.random() * 9);  // toward the middle
        vy = -(H / 45 + Math.random() * H / 60);          // upward, scaled to screen height
      }
      pieces.push({
        x, y, vx, vy,
        w: 6 + Math.random() * 6, h: 8 + Math.random() * 8,
        color: COLORS[Math.floor(Math.random() * COLORS.length)],
        rot: Math.random() * Math.PI, spin: (Math.random() - 0.5) * 0.3,
        wobble: Math.random() * 10, round: Math.random() < 0.3,
      });
    }

    const start = performance.now();
    const DURATION = 3500;
    function frame(now) {
      const t = now - start;
      ctx.clearRect(0, 0, W, H);
      const fade = t > DURATION - 800 ? Math.max(0, (DURATION - t) / 800) : 1;
      ctx.globalAlpha = fade;
      for (const p of pieces) {
        p.vy += 0.25;                  // gravity
        p.vx *= 0.99; p.vy *= 0.99;    // air resistance
        p.wobble += 0.1;
        p.x += p.vx + Math.sin(p.wobble) * 0.6;
        p.y += p.vy;
        p.rot += p.spin;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.color;
        if (p.round) {
          ctx.beginPath(); ctx.arc(0, 0, p.w / 2, 0, Math.PI * 2); ctx.fill();
        } else {
          // Flip the height with the wobble so the strip looks like it's tumbling.
          ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h * Math.cos(p.wobble));
        }
        ctx.restore();
      }
      if (t < DURATION) requestAnimationFrame(frame);
      else canvas.remove();
    }
    requestAnimationFrame(frame);
  };
})();
