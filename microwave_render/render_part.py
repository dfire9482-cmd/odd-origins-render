#!/usr/bin/env python3
"""ENGINE v4 Colab tool. Render one part of a short (1080x1920, 60 fps) from the pre-built Remotion bundle, then encode it to MP4.
usage: python3 render_part.py <part 1-5> <first frame> <last frame> <out dir (Google Drive)>
Resumable: frames already in <out dir>/frames_part<k>/ are skipped, so re-running after a disconnect continues where it stopped."""
import sys, os, re, glob, subprocess, time, shutil, json, tempfile
TMP = '/content' if os.path.isdir('/content') else tempfile.gettempdir()   # Colab or GitHub Actions / any Linux
os.environ['LD_LIBRARY_PATH'] = '/usr/lib64-nvidia:' + os.environ.get('LD_LIBRARY_PATH', '')
part, a, b, out = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
here = os.path.dirname(os.path.abspath(__file__)); bundle = os.path.join(here, 'bundle')
fdir = os.path.join(out, f'frames_part{part}'); os.makedirs(fdir, exist_ok=True)
work = f'{TMP}/frames_tmp{part}'; os.makedirs(work, exist_ok=True)
cfg = json.load(open(os.path.join(here, 'gl.json'))) if os.path.exists(os.path.join(here, 'gl.json')) else {'gl': 'swangle', 'conc': os.cpu_count() or 2}
cfg['conc'] = max(1, min(int(cfg.get('conc', 2)), os.cpu_count() or 2))   # never ask for more cores than the machine has
def have():
    s = set()
    for n in os.listdir(fdir):
        m = re.fullmatch(r'f(\d+)\.jpg', n)
        if m and os.path.getsize(os.path.join(fdir, n)) > 5000: s.add(int(m.group(1)))
    return s
CH = 60; t0 = time.time(); total = b - a + 1
while True:
    H = have(); miss = [f for f in range(a, b + 1) if f not in H]
    done = total - len(miss); el = time.time() - t0
    print(f'part {part}: {done}/{total} frames done' + (f'  ~{el / max(1, done - getattr(sys, "_d0", done)) * len(miss) / 60:.0f} min left' if done > getattr(sys, '_d0', done) else ''), flush=True)
    if not hasattr(sys, '_d0'): sys._d0 = done; t0 = time.time()
    if not miss: break
    s = miss[0]; e = s
    while e + 1 <= b and e + 1 - s < CH and (e + 1) not in H: e += 1
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
    r = subprocess.run(['npx', 'remotion', 'render', bundle, 'Video', work, '--sequence', '--image-format=jpeg', '--jpeg-quality=95',
                        f'--gl={cfg["gl"]}', *([f'--chrome-mode={cfg["mode"]}'] if cfg.get('mode') else []), f'--concurrency={cfg["conc"]}', f'--frames={s}-{e}', '--timeout=600000', '--log=error'],
                       cwd=here, capture_output=True, text=True)
    if r.returncode != 0: print('render error, retrying in 5 s:', (r.stderr or r.stdout)[-600:], flush=True); time.sleep(5); continue
    for n in os.listdir(work):
        m = re.fullmatch(r'element-0*(\d+)\.jpe?g', n)
        if m: shutil.copyfile(os.path.join(work, n), os.path.join(fdir, f'f{int(m.group(1)):05d}.jpg'))
# ---- glitch check: rendering several frames at once can return a frame tiled with copies of a corner of the picture
# (seen on Colab GPU and on CPU at --concurrency>1). Find them (a strip of the image repeats itself vertically) and redo each
# one alone at --concurrency=1, up to 3 tries.
def tiled(path):
    try:
        import numpy as np
        from PIL import Image
        g = np.asarray(Image.open(path).convert('L').resize((90, 160)), np.float32)
        return min(float(np.abs(g[:-k] - g[k:]).mean()) for k in range(18, 60)) < 12
    except ImportError: return False
for attempt in range(3):
    bad = [f for f in range(a, b + 1) if tiled(os.path.join(fdir, f'f{f:05d}.jpg'))]
    print(f'glitch check {attempt + 1}: {len(bad)} tiled frames', bad[:20], flush=True)
    if not bad: break
    for f in bad:
        f0 = max(a, f - 1) if f > 0 else f
        shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
        subprocess.run(['npx', 'remotion', 'render', bundle, 'Video', work, '--sequence', '--image-format=jpeg', '--jpeg-quality=95', f'--gl={cfg["gl"]}',
                        *([f'--chrome-mode={cfg["mode"]}'] if cfg.get('mode') else []), '--concurrency=1', f'--frames={min(f0, f)}-{f}', '--timeout=600000', '--log=error'], cwd=here, capture_output=True, text=True)
        src = os.path.join(work, f'element-{f}.jpeg')
        if not os.path.exists(src):
            c = [n for n in os.listdir(work) if re.fullmatch(rf'element-0*{f}\.jpe?g', n)]
            src = os.path.join(work, c[0]) if c else None
        if src: shutil.copyfile(src, os.path.join(fdir, f'f{f:05d}.jpg'))
# ---- encode: exactly frames a..b, 60 fps, H.264 high quality (all 5 parts use identical settings so they join without re-encoding)
vid = os.path.basename(here).replace('_render', ''); mp4 = os.path.join(out, f'{vid}_part{part}.mp4'); tmp = f'{TMP}/{vid}_part{part}.mp4'
# image2 at -framerate 60 keeps every frame. (v4.0 used the concat demuxer with per-file durations: it read the JPEGs at 25 fps and
# the fps filter then repeated frames - right frame count, only ~42 % unique frames. Never encode still sequences that way.)
subprocess.check_call(['ffmpeg', '-v', 'error', '-y', '-framerate', '60', '-start_number', str(a), '-i', os.path.join(fdir, 'f%05d.jpg'), '-frames:v', str(total),
                       '-c:v', 'libx264', '-preset', 'slow', '-crf', '14', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-g', '120', '-r', '60', '-an', tmp])
n = int(re.sub(r'\D', '', subprocess.check_output(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', tmp]).decode()) or 0)   # ffprobe can print '190,'
shutil.copyfile(tmp, mp4)
print(f'\nDONE part {part}: {n} frames (expected {total}) -> {mp4}  ({os.path.getsize(mp4) / 1e6:.1f} MB)', 'OK' if n == total else '!! FRAME COUNT MISMATCH')
