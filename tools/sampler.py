#!/usr/bin/env python3
"""Cut a new "sampler" reel out of finished reels (voice + music already in them).

    python3 tools/sampler.py out.mp4 reelA.mp4 reelB.mp4 reelC.mp4 [--mid]

Structure: intro of A (title visible from frame 0, ends at the quietest spot), intro of B
(or, with --mid, the middle chunk of B), then the LAST part of C (its closing voice line plus the
orange closing card). Cuts sit on the quietest point of the soundtrack with a short audio fade,
so no word is cut. Every source must pass `tools/fix_cover.py check` (no black frames at the start).
"""
import subprocess, sys
import numpy as np

W, H = 1080, 1920


def frames(f):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-vf", "fps=10,scale=54:96,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 96, 54).astype(float)


def level(f):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(float) / 32768
    n = 800
    k = len(a) // n
    return 20 * np.log10(np.sqrt((a[:k * n].reshape(k, n) ** 2).mean(1)) + 1e-6)


def info(f):
    fr = frames(f)
    last = fr[-1]
    d = [np.abs(x - last).mean() for x in fr]
    cs = len(fr) - 1
    while cs > 0 and d[cs - 1] < 8:
        cs -= 1
    return {"dur": len(fr) / 10.0, "card": cs / 10.0, "lv": level(f)}


def quiet(lv, lo, hi):
    """time (s) of the quietest 0.3 s stretch inside [lo, hi]"""
    sm = np.convolve(lv, np.ones(3) / 3, mode="same")
    a, b = int(lo * 10), int(hi * 10)
    i = a + int(np.argmin(sm[a:b]))
    return (i + 0.5) / 10.0, float(sm[i])


def segments(a, b, c, mid=False):
    ia, ib, ic = info(a), info(b), info(c)
    ea, _ = quiet(ia["lv"], 7.5, min(13.5, ia["card"] - 3))
    if mid and ib["card"] >= 22:
        sb, _ = quiet(ib["lv"], 4, 8)
        eb, _ = quiet(ib["lv"], sb + 6, min(sb + 11, ib["card"] - 4))
    else:
        sb = 0.0
        eb, _ = quiet(ib["lv"], 7.5, min(13.5, ib["card"] - 3))
    sc, _ = quiet(ic["lv"], max(0, ic["card"] - 7), ic["card"] - 3.2)
    return [(a, 0.0, ea), (b, sb, eb), (c, sc, ic["dur"])]


def build(out, a, b, c, mid=False):
    segs = segments(a, b, c, mid)
    fc, ins, labels = [], [], []
    for i, (f, s, e) in enumerate(segs):
        ins += ["-i", f]
        fi = 0.0 if i == 0 else 0.08
        fo = 0.0 if i == len(segs) - 1 else 0.08
        v = f"[{i}:v]trim={s:.2f}:{e:.2f},setpts=PTS-STARTPTS,fps=30,scale={W}:{H},setsar=1[v{i}]"
        au = f"[{i}:a]atrim={s:.2f}:{e:.2f},asetpts=PTS-STARTPTS,aresample=44100"
        if fi:
            au += f",afade=t=in:st=0:d={fi}"
        if fo:
            au += f",afade=t=out:st={e - s - fo:.2f}:d={fo}"
        fc += [v, au + f"[a{i}]"]
        labels.append(f"[v{i}][a{i}]")
    fc.append("".join(labels) + f"concat=n={len(segs)}:v=1:a=1[v][a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", out], check=True)
    return segs


if __name__ == "__main__":
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    for s in build(args[0], args[1], args[2], args[3], "--mid" in sys.argv):
        print("%s %.2f-%.2f" % s)
