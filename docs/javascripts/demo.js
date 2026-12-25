// Browser ports of the programs shown beside the window on the landing page. Each
// demo follows its Python source line for line, so what runs here is what the
// code says. Coordinates are Play-Kit's: 800x600 logical pixels, x/y at the center.

(function () {
  "use strict";

  const W = 800;
  const H = 600;
  const BACKGROUND = "#111318";

  const KEY_NAMES = {
    ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down",
    " ": "space", Shift: "shift", Escape: "escape",
  };

  function keyName(event) {
    return KEY_NAMES[event.key] || event.key.toLowerCase();
  }

  function makeInput(canvas) {
    const down = new Set();
    let pressed = new Set();
    const mouse = { x: -1, y: -1, pressed: new Set(), down: new Set() };

    canvas.addEventListener("keydown", (e) => {
      const name = keyName(e);
      if (!down.has(name)) pressed.add(name);
      down.add(name);
      if (name in { left: 1, right: 1, up: 1, down: 1, space: 1 }) e.preventDefault();
      if (name === "escape") canvas.blur();
    });
    canvas.addEventListener("keyup", (e) => down.delete(keyName(e)));
    canvas.addEventListener("blur", () => down.clear());
    canvas.addEventListener("pointermove", (e) => {
      const r = canvas.getBoundingClientRect();
      mouse.x = ((e.clientX - r.left) / r.width) * W;
      mouse.y = ((e.clientY - r.top) / r.height) * H;
    });
    canvas.addEventListener("pointerleave", () => { mouse.x = mouse.y = -1; });
    canvas.addEventListener("pointerdown", (e) => {
      canvas.focus();
      if (e.button === 0) {
        mouse.pressed.add("left");
        mouse.down.add("left");
        canvas.setPointerCapture(e.pointerId);
      }
    });
    canvas.addEventListener("pointerup", (e) => {
      if (e.button === 0) mouse.down.delete("left");
    });

    return {
      mouse,
      isDown: (...names) => names.some((n) => down.has(n)),
      wasPressed: (name) => pressed.has(name),
      wasClicked: (name) => mouse.pressed.has(name),
      isMouseDown: (name) => mouse.down.has(name),
      endFrame() {
        pressed = new Set();
        mouse.pressed.clear();
      },
    };
  }

  function circle(ctx, o) {
    ctx.save();
    ctx.globalAlpha = o.opacity ?? 1;
    ctx.beginPath();
    ctx.arc(o.x, o.y, o.radius, 0, Math.PI * 2);
    if (o.fill) {
      ctx.fillStyle = o.fill;
      ctx.fill();
    }
    ctx.restore();
  }

  // Outlines are measured inward from the edge, as in Play-Kit.
  function rectangle(ctx, o) {
    ctx.save();
    ctx.globalAlpha = o.opacity ?? 1;
    ctx.translate(o.x, o.y);
    ctx.rotate(((o.rotation || 0) * Math.PI) / 180);
    if (o.fill) {
      ctx.fillStyle = o.fill;
      ctx.fillRect(-o.width / 2, -o.height / 2, o.width, o.height);
    }
    if (o.outline) {
      const w = o.outlineWidth ?? 2;
      ctx.strokeStyle = o.outline;
      ctx.lineWidth = w;
      ctx.strokeRect(-o.width / 2 + w / 2, -o.height / 2 + w / 2, o.width - w, o.height - w);
    }
    ctx.restore();
  }

  function floor(ctx) {
    rectangle(ctx, { x: 400, y: 590, width: 800, height: 20, fill: "#2a3340" });
  }

  const COLORS = ["#ff6b35", "#f7c548", "#ff3864", "#2ec4b6", "#9b5de5"];
  const uniform = (a, b) => a + Math.random() * (b - a);

  const DEMOS = [
    {
      title: "Particles",
      create() {
        return { emitter: { x: 400, y: 300, radius: 6, fill: "white" }, particles: [], toEmit: 0, time: 0 };
      },
      update(s, dt, input) {
        const PER_SECOND = 240, LIFETIME = 1.8, GRAVITY = 520, FLOOR_Y = 580;
        s.time += dt;
        const e = s.emitter;
        if (input.isMouseDown("left")) {
          e.x = input.mouse.x;
          e.y = input.mouse.y;
        } else {
          e.x = 400 + 260 * Math.sin(s.time * 1.1);
          e.y = 280 + 120 * Math.sin(s.time * 2.2);
        }

        s.toEmit += PER_SECOND * dt;
        while (s.toEmit >= 1) {
          const angle = uniform(0, 2 * Math.PI);
          const speed = uniform(60, 240);
          const size = uniform(5, 11);
          s.particles.push({
            vx: Math.cos(angle) * speed,
            vy: Math.sin(angle) * speed - 260,
            spin: uniform(-540, 540),
            age: 0,
            shape: {
              x: e.x, y: e.y, width: size, height: size,
              fill: COLORS[Math.floor(Math.random() * COLORS.length)], rotation: 45,
            },
          });
          s.toEmit -= 1;
        }

        const alive = [];
        for (const p of s.particles) {
          p.age += dt;
          if (p.age >= LIFETIME) continue;
          p.vy += GRAVITY * dt;
          p.shape.x += p.vx * dt;
          p.shape.y += p.vy * dt;
          if (p.shape.y > FLOOR_Y) {
            p.shape.y = FLOOR_Y;
            p.vy *= -0.55;
            p.vx *= 0.8;
          }
          p.shape.rotation += p.spin * dt;
          p.shape.opacity = 1 - p.age / LIFETIME;
          alive.push(p);
        }
        s.particles = alive;
      },
      draw(ctx, s) {
        floor(ctx);
        for (const p of s.particles) rectangle(ctx, p.shape);
        circle(ctx, s.emitter);
      },
    },
    {
      title: "Hello, Play-Kit",
      create() {
        return { ball: { x: 100, y: 300, radius: 25, fill: "orange" } };
      },
      update(s, dt, input) {
        s.ball.x += 200 * dt;
        if (input.isDown("space")) s.ball.y -= 200 * dt;
        // The Python program lets the ball leave for good; the demo starts it over.
        if (s.ball.x - s.ball.radius > W || s.ball.y + s.ball.radius < 0) {
          Object.assign(s, this.create());
        }
      },
      draw(ctx, s) {
        circle(ctx, s.ball);
        floor(ctx);
      },
    },
    {
      title: "Bouncing ball",
      create() {
        return {
          ball: { x: 100, y: 300, radius: 25, fill: "orange" },
          speedX: 320,
          speedY: 240,
        };
      },
      update(s, dt) {
        const b = s.ball;
        const floorTop = 580;
        b.x += s.speedX * dt;
        b.y += s.speedY * dt;

        if (b.x - b.radius < 0 || b.x + b.radius > W) {
          s.speedX = -s.speedX;
          b.x = Math.min(Math.max(b.x, b.radius), W - b.radius);
        }
        if (b.y - b.radius < 0 || b.y + b.radius > floorTop) {
          s.speedY = -s.speedY;
          b.y = Math.min(Math.max(b.y, b.radius), floorTop - b.radius);
        }
      },
      draw(ctx, s) {
        circle(ctx, s.ball);
        floor(ctx);
      },
    },
    {
      title: "Keyboard and mouse",
      create() {
        return {
          player: { x: 400, y: 300, width: 50, height: 50, fill: "#00d4ff", outline: "white", rotation: 0 },
          markers: [],
        };
      },
      update(s, dt, input) {
        const p = s.player;
        let step = 300 * dt;
        if (input.isDown("shift")) step *= 2;
        if (input.isDown("left", "a")) p.x -= step;
        if (input.isDown("right", "d")) p.x += step;
        if (input.isDown("up", "w")) p.y -= step;
        if (input.isDown("down", "s")) p.y += step;
        if (input.wasPressed("space")) p.rotation += 45;

        if (input.wasClicked("left")) {
          s.markers.push({ x: input.mouse.x, y: input.mouse.y, radius: 10, fill: "gold", opacity: 0.8 });
        }
      },
      draw(ctx, s, input) {
        for (const m of s.markers) circle(ctx, m);
        rectangle(ctx, s.player);
        if (contains(s.player, input.mouse.x, input.mouse.y)) {
          rectangle(ctx, {
            x: s.player.x, y: s.player.y, width: 70, height: 70,
            outline: "gold", rotation: s.player.rotation,
          });
        }
      },
    },
  ];

  function contains(r, x, y) {
    const a = (-(r.rotation || 0) * Math.PI) / 180;
    const dx = x - r.x;
    const dy = y - r.y;
    const lx = dx * Math.cos(a) - dy * Math.sin(a);
    const ly = dx * Math.sin(a) + dy * Math.cos(a);
    return Math.abs(lx) <= r.width / 2 && Math.abs(ly) <= r.height / 2;
  }

  function mount(root) {
    const canvas = root.querySelector("canvas");
    const title = root.querySelector(".pk-window__title");
    const tabs = root.closest(".pk-example").querySelectorAll(".tabbed-set > input");
    const ctx = canvas.getContext("2d");
    const input = makeInput(canvas);
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let demo = DEMOS[0];
    let state = demo.create();

    function select(index) {
      demo = DEMOS[index] || DEMOS[0];
      state = demo.create();
      title.textContent = demo.title;
    }

    tabs.forEach((tab, i) => tab.addEventListener("change", () => tab.checked && select(i)));
    select([...tabs].findIndex((t) => t.checked));

    function resize() {
      const scale = window.devicePixelRatio || 1;
      const width = canvas.clientWidth;
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round((width * H / W) * scale);
    }
    new ResizeObserver(resize).observe(canvas);
    resize();

    let last = performance.now();
    function frame(now) {
      // Clamp dt so a backgrounded tab does not teleport objects when it returns.
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      if (!still || document.activeElement === canvas) demo.update(state, dt, input);

      ctx.setTransform(canvas.width / W, 0, 0, canvas.height / H, 0, 0);
      ctx.fillStyle = BACKGROUND;
      ctx.fillRect(0, 0, W, H);
      demo.draw(ctx, state, input);
      input.endFrame();
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function init() {
    document.querySelectorAll(".pk-window[data-demo]").forEach((root) => {
      if (!root.dataset.mounted) {
        root.dataset.mounted = "1";
        mount(root);
      }
    });
  }

  if (window.document$) window.document$.subscribe(init);
  else document.addEventListener("DOMContentLoaded", init);
})();
