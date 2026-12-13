"""WareSync - R3 evidence: message round trip between the Mac and the robot.

Sends 1,000 timestamped S (stop) commands, one after the other, so the wheels
never move, and reports the round trip times. Pass: 95% of them in 150 ms or less.

    python3 tests/latency_test.py --robot 192.168.4.1              HTTP link
    python3 tests/latency_test.py --robot 192.168.4.1 --link ws    WebSocket link
    python3 tests/latency_test.py --robot 127.0.0.1 --http-port 8080 --ws-port 8081 -n 200   fake robot

Stop the dashboard server first, so only this script talks to the robot.
Every round trip is written to logs/round_trips.csv, the summary to logs/latency.csv.
"""
import argparse
import asyncio
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))

import config  # noqa: E402
import logs  # noqa: E402
from robot.link import RobotLink  # noqa: E402


def pct(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100 * len(s) + 0.5)) - 1)]


async def run(a):
    link = RobotLink(a.robot, a.link)
    times, lost = [], 0
    t0 = time.time()
    for i in range(a.n):
        rtt, reply = await link.round_trip("S")
        if rtt is None:
            lost += 1
        else:
            times.append(rtt)
        if (i + 1) % 100 == 0:
            print(f"  {i + 1}/{a.n} sent, {lost} lost")
        await asyncio.sleep(a.gap_ms / 1000)
    if not times:
        print(f"No answers from {a.robot}. Is the robot on and on the same Wi-Fi? {link.state['error']}")
        return False
    p95 = pct(times, 95)
    on_time = sum(1 for t in times if t <= config.LATENCY_P95_MS)
    on_time_pct = 100.0 * on_time / a.n
    # Table 2 (R3): >=95% of ALL sent commands (not just received replies) must finish within 150 ms.
    passed = on_time >= 0.95 * a.n
    print(f"\n{a.n} S commands over {a.link.upper()} to {a.robot} in {time.time() - t0:.0f} s")
    print(f"  answered {len(times)}, lost {lost}, on time (<= {config.LATENCY_P95_MS} ms): {on_time}/{a.n} ({on_time_pct:.1f}%)")
    print(f"  round trip (answered): median {statistics.median(times):.1f} ms, 95% {p95:.1f} ms, worst {max(times):.1f} ms")
    print(f"R3: {'PASS' if passed else 'FAIL'} (needs >= 95% of all {a.n} sent <= {config.LATENCY_P95_MS} ms)")
    logs.write("latency", a.link, a.robot, a.n, len(times), lost, on_time, round(statistics.median(times), 1),
               round(p95, 1), round(max(times), 1), passed,
               header=["time", "link", "robot", "sent", "answered", "lost", "on_time", "median_ms", "p95_ms", "worst_ms", "pass"])
    if link._ws:
        await link._ws.close()
    return passed


def main():
    ap = argparse.ArgumentParser(description="R3 round-trip test")
    ap.add_argument("--robot", required=True, help="robot address, e.g. 192.168.4.1 (the robot's own Wi-Fi)")
    ap.add_argument("--link", choices=["http", "ws"], default="http")
    ap.add_argument("-n", type=int, default=1000, help="how many commands")
    ap.add_argument("--gap-ms", type=float, default=50, help="pause between commands")
    ap.add_argument("--http-port", type=int, default=config.ROBOT_HTTP_PORT)
    ap.add_argument("--ws-port", type=int, default=config.ROBOT_WS_PORT)
    a = ap.parse_args()
    config.ROBOT_HTTP_PORT, config.ROBOT_WS_PORT = a.http_port, a.ws_port
    ok = asyncio.run(run(a))
    logs.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
