#!/usr/bin/env python3
"""ENGINE v4 Colab tool: make the T4 GPU draw the frames, else fall back to the CPU -> gl.json (read by render_part.py).
GPU recipe (Remotion's cloud-GPU guide): Chrome for Testing + --gl=vulkan, libvulkan1, and a Vulkan ICD file pointing at
Colab's NVIDIA driver in /usr/lib64-nvidia. The old angle-egl / egl / angle tries all fell back to the CPU on Colab.
Keeps the GPU only if it is >= 30 % faster than swangle on an 8-frame test render."""
import os, json, glob, subprocess, time, shutil
here = os.path.dirname(os.path.abspath(__file__)); os.chdir(here)
subprocess.run('apt-get -qq install -y libvulkan1 vulkan-tools libxkbcommon-dev libgbm-dev libdbus-1-3 libxfixes3 libpangocairo-1.0-0 >/dev/null 2>&1', shell=True)
icd = '/usr/share/vulkan/icd.d/nvidia_icd.json'
if not os.path.exists(icd):
    lib = next(iter(glob.glob('/usr/lib64-nvidia/libGLX_nvidia.so.0') + glob.glob('/usr/lib/x86_64-linux-gnu/libGLX_nvidia.so.0')), None)
    if lib:
        os.makedirs(os.path.dirname(icd), exist_ok=True)
        json.dump({'file_format_version': '1.0.0', 'ICD': {'library_path': lib, 'api_version': '1.3.0'}}, open(icd, 'w'))
os.environ['LD_LIBRARY_PATH'] = '/usr/lib64-nvidia:' + os.environ.get('LD_LIBRARY_PATH', '')
subprocess.run('npx remotion browser ensure --chrome-mode=chrome-for-testing', shell=True)
print(subprocess.run('npx remotion gpu --chrome-mode=chrome-for-testing --gl=vulkan', shell=True, capture_output=True, text=True).stdout[-1200:])
F0 = int(os.environ.get('TEST_FRAME', '600'))
def per_frame(extra):
    d = '/content/speedtest'; shutil.rmtree(d, ignore_errors=True)
    cmd = ['npx', 'remotion', 'render', 'bundle', 'Video', d, '--sequence', '--image-format=jpeg', f'--frames={F0}-{F0 + 7}', '--concurrency=2', '--log=error', '--timeout=600000'] + extra
    t = time.time(); r = subprocess.run(cmd, capture_output=True, text=True); dt = time.time() - t
    n = len(glob.glob(d + '/*.jp*g'))
    if r.returncode != 0 or n < 8: print('   failed:', (r.stderr or r.stdout)[-400:]); return None
    return dt / n
cpu = per_frame(['--gl=swangle']); print(f'CPU (swangle): {cpu:.1f} s/frame' if cpu else 'CPU test failed')
gpu = per_frame(['--gl=vulkan', '--chrome-mode=chrome-for-testing']); print(f'GPU (vulkan): {gpu:.1f} s/frame' if gpu else 'GPU test failed')
cfg = {'gl': 'vulkan', 'conc': 2, 'mode': 'chrome-for-testing'} if gpu and (not cpu or gpu < cpu * 0.7) else {'gl': 'swangle', 'conc': os.cpu_count() or 2}
json.dump(cfg, open('gl.json', 'w')); print('using', cfg, '(GPU ON)' if cfg['gl'] == 'vulkan' else '(CPU fallback - send the output above to Claude)')
