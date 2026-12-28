#!/usr/bin/env python3
"""Re-render only some seconds of a finished video (saves ~90 % of the time after a small picture fix).

    python tools/patch.py stories/07_balloon_town_part1.json 0-3.1,50-56.2

The voice, music and length must be unchanged: only the picture of those seconds is replaced in output/<id>.mp4.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
path, ranges = sys.argv[1], sys.argv[2]
sys.argv = sys.argv[:1]
import make_short as m  # noqa: E402

story = json.load(open(path))
sid = os.path.splitext(os.path.basename(path))[0]
mp4, tj = os.path.join(m.OUT, sid + ".mp4"), os.path.join(m.OUT, sid + ".patch.json")
probe = lambda k: subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-count_packets", "-show_entries",  # noqa: E731
                                  f"stream={k}", "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout.strip().strip(",")
total = int(probe("nb_read_packets"))
tl = m.build_timeline(story)
if abs(int(tl["total"] * m.FPS) - total) > 2:
    sys.exit(f"timeline has {int(tl['total'] * m.FPS)} frames, the video {total}: the audio changed, render it completely")
m.export_timeline(story, tl, tj)
rs = [[int(float(x) * m.FPS) for x in r.split("-")] for r in ranges.split(",")]
rs = [[a, min(b, total)] for a, b in rs]
parts, inputs, pos = [], ["-i", mp4], 0
for k, (a, b) in enumerate(rs):
    seg = os.path.join(m.OUT, f"{sid}.patch{k}.mp4")
    subprocess.run(["node", "render3d.js", tj, mp4, seg, "--workers", "4", "--frames", f"{a}:{b}"], check=True, stdout=subprocess.DEVNULL)
    if a > pos:
        parts.append(f"[0:v]trim=start_frame={pos}:end_frame={a},setpts=PTS-STARTPTS[p{len(parts)}]")
    parts.append(f"[{k + 1}:v]trim=start_frame=0:end_frame={b - a},setpts=PTS-STARTPTS[p{len(parts)}]")
    inputs += ["-i", seg]
    pos = b
if pos < total:
    parts.append(f"[0:v]trim=start_frame={pos},setpts=PTS-STARTPTS[p{len(parts)}]")
graph = ";".join(parts) + ";" + "".join(f"[p{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1[v]"
tmp = os.path.join(m.OUT, sid + ".patched.mp4")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "[v]", "-map", "0:a", "-c:v", "libx264",
                "-preset", "medium", "-crf", "17", "-maxrate", "7500k", "-bufsize", "15000k", "-pix_fmt", "yuv420p", "-r", str(m.FPS), "-c:a", "copy", "-movflags", "+faststart", tmp], check=True)
os.replace(tmp, mp4)
for k in range(len(rs)):
    os.remove(os.path.join(m.OUT, f"{sid}.patch{k}.mp4"))
os.remove(tj)
print(f"patched {mp4}: {ranges} s, {probe('nb_read_packets')} frames (before {total})")
