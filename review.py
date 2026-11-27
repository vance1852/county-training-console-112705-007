"""按轮次核对回放资料，并给带教打印观察摘要。

默认读取本机 observations.ndjson；也可以用 --url 直接接 bench.py 的回放
通道，按游标分批接续，核对新到的一批模拟输入。
"""
import argparse
import json
from pathlib import Path
from urllib.request import urlopen

from bench import read_policy, read_rows
from ledger import analyze, render_text


def fetch_from_server(url):
    url = url.rstrip("/")
    with urlopen(url + "/policy", timeout=5) as response:
        policy = json.load(response)
    rows = []
    cursor = 0
    while True:
        with urlopen(
            "%s/observations?after=%d&limit=100" % (url, cursor), timeout=5
        ) as response:
            page = json.load(response)
        events = page["events"]
        if not events:
            break
        rows.extend(events)
        cursor = page["cursor"]
        if len(events) < 100:
            break
    return rows, policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", type=Path, help="结构相同的其他观测资料")
    parser.add_argument("--url", help="例如 http://127.0.0.1:8765，读取正在回放的通道")
    parser.add_argument("--until", type=int, help="只核对到这个 seq 为止")
    parser.add_argument("--json", action="store_true", help="输出完整核对结果")
    parser.add_argument("--run", help="只看某一轮")
    cli = parser.parse_args()

    if cli.url:
        rows, policy = fetch_from_server(cli.url)
    else:
        rows, policy = read_rows(cli.scene), read_policy()

    report = analyze(rows, policy, until=cli.until)
    if cli.run:
        report["signs"] = [s for s in report["signs"] if s["run"] == cli.run]
        report["runs"] = {k: v for k, v in report["runs"].items() if k == cli.run}
        report["moves"] = [m for m in report["moves"] if m["run"] == cli.run]
        report["unattributed_actions"] = [
            a for a in report["unattributed_actions"] if a["run"] == cli.run
        ]
    if cli.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))


if __name__ == "__main__":
    main()
