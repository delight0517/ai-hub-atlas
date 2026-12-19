"""PangPang's code-drawn 3D shapes (world3d.js) -> GLB via three.js GLTFExporter, in a private headless browser.

  python pangpang_glb.py export [--game DIR] [--force]        # models/<slot>.glb + manifest.json
  python pangpang_glb.py shot   [--game DIR] --png F [--no-models]   # real renderer, fixed map and time

Files are <slot>-<sha16>.glb, as blender_push writes them.
export only fills slots that are not in the manifest yet (--force replaces them with the code shapes).
"""
import argparse, base64, hashlib, io, json, subprocess, tarfile, tempfile, threading, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import blender_push as bp

THREE_URL = "https://registry.npmjs.org/three/-/three-0.170.0.tgz"  # MIT; same version as the game
THREE_SHA = "4a608a355dcaba72e0e5383cdc814303f5b6060b43c238cdf6932dceb699238d"
CACHE = Path.home() / "Documents" / "AtlasBlender" / "_vendor" / "three-0.170.0"

PAGE = """<!doctype html><meta charset="utf-8">
<script type="importmap">{"imports":{"three":"/vendor/three-0.170.0.module.min.js"}}</script>
<canvas width="64" height="64"></canvas>
<script src="/shared/detox-rules.js"></script><script src="./sim.js"></script>
<script type="module">
const post = (p, body) => fetch(p, {method: 'POST', body});
try {
  const THREE = await import('three');
  await import('./world3d.js');
  const canvas = document.querySelector('canvas');
  const w = window.PangWorld3D.create(canvas);
  if (!w) throw Error(window.PangWorld3D.lastError);
  await w.modelsReady;
  if ('MODE' === 'shot') {
    const map = window.PangPang.generateMap(7, 'atlas'), T = 44;
    w.resize(map.cols * T, 13 * T, 1, T, 0, 2 * T);
    w.sync({map, grid: map.tiles});
    w.render(1000);
    const png = canvas.toDataURL('image/png');
    await post('/result-TOKEN', JSON.stringify({png: png.split(',')[1], models: w.modelInstances()}));
  } else {
    const { GLTFExporter } = await import('/exporter-TOKEN.js');
    const out = {};
    for (const [slot, obj] of Object.entries(w.proceduralSamples())) {
      // glTF has no "flatShading": bake it into the normals.
      obj.traverse(o => {
        if (!o.isMesh || ![].concat(o.material).some(m => m.flatShading)) return;
        const g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone();
        g.computeVertexNormals(); o.geometry = g;
      });
      obj.userData = {};
      const root = new THREE.Group(); root.add(obj);
      const scene = new THREE.Scene(); scene.add(...root.children);
      const buf = await new GLTFExporter().parseAsync(scene, {binary: true});
      let s = ''; const b = new Uint8Array(buf);
      for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768));
      out[slot] = btoa(s);
    }
    await post('/result-TOKEN', JSON.stringify({glb: out}));
  }
} catch (e) { await post('/error-TOKEN', String(e.stack || e)); }
</script>"""


def exporter_js():
    p = CACHE / "GLTFExporter.js"
    if not p.is_file():
        data = urllib.request.urlopen(THREE_URL, timeout=60).read()
        if hashlib.sha256(data).hexdigest() != THREE_SHA:
            raise SystemExit("ERR three.js download hash mismatch")
        CACHE.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            for member, name in (("package/LICENSE", "LICENSE"), ("package/examples/jsm/exporters/GLTFExporter.js", p.name)):
                (CACHE / name).write_bytes(t.extractfile(member).read())
    return p.read_bytes()


def chrome():
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
        if Path(p).is_file():
            return p
    raise SystemExit("ERR Chrome/Edge not found")


def browse(game, mode, no_models=False):
    game = Path(game).resolve(strict=True)
    token, done, result = hashlib.sha256(str(id(game)).encode()).hexdigest()[:24], threading.Event(), {}
    js = exporter_js() if mode == "export" else b""

    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(game.parent), **k)

        def log_message(self, *a):
            pass

        def send(self, body, kind):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == f"/{game.name}/probe-{token}":
                return self.send(PAGE.replace("TOKEN", token).replace("MODE", mode).encode(), "text/html; charset=utf-8")
            if path == f"/exporter-{token}.js":
                return self.send(js, "text/javascript")
            if no_models and path == f"/{game.name}/models/manifest.json":
                return self.send(b'{"v":1,"models":{}}', "application/json")
            return super().do_GET()

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/result-" + token:
                result["ok"] = json.loads(data)
            elif self.path == "/error-" + token:
                result["error"] = data.decode("utf-8", "replace")
            else:
                return self.send_error(404)
            self.send(b"", "text/plain")
            done.set()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc = None
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
            proc = subprocess.Popen(
                [chrome(), "--headless=new", "--no-first-run", "--disable-background-networking",
                 "--enable-unsafe-swiftshader", "--use-angle=swiftshader", "--user-data-dir=" + prof,
                 f"http://127.0.0.1:{server.server_port}/{game.name}/probe-{token}"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                if not done.wait(90):
                    raise SystemExit("ERR headless browser timed out")
            finally:
                proc.terminate()
                proc.wait(timeout=10)
    finally:
        server.shutdown()
        server.server_close()
    if "error" in result:
        raise SystemExit("ERR " + result["error"])
    return result["ok"]


def export(game, force=False):
    rt = bp.load_roundtrip()
    models = Path(game) / "models"
    manifest = rt.read_json(models / "manifest.json")
    glbs = browse(game, "export")["glb"]
    added = []
    for slot, b64 in sorted(glbs.items()):
        if slot not in rt.SLOTS:
            raise SystemExit("ERR slot not supported by the exporter: " + slot)
        if slot in manifest["models"] and not force:
            continue
        data = base64.b64decode(b64)
        f = models / f"{slot}-{hashlib.sha256(data).hexdigest()[:16]}.glb"  # same naming as blender_push
        f.write_bytes(data)
        rt.glb_check(f)
        manifest["models"][slot] = {"file": f.name, "scale": 1, "y": 0, "rotY": 0}
        added.append(slot)
    if added:
        rt.atomic_json(models / "manifest.json", manifest)
    return added


def shot(game, png, no_models=False):
    r = browse(game, "shot", no_models)
    Path(png).write_bytes(base64.b64decode(r["png"]))
    return r["models"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["export", "shot"])
    ap.add_argument("--game", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--png")
    ap.add_argument("--no-models", action="store_true")
    a = ap.parse_args(argv)
    game = a.game or bp.load_target("pangpang")["game_dir"]
    if a.cmd == "export":
        print("exported:", ", ".join(export(game, a.force)) or "nothing (all slots already have a model)")
    else:
        if not a.png:
            ap.error("--png required")
        print("model instances:", shot(game, a.png, a.no_models))


if __name__ == "__main__":
    main()
