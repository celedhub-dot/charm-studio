"""python reach.py <test file>: runs it and says which of the lines that no test reached before are reached by it now."""
import json, os, re, runpy, sys, time
from collections import defaultdict
R = os.path.dirname(os.path.abspath(__file__)); test = os.path.abspath(sys.argv[1]); back = os.path.dirname(os.path.dirname(test))
gaps, funcs = defaultdict(set), {}
for l in open(os.path.join(R, "gaps0.txt"), encoding="utf-8"):
    m = re.match(r"GAP\s+\d+ missed\s+\d+ reached\s+(\S+?):(\S+)\s+(.*)", l)
    if m:
        for x in re.findall(r"\d+", m[3]): gaps[m[1]].add(int(x)); funcs[(m[1], int(x))] = m[2]
hit = defaultdict(set); mon = sys.monitoring; T = 3
mon.use_tool_id(T, "reach")
def line(code, n):
    f = os.path.basename(code.co_filename)
    if f in gaps and os.path.dirname(code.co_filename) == back: hit[f].add(n)
    return mon.DISABLE
mon.register_callback(T, mon.events.LINE, line); mon.set_events(T, mon.events.LINE)
os.chdir(back); sys.path[0] = os.path.dirname(test); sys.argv = [test]; t = time.time(); code = 0
try: runpy.run_path(test, run_name="__main__")
except SystemExit as e: code = e.code
finally:
    done = defaultdict(list)
    for f in gaps:
        for n in sorted(gaps[f] & hit[f]): done[f"{f}:{funcs[(f, n)]}"].append(n)
    print(f"--- {time.time() - t:.0f} s; newly reached: {sum(map(len, done.values()))} lines")
    for k, v in sorted(done.items()): print("   ", k, *v)
    json.dump(done, open(os.path.join(R, "reach_" + os.path.basename(test)[:-3] + ".json"), "w"))
sys.stdout.flush(); os._exit(int(bool(code)))
