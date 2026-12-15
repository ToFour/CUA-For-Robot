"""CUA For Robot. Run with no arguments to use the offline demo."""

import argparse
import asyncio
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import FileResponse, Response
from starlette.websockets import WebSocketDisconnect

from preview import preview

DIRECTIONS = {
    "head": ["up", "down", "left", "right"],
    "base": ["forward", "back", "left", "right"],
    "lift": ["up", "down"],
}
for side in ("left", "right"):
    DIRECTIONS[side + "_arm"] = [a + s for a in "xyz" for s in "+-"]
    DIRECTIONS[side + "_gripper"] = ["open", "close"]


class Demo:
    demo = True
    enabled = True

    def __init__(self):
        self.state = {"head": {"positions_rad": [0.0, 0.0]}, "lift": {"height_m": 0.65}}
        for side, y in [("left", 0.25), ("right", -0.25)]:
            self.state[side + "_arm"] = {
                "position_m": [0.4, y, 0.8],
                "frame_id": "DEMO",
            }

    def snapshot(self):
        return self.state, {}

    def stop(self, part):
        pass

    def move(self, part, op):
        if part.endswith("_gripper"):
            self.state[part] = {"position": int(op == "open")}
        elif part.endswith("_arm"):
            self.state[part]["position_m"]["xyz".index(op[0])] += (
                0.005 if op[1] == "+" else -0.005
            )
        elif part == "lift":
            self.state[part]["height_m"] += 0.005 if op == "up" else -0.005
        elif part == "head":
            self.state[part]["positions_rad"][int(op in ("up", "down"))] += (
                0.03 if op in ("left", "down") else -0.03
            )
        else:
            self.state["base"] = {"motion": op}


class Drive:
    """One owner, no replay queue. Only real input renews the lease."""

    def __init__(self, robot):
        self.robot = robot
        self.active = None
        self.deadline = 0
        self.owner = None
        self.epoch = 0

    def stop(self):
        self.epoch += 1
        if self.active:
            self.robot.stop(self.active[0])
        self.active = self.owner = None

    def expire(self, now):
        if self.active and now >= self.deadline:
            self.stop()

    def input(self, owner, part, op, now):
        if not self.robot.enabled or op not in DIRECTIONS.get(part, []):
            raise ValueError("只读或不支持该指令")
        if self.owner is not None and self.owner != owner:
            raise ValueError("其他窗口正在操作")
        if self.active and self.active != (part, op):
            self.robot.stop(self.active[0])
        self.owner = owner
        self.active = part, op
        self.deadline = now + 0.3
        try:
            self.robot.move(part, op)
        except Exception:
            self.stop()
            raise
        if part.endswith("_gripper"):
            self.active = self.owner = None


def application(robot, port):
    app = Starlette()
    drive = Drive(robot)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    async def page(req):
        if req.headers.get("host") not in hosts:
            return Response(status_code=403)
        name = req.url.path[1:] or "remote.html"
        return FileResponse(
            Path(__file__).with_name(name),
            headers={
                "Cache-Control": "no-store",
                "Content-Security-Policy": f"default-src 'self'; frame-ancestors 'none'; img-src blob:; connect-src ws://{req.headers['host']}; object-src 'none'",
            },
        )

    for path in ("/", "/remote.css", "/remote.js"):
        app.add_route(path, page, methods=["GET"])

    async def read():
        state, images = robot.snapshot()
        return dict(state=state, images=images, demo=robot.demo, enabled=robot.enabled)

    async def socket(ws):
        host = ws.headers.get("host")
        if host not in hosts or ws.headers.get("origin") != "http://" + host:
            await ws.close()
            return
        if ws.url.path == "/remote/preview":
            await preview(ws, read)
            return
        await ws.accept()
        # Issue short-lived server timestamps. No synchronized client clock needed.
        stamps = {}

        async def ticker():
            counter = 0
            while True:
                now = time.monotonic()
                drive.expire(now)
                counter += 1
                stamps[counter] = (now, drive.epoch)
                stamps.pop(counter - 6, None)
                await ws.send_json(dict(tick=counter, active=drive.active))
                await asyncio.sleep(0.05)

        timer = asyncio.create_task(ticker())
        seq = 0
        try:
            while True:
                msg = await ws.receive_json()
                now = time.monotonic()
                drive.expire(now)
                n = msg["seq"]
                if type(n) != int or n <= seq:
                    continue
                seq = n
                try:
                    action = msg["action"]
                    if action == "stop":
                        drive.stop()
                    elif action == "release":
                        if drive.owner is ws:
                            drive.stop()
                    elif action == "move":
                        stamp, epoch = stamps.get(msg.get("tick"), (-1, -1))
                        if epoch != drive.epoch or now - stamp > 0.25:
                            raise ValueError("输入已过期，请重新点击")
                        drive.input(ws, msg["part"], msg["op"], now)
                        asyncio.get_running_loop().call_later(
                            0.3, lambda: drive.expire(time.monotonic())
                        )
                    elif action != "ping":
                        raise ValueError("无效操作")
                    await ws.send_json(dict(seq=n, ok=True))
                except (ValueError, RuntimeError, KeyError) as exc:
                    await ws.send_json(dict(seq=n, error=str(exc)))
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            timer.cancel()
            if drive.owner is ws:
                drive.stop()

    app.router.add_websocket_route("/remote/preview", socket)
    app.router.add_websocket_route("/control", socket)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument(
        "--ros", action="store_true", help="Subscribe to ROS 2 on the workstation"
    )
    parser.add_argument("--live", action="store_true", help="Enable ROS motion output")
    parser.add_argument(
        "--arm-frame",
        nargs=2,
        metavar=("LEFT", "RIGHT"),
        help="Verified model-root pose frame IDs",
    )
    parser.add_argument("--model", help="Local verified arm calibration JSON")
    args = parser.parse_args()
    if args.live and not args.ros:
        parser.error("--live requires --ros")
    if args.ros:
        from h1 import H1

        robot = H1(args.live, args.arm_frame, args.model)
    else:
        robot = Demo()
    try:
        uvicorn.run(
            application(robot, args.port),
            host="127.0.0.1",
            port=args.port,
            ws_per_message_deflate=False,
        )
    finally:
        if args.ros:
            robot.close()
