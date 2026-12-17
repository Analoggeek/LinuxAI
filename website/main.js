// ============================================================
// HexStrike AI Studio — 3D hero scene (three.js, vendored)
// ============================================================
import * as THREE from 'three';

const canvas = document.getElementById('bg');
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

let renderer = null;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false });
} catch (e) {
  canvas.style.display = 'none'; // graceful fallback: CSS background remains
}

if (renderer) {
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x04070b, 0.055);

  const camera = new THREE.PerspectiveCamera(55, window.innerWidth / window.innerHeight, 0.1, 100);
  camera.position.set(0, 0.4, 8.2);

  // ---------- lights ----------
  scene.add(new THREE.AmbientLight(0x223344, 1.4));
  const keyLight = new THREE.PointLight(0x00ff9c, 90, 40);
  keyLight.position.set(5, 4, 6);
  scene.add(keyLight);
  const rimLight = new THREE.PointLight(0x38e1ff, 70, 40);
  rimLight.position.set(-6, -3, 4);
  scene.add(rimLight);

  // ---------- hex shield ----------
  const shield = new THREE.Group();
  scene.add(shield);

  function hexShape(radius) {
    const s = new THREE.Shape();
    for (let i = 0; i < 6; i++) {
      const a = (Math.PI / 3) * i + Math.PI / 6;
      const x = Math.cos(a) * radius;
      const y = Math.sin(a) * radius;
      if (i === 0) s.moveTo(x, y); else s.lineTo(x, y);
    }
    s.closePath();
    return s;
  }

  // solid plate
  const plateGeo = new THREE.ExtrudeGeometry(hexShape(2.05), {
    depth: 0.32,
    bevelEnabled: true,
    bevelThickness: 0.07,
    bevelSize: 0.07,
    bevelSegments: 2,
  });
  plateGeo.center();
  const plateMat = new THREE.MeshStandardMaterial({
    color: 0x0a1a20,
    metalness: 0.92,
    roughness: 0.28,
    emissive: 0x00331f,
    emissiveIntensity: 0.55,
  });
  const plate = new THREE.Mesh(plateGeo, plateMat);
  shield.add(plate);

  // glowing edge outline
  const edgeGeo = new THREE.EdgesGeometry(plateGeo, 18);
  const edgeMat = new THREE.LineBasicMaterial({
    color: 0x00ff9c,
    transparent: true,
    opacity: 0.95,
  });
  const edges = new THREE.LineSegments(edgeGeo, edgeMat);
  shield.add(edges);

  // inner cyan hex outline (slightly in front)
  const innerGeo = new THREE.EdgesGeometry(
    new THREE.ExtrudeGeometry(hexShape(1.45), { depth: 0.05, bevelEnabled: false })
  );
  innerGeo.center();
  const inner = new THREE.LineSegments(
    innerGeo,
    new THREE.LineBasicMaterial({ color: 0x38e1ff, transparent: true, opacity: 0.85 })
  );
  inner.position.z = 0.24;
  shield.add(inner);

  // wireframe core floating in front of the plate
  const core = new THREE.Mesh(
    new THREE.IcosahedronGeometry(0.72, 1),
    new THREE.MeshBasicMaterial({ color: 0x38e1ff, wireframe: true, transparent: true, opacity: 0.9 })
  );
  core.position.z = 0.75;
  shield.add(core);

  // ---------- orbital rings ----------
  const ringMatA = new THREE.MeshBasicMaterial({
    color: 0x00ff9c, transparent: true, opacity: 0.5,
    blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
  });
  const ringMatB = new THREE.MeshBasicMaterial({
    color: 0x38e1ff, transparent: true, opacity: 0.38,
    blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
  });
  const ringA = new THREE.Mesh(new THREE.TorusGeometry(3.1, 0.012, 6, 140), ringMatA);
  ringA.rotation.x = Math.PI / 2.35;
  const ringB = new THREE.Mesh(new THREE.TorusGeometry(3.55, 0.01, 6, 140), ringMatB);
  ringB.rotation.x = Math.PI / 1.75;
  ringB.rotation.y = 0.5;
  scene.add(ringA, ringB);

  // ---------- particle field ----------
  const COUNT = 1400;
  const positions = new Float32Array(COUNT * 3);
  const colors = new Float32Array(COUNT * 3);
  const cGreen = new THREE.Color(0x00ff9c);
  const cCyan = new THREE.Color(0x38e1ff);
  const cWhite = new THREE.Color(0x9fe8ff);
  for (let i = 0; i < COUNT; i++) {
    const r = 6 + Math.random() * 16;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    positions[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    positions[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta) * 0.6;
    positions[i * 3 + 2] = r * Math.cos(phi) * 0.6 - 4;
    const pick = Math.random();
    const c = pick < 0.5 ? cGreen : pick < 0.85 ? cCyan : cWhite;
    colors[i * 3] = c.r; colors[i * 3 + 1] = c.g; colors[i * 3 + 2] = c.b;
  }
  const pGeo = new THREE.BufferGeometry();
  pGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  pGeo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  const particles = new THREE.Points(
    pGeo,
    new THREE.PointsMaterial({
      size: 0.055,
      vertexColors: true,
      transparent: true,
      opacity: 0.8,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    })
  );
  scene.add(particles);

  // ---------- distant hex grid floor ----------
  const grid = new THREE.GridHelper(60, 44, 0x00ff9c, 0x0e3b2c);
  grid.position.y = -4.6;
  grid.material.transparent = true;
  grid.material.opacity = 0.22;
  scene.add(grid);

  // ---------- interaction: mouse parallax ----------
  const mouse = { x: 0, y: 0, tx: 0, ty: 0 };
  window.addEventListener('pointermove', (e) => {
    mouse.tx = (e.clientX / window.innerWidth) * 2 - 1;
    mouse.ty = (e.clientY / window.innerHeight) * 2 - 1;
  }, { passive: true });

  // ---------- resize ----------
  window.addEventListener('resize', () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });

  // ---------- animate ----------
  const clock = new THREE.Clock();
  function tick() {
    const t = clock.getElapsedTime();

    if (!reduceMotion) {
      shield.rotation.y = Math.sin(t * 0.35) * 0.55;
      shield.rotation.x = Math.cos(t * 0.28) * 0.16;
      shield.position.y = Math.sin(t * 0.8) * 0.16;
      core.rotation.x = t * 0.9;
      core.rotation.y = t * 1.15;
      ringA.rotation.z = t * 0.22;
      ringB.rotation.z = -t * 0.16;
      particles.rotation.y = t * 0.022;
      keyLight.position.x = Math.cos(t * 0.5) * 5.5;
      keyLight.position.z = Math.sin(t * 0.5) * 5.5;

      mouse.x += (mouse.tx - mouse.x) * 0.045;
      mouse.y += (mouse.ty - mouse.y) * 0.045;
      camera.position.x = mouse.x * 1.1;
      camera.position.y = 0.4 - mouse.y * 0.7;
      camera.lookAt(0, 0, 0);
    }

    renderer.render(scene, camera);
    requestAnimationFrame(tick);
  }
  tick();
}

// ============================================================
// UI behaviours: nav state + reveal-on-scroll
// ============================================================
const nav = document.getElementById('nav');
const onScroll = () => nav.classList.toggle('scrolled', window.scrollY > 24);
window.addEventListener('scroll', onScroll, { passive: true });
onScroll();

const io = new IntersectionObserver(
  (entries) => {
    for (const en of entries) {
      if (en.isIntersecting) {
        en.target.classList.add('visible');
        io.unobserve(en.target);
      }
    }
  },
  { threshold: 0.12, rootMargin: '0px 0px -40px 0px' }
);
document.querySelectorAll('.reveal').forEach((el) => io.observe(el));
