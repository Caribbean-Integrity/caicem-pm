// Home page intro: a starfield ("universe") with "Caicem PM" written in gold script.
// Plays once per browser session. Click, tap, Esc or "Skip" ends it early.
(function () {
  const intro = document.getElementById("intro");
  if (!intro) return;

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let seen = false;
  try { seen = sessionStorage.getItem("caicem-intro-seen") === "1"; } catch (e) { /* storage blocked */ }
  if (seen || reduceMotion) { intro.remove(); return; }
  try { sessionStorage.setItem("caicem-intro-seen", "1"); } catch (e) { /* storage blocked */ }

  document.documentElement.classList.add("intro-playing");  // stops the page scrolling underneath

  // ---- Starfield --------------------------------------------------------
  const canvas = intro.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  let W, H, stars = [];
  function resize() {
    const dpr = window.devicePixelRatio || 1;
    W = window.innerWidth; H = window.innerHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const count = Math.round((W * H) / 3500);
    stars = Array.from({length: count}, () => ({
      x: Math.random() * W, y: Math.random() * H,
      r: Math.random() < 0.08 ? 1.2 + Math.random() * 1.2 : 0.3 + Math.random() * 0.9,
      phase: Math.random() * Math.PI * 2, speed: 0.6 + Math.random() * 1.8,
      gold: Math.random() < 0.15,
    }));
  }
  resize();
  window.addEventListener("resize", resize);

  const start = performance.now();
  let running = true;
  function frame(now) {
    if (!running) return;
    const t = (now - start) / 1000;
    ctx.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H / 2;
    for (const s of stars) {
      // Gentle drift away from the centre, like moving slowly through space.
      const dx = s.x - cx, dy = s.y - cy;
      s.x += dx * 0.0009; s.y += dy * 0.0009;
      if (s.x < 0 || s.x > W || s.y < 0 || s.y > H) {
        s.x = cx + (Math.random() - 0.5) * W * 0.3; s.y = cy + (Math.random() - 0.5) * H * 0.3;
      }
      const twinkle = 0.45 + 0.55 * Math.abs(Math.sin(t * s.speed + s.phase));
      ctx.globalAlpha = Math.min(1, t / 0.6) * twinkle;
      ctx.fillStyle = s.gold ? "#f3d36b" : "#ffffff";
      ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  // ---- Ending -----------------------------------------------------------
  let ended = false;
  function end() {
    if (ended) return;
    ended = true;
    intro.classList.add("intro-out");
    document.documentElement.classList.remove("intro-playing");
    setTimeout(() => { running = false; intro.remove(); }, 900);
  }
  const DURATION = 4600;
  const timer = setTimeout(end, DURATION);
  const skip = () => { clearTimeout(timer); end(); };
  intro.addEventListener("click", skip);
  document.addEventListener("keydown", e => { if (e.key === "Escape" || e.key === "Enter") skip(); });

  // Start the writing animation once the script font has loaded, so letters don't jump.
  const go = () => intro.classList.add("intro-go");
  if (document.fonts && document.fonts.load) {
    Promise.race([document.fonts.load('120px "Great Vibes"'), new Promise(r => setTimeout(r, 1200))]).then(go);
  } else {
    go();
  }
})();
