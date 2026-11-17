const http = require('http');
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { chromium } = require('C:/Users/kaiwe/Documents/Codex/2026-11-16/work-on-project-kai-s-3d/work/browser/node_modules/playwright');

const ROOT = path.resolve(__dirname, '..');
const AVATAR_DIR = path.join(ROOT, 'src/kai/backend/avatar');
const MANUKA_PATH = 'C:/Users/kaiwe/Documents/Codex/2026-11-16/work-on-project-kai-s-3d/work/MANUKA.vrm';
const CLIPS_DIR = 'C:/Users/kaiwe/Downloads/Kai Motion Clips 2026-10-29';
const ROOM_GLB = 'C:/Users/kaiwe/Documents/Codex/2026-11-16/work-on-project-kai-s-3d/outputs/kai-main-room-v2.glb';
const OUT_DIR = path.join(ROOT, 'docs/animation-audit');
const FRAMES_DIR = path.join(OUT_DIR, 'frames');
const FFMPEG = 'C:/Users/kaiwe/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0.2-full_build/bin/ffmpeg.exe';

fs.mkdirSync(OUT_DIR, { recursive: true });
fs.mkdirSync(FRAMES_DIR, { recursive: true });
for (const f of fs.readdirSync(FRAMES_DIR)) {
  fs.unlinkSync(path.join(FRAMES_DIR, f));
}

const mime = {
  '.js': 'text/javascript',
  '.html': 'text/html',
  '.json': 'application/json',
  '.glb': 'model/gltf-binary',
  '.vrm': 'model/gltf-binary',
  '.png': 'image/png',
  '.fbx': 'application/octet-stream',
};

const server = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://localhost');
  const p = decodeURIComponent(u.pathname);
  let file;

  if (p === '/canvas/scene' && req.method === 'PUT') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end('{}');
    return;
  }
  if (p === '/canvas') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ scene: 'indoor', revision: 1, items: [] }));
    return;
  }
  if (p === '/personas') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ personas: [] }));
    return;
  }
  if (p === '/') {
    file = path.join(__dirname, 'preview-harness.html');
  } else if (p === '/avatar/avatars/manuka/MANUKA.vrm') {
    file = MANUKA_PATH;
  } else if (p === '/avatar/clips/index.json') {
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({
      idle: '01_Breathing_Idle.fbx',
      walk: '02_Unarmed_Walk_In_Place.fbx',
      sit: '03_Sitting_Idle_Hands_On_Thighs.fbx',
    }));
    return;
  } else if (p.startsWith('/avatar/clips/')) {
    file = path.join(CLIPS_DIR, path.basename(p));
  } else if (p.startsWith('/avatar/environments/')) {
    file = ROOM_GLB;
  } else if (p.startsWith('/avatar/')) {
    file = path.resolve(AVATAR_DIR, p.slice(8));
  }

  if (!file || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    res.writeHead(404, { 'content-type': 'application/json' });
    res.end('{}');
    return;
  }

  res.writeHead(200, {
    'content-type': mime[path.extname(file)] || 'application/octet-stream',
    'cache-control': 'no-cache',
  });
  fs.createReadStream(file).pipe(res);
});

const PORT = 8893;
server.listen(PORT, '127.0.0.1', async () => {
  console.log(`Audit server listening at http://127.0.0.1:${PORT}`);
  try {
    const browser = await chromium.launch({
      channel: 'chrome',
      headless: true,
      args: ['--use-angle=d3d11', '--enable-webgl', '--no-sandbox'],
    });

    const page = await browser.newPage({
      viewport: { width: 1280, height: 800 },
      deviceScaleFactor: 1,
    });

    page.on('console', (msg) => {
      if (msg.type() === 'error' || msg.type() === 'warn') {
        console.log(`[Browser ${msg.type()}]`, msg.text());
      }
    });

    console.log('Navigating to avatar preview...');
    await page.goto(`http://127.0.0.1:${PORT}/?framing=full`, { waitUntil: 'domcontentloaded' });

    console.log('Waiting for avatar and room ready...');
    await page.waitForFunction(() => window.ready && window.roomReady, { timeout: 60000 });
    console.log('Avatar loaded!');

    let frameIdx = 0;
    const auditLog = [];

    async function recordFrame(phaseName) {
      const pad = String(frameIdx).padStart(4, '0');
      const framePath = path.join(FRAMES_DIR, `frame-${pad}.png`);
      frameIdx++;

      const sample = await page.evaluate((phase) => {
        const v = window.KaiAvatar;
        const b = window.KaiBody;
        const hips = v._bone('hips');
        const spine = v._bone('spine');
        const chest = v._bone('chest');
        const leftFoot = v._bone('leftFoot');
        const rightFoot = v._bone('rightFoot');
        const seat = v.scene.getObjectByName('Chair_Seat');
        return {
          time: v.time,
          phase,
          rootPos: [v.vrm.scene.position.x, v.vrm.scene.position.y, v.vrm.scene.position.z],
          bodyX: b.state.x,
          bodyZ: b.state.z,
          bodyYaw: b.state.yaw,
          stridePhase: b.state.phase,
          walkVal: b.state.walk,
          sitVal: b.state.sit,
          sitTarget: b.state.sitTarget,
          hipsRot: hips ? [hips.rotation.x, hips.rotation.y, hips.rotation.z] : null,
          spineRot: spine ? [spine.rotation.x, spine.rotation.y, spine.rotation.z] : null,
          chestRot: chest ? [chest.rotation.x, chest.rotation.y, chest.rotation.z] : null,
          leftFootWorld: leftFoot ? leftFoot.getWorldPosition(new THREE.Vector3()).toArray() : null,
          rightFootWorld: rightFoot ? rightFoot.getWorldPosition(new THREE.Vector3()).toArray() : null,
          hipsWorld: hips ? hips.getWorldPosition(new THREE.Vector3()).toArray() : null,
          seatWorld: seat ? seat.getWorldPosition(new THREE.Vector3()).toArray() : null,
        };
      }, phaseName);

      auditLog.push(sample);
      await page.screenshot({ path: framePath });
    }

    // 1. Idle (15 frames = 1.5s at 10 fps)
    console.log('Recording Phase 1: Standing Idle...');
    for (let i = 0; i < 15; i++) {
      await recordFrame('idle');
      await page.waitForTimeout(100);
    }
    await page.screenshot({ path: path.join(OUT_DIR, 'baseline-01-idle.png') });

    // 2. Walk (30 frames = 3.0s)
    console.log('Recording Phase 2: Walk Locomotion...');
    await page.evaluate(() => KaiBody.act('walk'));
    for (let i = 0; i < 30; i++) {
      await recordFrame('walk');
      await page.waitForTimeout(100);
    }
    await page.screenshot({ path: path.join(OUT_DIR, 'baseline-02-walking.png') });

    // 3. Sit (35 frames = 3.5s)
    console.log('Recording Phase 3: Sit approach & drop...');
    await page.evaluate(() => KaiBody.act('sit'));
    for (let i = 0; i < 35; i++) {
      await recordFrame('sit');
      await page.waitForTimeout(100);
    }
    await page.screenshot({ path: path.join(OUT_DIR, 'baseline-03-seated.png') });

    // 4. Stand (20 frames = 2.0s)
    console.log('Recording Phase 4: Stand up...');
    await page.evaluate(() => KaiBody.act('stand'));
    for (let i = 0; i < 20; i++) {
      await recordFrame('stand');
      await page.waitForTimeout(100);
    }
    await page.screenshot({ path: path.join(OUT_DIR, 'baseline-04-standing.png') });

    // 5. Gesture: Wave (20 frames = 2.0s)
    console.log('Recording Phase 5: Gesture wave...');
    await page.evaluate(() => KaiBody.act('wave'));
    for (let i = 0; i < 20; i++) {
      await recordFrame('wave');
      await page.waitForTimeout(100);
    }
    await page.screenshot({ path: path.join(OUT_DIR, 'baseline-05-wave.png') });

    fs.writeFileSync(path.join(OUT_DIR, 'audit-telemetry.json'), JSON.stringify(auditLog, null, 2));

    await page.close();
    await browser.close();

    console.log(`Encoding ${frameIdx} frames into video using ffmpeg...`);
    const mp4Path = path.join(OUT_DIR, 'baseline-motion-audit.mp4');
    execFileSync(FFMPEG, [
      '-y',
      '-framerate', '10',
      '-i', path.join(FRAMES_DIR, 'frame-%04d.png'),
      '-c:v', 'libx264',
      '-pix_fmt', 'yuv420p',
      mp4Path,
    ]);
    console.log(`Baseline video saved to ${mp4Path}`);
    console.log('Audit completed successfully!');
  } catch (err) {
    console.error('Audit failed:', err);
  } finally {
    server.close();
  }
});
