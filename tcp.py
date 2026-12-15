"""Work TCP console with a separate channel for non-arm controls."""

import argparse
import asyncio
import base64
import io
import json
import logging
import math
import uuid
import zipfile
from collections import OrderedDict
from contextlib import suppress
from pathlib import Path

import uvicorn
import websockets
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.websockets import WebSocketDisconnect

from kinematics import Arm, compose, inverse, rotate

CAMERAS = ("left_wrist", "head", "right_wrist")
SIDES = ("left", "right")
IDENTITY = {"translation": [0, 0, 0], "xyzw": [0, 0, 0, 1]}


async def tool(url, name, args):
    async with streamable_http_client(url) as (r, w, _), ClientSession(r, w) as session:
        await session.initialize()
        reply = await session.call_tool(name, args)
    data = reply.structuredContent
    if reply.isError or not data or not data.get("ok"):
        raise ValueError((data or {}).get("error", {}).get("message", name + " 失败"))
    return data, [block for block in reply.content if block.type == "image"]


def segment(cfg, body):
    side = body["side"]
    if side not in SIDES:
        raise ValueError("未知手臂")
    xyz, q = body["xyz"], body["q"]
    if (
        len(xyz) != 3
        or len(q) != 4
        or not all(type(x) in (float, int) and math.isfinite(x) for x in xyz + q)
    ):
        raise ValueError("请填写 XYZ 和四元数")
    if abs(math.hypot(*q) - 1) > 0.001:
        raise ValueError("姿态需要单位四元数")
    return {
        "schema_version": 1,
        "robot_id": cfg["robot_id"],
        "config_version": cfg["config_version"],
        "request_id": str(uuid.UUID(body["id"])),
        "timeout_s": cfg.get("timeout_s", 30),
        "commands": [
            {
                "component": side + "_arm",
                "mode": "cartesian_movep",
                "frame_id": "base_link",
                "tcp_id": side + "_work_tcp",
                "position_m": xyz,
                "orientation_xyzw": [x / math.hypot(*q) for x in q],
                "speed_scale": cfg.get("speed_scale", 0.1),
                "start_offset_s": 0,
            }
        ],
    }


def project(camera, root, xyz):
    base, _ = compose(
        (camera["position_m"], camera["orientation"]), (xyz, IDENTITY["xyzw"])
    )
    local = rotate(
        inverse(root["orientation"]), [x - y for x, y in zip(base, root["position_m"])]
    )
    return {"base": base, "left_root": local}


class Console:
    def __init__(self, cfg, live):
        self.cfg = cfg
        self.live = live
        self.captures = OrderedDict()
        self.requests = {}
        self.lock = asyncio.Lock()
        self.paused = False
        self.links = {
            key: Arm(
                cfg["urdf"],
                {
                    "frame": "base_link",
                    "root": "base_link",
                    "sha256": cfg["sha256"],
                    "base": IDENTITY,
                    "tip": item["tip"],
                    "tool": item.get("tool", IDENTITY),
                },
            )
            for key, item in cfg["links"].items()
        }

    async def observe(self, cameras=()):
        data, images = await tool(
            self.cfg["observer"],
            "robot_observe",
            {
                "sources": [*cameras, self.cfg["joints"]],
                "depth_sources": [],
                "detail": "full",
            },
        )
        obs = data["result"]
        if obs.get("simulated") or obs["robot_id"] != self.cfg["robot_id"]:
            raise ValueError("观察源身份不符")
        sample = obs["states"].get(self.cfg["joints"])
        if not sample:
            raise ValueError("缺少关节数据")
        return obs, images, sample

    async def jog_target(self, body):
        side, axis, step = body["side"], body["axis"], body["step_mm"]
        if side not in SIDES or axis not in ("X", "Y", "Z"):
            raise ValueError("增量轴或手臂无效")
        if type(step) is not int or abs(step) not in (1, 5, 10, 20):
            raise ValueError("增量步长无效")
        _, _, sample = await self.observe()
        pose = self.links[side].pose(sample["data"]["joint_positions"])
        if not pose:
            raise ValueError("缺少当前工作 TCP 位姿")
        xyz = list(pose["position_m"])
        xyz["XYZ".index(axis)] += step / 1000
        return dict(body, xyz=xyz, q=list(pose["orientation"]))

    async def capture(self):
        obs, imgs, sample = await self.observe(CAMERAS)
        poses = {
            key: link.pose(sample["data"]["joint_positions"])
            for key, link in self.links.items()
        }
        sources = {}
        for meta, image in zip(obs["images"], imgs, strict=True):
            key = meta["source"]
            if key in CAMERAS:
                sources[key] = {
                    "url": f"data:{image.mimeType};base64,{image.data}",
                    "stamp": meta["captured_at"],
                }
        token = uuid.uuid4().hex
        self.captures[token] = (
            obs["observation_ref"],
            poses,
            sources,
            sample["captured_at"],
        )
        if len(self.captures) > 8:
            self.captures.popitem(last=False)
        return {
            "token": token,
            "images": sources,
            "stamp": sample["captured_at"],
            "tcp": {k: poses[k] for k in SIDES},
            "live": self.live,
            "active": next(
                (rid for rid, done in self.requests.items() if not done), None
            ),
            "paused": self.paused,
        }

    def archive(self, token):
        if token not in self.captures:
            raise ValueError("快照已过期，请重新采集")
        _, poses, images, stamp = self.captures[token]
        meta = {
            "frame": "base_link",
            "joint_stamp": stamp,
            "images": {key: image["stamp"] for key, image in images.items()},
            "tcp": {side + "_work_tcp": poses[side] for side in SIDES},
        }
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as bundle:
            for key, image in images.items():
                mime, payload = image["url"].split(",", 1)
                ext = "png" if "image/png" in mime else "jpg"
                bundle.writestr(key + "." + ext, base64.b64decode(payload))
            bundle.writestr("snapshot.json", json.dumps(meta, indent=2))
        return out.getvalue()

    async def locate(self, body):
        frame = self.captures.get(body["token"])
        if not frame:
            raise ValueError("快照已过期，请重新采集")
        ref, poses, sources, _ = frame
        source = body["source"]
        if source not in sources or not poses[source] or not poses["left_root"]:
            raise ValueError("该帧缺少相机或关节信息")
        px = body["pixel"]
        if len(px) != 2 or not all(type(x) is int and x >= 0 for x in px):
            raise ValueError("像素坐标无效")
        geo = self.cfg["geometry"]
        estimate, _ = await tool(
            geo,
            "geometry_estimate",
            {"observation_ref": ref, "source": source, "view_center_px": px},
        )
        query, _ = await tool(
            geo,
            "geometry_query",
            {"geometry_ref": estimate["geometry_ref"], "points": [px]},
        )
        result = query["result"][0]
        if query.get("simulated") or result["status"] != "valid" or not result["xyz_m"]:
            raise ValueError("没有有效深度 · " + result["status"])
        return dict(
            **project(poses[source], poses["left_root"], result["xyz_m"]),
            pixel=px,
            warnings=result.get("warnings", []),
        )

    async def execute(self, name, params):
        data, _ = await tool(self.cfg["executor"], name, params)
        return data["result"]

    async def motion(self, action, body):
        if not self.live:
            raise ValueError("只读模式")
        async with self.lock:
            if action in ("submit", "jog"):
                rid = str(uuid.UUID(body["id"]))
                if rid in self.requests:
                    raise ValueError("请求已提交，请查询原动作")
                if any(not done for done in self.requests.values()):
                    raise ValueError("上一个目标尚未结算，请先查询原动作")
                if action == "jog":
                    body = await self.jog_target(body)
                command = segment(self.cfg, body)
                self.requests[rid] = False
                try:
                    result = await self.execute("action_submit", {"segment": command})
                except ValueError:
                    self.requests[rid] = True
                    raise
            elif action == "resume":
                result = await self.execute("action_queue_resume", {})
                self.paused = result["queue_paused"]
                return result
            else:
                rid = str(uuid.UUID(body["id"]))
                if rid not in self.requests:
                    raise ValueError("找不到本服务的原请求")
                result = await self.execute("action_status", {"request_id": rid})
                if action == "stop" and result["state"] in (
                    "queued",
                    "dispatching",
                    "running",
                ):
                    await self.execute(
                        "action_stop", {"action_id": result["action_id"]}
                    )
                    result = await self.execute("action_status", {"request_id": rid})
            self.paused = result.get("queue_paused", False)
            self.requests[rid] = result["state"] not in (
                "queued",
                "dispatching",
                "running",
            )
            return {
                k: result.get(k)
                for k in (
                    "state",
                    "request_id",
                    "queue_paused",
                    "physical_stopped",
                    "error",
                )
            }


AUX_OPS = {
    "head": ("up", "down", "left", "right"),
    "base": ("forward", "back", "left", "right"),
    "lift": ("up", "down"),
    "left_gripper": ("open", "close"),
    "right_gripper": ("open", "close"),
}


def auxiliary_message(msg):
    if not isinstance(msg, dict) or type(msg.get("seq")) is not int:
        raise ValueError("指令序号无效")
    if msg.get("action") == "release":
        return {"action": "release", "seq": msg["seq"]}
    part = msg.get("part")
    if (
        msg.get("action") != "move"
        or not isinstance(part, str)
        or msg.get("op") not in AUX_OPS.get(part, ())
        or type(msg.get("tick")) is not int
    ):
        raise ValueError("此通道仅支持头部、底盘、升降和夹爪")
    return {key: msg[key] for key in ("action", "seq", "tick", "part", "op")}


async def relay_auxiliary(ws, source):
    # Preserve the original ticks, expiry, ownership and acknowledgements.
    async def commands():
        async for msg in ws.iter_json():
            await source.send(json.dumps(auxiliary_message(msg)))

    async def feedback():
        async for reply in source:
            await ws.send_text(reply)

    tasks = [asyncio.create_task(job()) for job in (commands, feedback)]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def application(console, port):
    app = Starlette()

    async def handle(request):
        host = request.headers.get("host")
        if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return Response(status_code=403)
        headers = {
            "Cache-Control": "no-store",
            "Content-Security-Policy": f"default-src 'self'; img-src data: blob:; connect-src 'self' ws://{host}; frame-ancestors 'none'; object-src 'none'",
        }
        name = request.url.path[1:]
        if request.method == "GET":
            return FileResponse(
                Path(__file__).with_name(name or "tcp.html"), headers=headers
            )
        if (
            request.headers.get("origin") != "http://" + host
            or request.headers.get("x-cua") != "1"
        ):
            return Response(status_code=403)
        try:
            body = await request.json()
            if name == "capture":
                result = await console.capture()
            elif name == "archive":
                archive = await asyncio.to_thread(console.archive, body["token"])
                return Response(archive, media_type="application/zip", headers=headers)
            elif name == "locate":
                result = await console.locate(body)
            else:
                result = await console.motion(name, body)
            return JSONResponse(result, headers=headers)
        except (ValueError, KeyError, TypeError) as exc:
            return JSONResponse({"message": str(exc)}, status_code=400)
        except Exception:
            logging.getLogger(__name__).exception("MCP call failed")
            return JSONResponse(
                {"message": "服务响应未知，请查询原请求，勿重复提交"}, status_code=502
            )

    async def stream(ws):
        host = ws.headers.get("host")
        if (
            host not in {f"127.0.0.1:{port}", f"localhost:{port}"}
            or ws.headers.get("origin") != "http://" + host
        ):
            await ws.close()
            return
        auxiliary = ws.url.path == "/aux"
        if auxiliary and not console.live:
            await ws.close()
            return
        await ws.accept()
        upstream = f"127.0.0.1:{int(console.cfg.get('preview_port', 18091))}"
        try:
            async with websockets.connect(
                f"ws://{upstream}/remote/preview",
                origin="http://" + upstream,
                proxy=None,
                open_timeout=3,
                close_timeout=1,
            ) as source:
                async for packet in source:
                    size = int.from_bytes(packet[:4])
                    meta = json.loads(packet[4 : 4 + size])
                    if meta.get("demo") is not False:
                        await ws.close(code=1008)
                        return
                    if auxiliary:
                        if meta.get("enabled") is not True:
                            await ws.close(code=1008)
                            return
                        break
                    await ws.send_bytes(packet)
                    async with asyncio.timeout(4):
                        ack = await ws.receive_json()
                    if not isinstance(ack, dict) or ack.get("seq") != meta["seq"]:
                        await ws.close(code=1008)
                        return
                    zoom = ack.get("zoom")
                    await source.send(
                        json.dumps(
                            {
                                "seq": meta["seq"],
                                "zoom": zoom if zoom in CAMERAS else None,
                            }
                        )
                    )
                else:
                    await ws.close()
                    return
            if auxiliary:
                async with websockets.connect(
                    f"ws://{upstream}/control",
                    origin="http://" + upstream,
                    proxy=None,
                    open_timeout=3,
                    close_timeout=1,
                ) as control:
                    await relay_auxiliary(ws, control)
        except WebSocketDisconnect:
            return
        except (OSError, TimeoutError, websockets.WebSocketException, ValueError):
            pass
        with suppress(WebSocketDisconnect):
            await ws.close()

    app.router.add_websocket_route("/preview", stream)
    app.router.add_websocket_route("/aux", stream)
    for name in ("", "tcp.js", "tcp.css", "remote.css"):
        app.router.add_route("/" + name, handle, methods=["GET"])
    for name in (
        "capture",
        "archive",
        "locate",
        "submit",
        "jog",
        "status",
        "stop",
        "resume",
    ):
        app.router.add_route("/" + name, handle, methods=["POST"])
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--port", type=int, default=8092)
    args = parser.parse_args()
    uvicorn.run(
        application(
            Console(json.loads(Path(args.config).read_text()), args.live), args.port
        ),
        host="127.0.0.1",
        port=args.port,
    )
