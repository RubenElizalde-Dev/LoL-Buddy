import subprocess, sys, pathlib
import imageio_ffmpeg
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
FPS, DUR = 30, 31.0
out = HERE / "LoL Buddy - comercial.mp4"
ff = imageio_ffmpeg.get_ffmpeg_exe()
only = [float(x) for x in sys.argv[1:]]  # preview stills

with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    pg = b.new_page(viewport={"width": 1080, "height": 1920})
    pg.goto((HERE / "promo.html").as_uri() + "#render")
    pg.wait_for_timeout(800)
    if only:
        for t in only:
            pg.evaluate(f"render({t})")
            pg.screenshot(path=str(HERE / f"still_{t:05.1f}.png"))
    else:
        proc = subprocess.Popen([ff, "-y", "-f", "image2pipe", "-framerate", str(FPS), "-i", "-",
                                 "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
                                 "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
        n = int(FPS * DUR)
        for i in range(n):
            pg.evaluate(f"render({i / FPS})")
            proc.stdin.write(pg.screenshot(type="jpeg", quality=95))
            if i % 150 == 0:
                print(i, "/", n, flush=True)
        proc.stdin.close(); proc.wait()
        print("ok", out, out.stat().st_size)
    b.close()
