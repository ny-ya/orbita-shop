// Орбіта: головна сторінка. 3D-моделі (three.js) + CSS-фолбек для карток каталогу.
(function () {
  var handlers = [];
  var raf = 0;
  function init() {
    try {
    if (window.OrbitaGL) {
    Array.from(document.querySelectorAll('.gl3d')).forEach((el) => {
    try { window.OrbitaGL.mount(el); } catch (e) {}
    });
    }
    } catch (e) {}
    try {
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const objs = Array.from(document.querySelectorAll('.pcard .obj3d'));
    if (reduce || !objs.length) return;
    const BASE = 36;
    const BOOST = 1500;
    const TAU = 1.1;
    const st = objs.map((el) => ({ el: el, a: 0, v: BASE }));
    handlers = [];
    objs.forEach((el, i) => {
    const card = el.closest('.pcard');
    el.style.animation = 'none';
    const on = () => { st[i].v = BOOST; };
    card.addEventListener('mouseenter', on);
    handlers.push([card, on]);
    });
    let last = performance.now();
    const tick = (now) => {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const k = 1 - Math.exp(-dt / TAU);
    st.forEach((s) => {
    s.v += (BASE - s.v) * k;
    s.a = (s.a + s.v * dt) % 360;
    s.el.style.transform = 'rotateX(-16deg) rotateY(' + s.a.toFixed(2) + 'deg)';
    });
    raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    } catch (e) {}
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
  window.addEventListener('beforeunload', function () { cancelAnimationFrame(raf); });
})();
