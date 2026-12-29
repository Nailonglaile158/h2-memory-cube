"""Reproduce the 1,006-record example with a temporary data directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SERVER = Path(__file__).resolve().parent / "plugins/h2-memory-cube/server/main.py"


def item(kind, topic, text, state="active", aliases=()):
    return dict(kind=kind, role="user", topic=topic, text=text,
                state=state, aliases=list(aliases))


def run():
    records = [
        item("decision", "东台放映", "东台的《月下仙踪》叫白狐，投在水幕上。", aliases=["白狐"]),
        item("decision", "西台放映", "西台的白狐，投在幕布上。"),
        item("decision", "东台放映", "东台水泵空转，改投石壁。"),
        item("task", "通知", "今晚发通知。"),
        item("task", "通知", "等等，没我确认，先别发。", state="waiting"),
        item("preference", "回答方式", "先说结论，再附一句原话。"),
    ]
    locations = "仓库 机房 食堂 剧场 花房 画室 看台 录音棚 展厅 门厅".split()
    supplies = "胶带 电线 餐具 灯泡 花盆 画架 座椅 耳机 展牌 挂钩".split()
    for i in range(1000):
        topic = f"{locations[i % 10]}第{i // 10 + 1}组"
        records.append(item("note", topic, f"{topic}清点了{(13*i+7)%199+1}件{supplies[i%10]}。"))

    with tempfile.TemporaryDirectory() as data_dir:
        def call(tool, **params):
            # Every call starts a fresh process. Only the temporary journal persists.
            req = dict(jsonrpc="2.0", id=1, method="tools/call",
                       params=dict(name=tool, arguments=dict(cube="夜场", **params)))
            proc = subprocess.run(
                [sys.executable, "-B", str(SERVER)],
                input=(json.dumps(req) + "\n").encode(), capture_output=True,
                check=True, timeout=30, env=dict(os.environ, H2_CUBE_HOME=data_dir))
            response = json.loads(proc.stdout)["result"]
            if response["isError"]:
                raise RuntimeError(response["content"])
            return json.loads(response["content"][0]["text"])

        revision = call("h2_index", expected_revision=0, events=records[:6])["revision"]
        for start in range(6, len(records), 100):
            revision = call("h2_index", expected_revision=revision,
                            events=records[start:start+100])["revision"]
        fox = call("h2_fetch", query="白狐")
        current = call("h2_read", mode="work", limit=1)
        notice = call("h2_fetch", topic="通知")
        prefs = call("h2_read", mode="preferences")
        assert revision == 1006
        assert [x["id"] for x in fox["items"]] == [1, 2, 3]
        assert fox["items"][0]["latest_id"] == 3
        assert [x["id"] for x in notice["items"]] == [4, 5]
        assert current["held_ids"] == [5] and current["items"][0]["id"] == 5
        assert notice["items"][0]["latest_state"] == "waiting"
        assert prefs["total"] == 1 and prefs["items"][0]["id"] == 6
        assert all(word not in str(prefs) for word in ["通知", "东台", "白狐", "放映"])
        print(f"{revision:,} records · White Fox / 白狐")
        for row in fox["items"] + notice["items"]:
            assert row["text"] == records[row["id"]-1]["text"]
            print(f"#{row['id']:03d} {row['text']}  →  #{row['latest_id']:03d} {row['latest_state']}")
        print("Preferences only / 仅偏好", prefs["items"][0]["brief"])


if __name__ == "__main__":
    run()
