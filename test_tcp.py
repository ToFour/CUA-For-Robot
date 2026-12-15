import io
import json
import math
import unittest
import uuid
import zipfile
from unittest.mock import AsyncMock, Mock

try:
    from tcp import Console, auxiliary_message, project, segment
except ModuleNotFoundError as exc:
    if exc.name != "mcp":
        raise
    raise unittest.SkipTest("use --extra agent") from exc

CFG = {"robot_id": "example", "config_version": "v1", "links": {}}


def target(side):
    return {
        "id": str(uuid.uuid4()),
        "side": side,
        "xyz": [0.2, 0.3, 0.4],
        "q": [0, 0, 0, 1],
    }


class TestTCP(unittest.IsolatedAsyncioTestCase):
    def test_auxiliary_excludes_arm_jogs_and_preserves_tick(self):
        msg = {"action": "move", "seq": 7, "tick": 19, "part": "base", "op": "forward"}
        self.assertEqual(auxiliary_message(msg), msg)
        for changes in (
            {"part": "left_arm", "op": "x+"},
            {"op": "up"},
            {"action": "stop"},
            {"tick": None},
        ):
            with self.assertRaises(ValueError):
                auxiliary_message(dict(msg, **changes))
        self.assertEqual(
            auxiliary_message({"action": "release", "seq": 8}),
            {"action": "release", "seq": 8},
        )

    async def test_jog_uses_fresh_work_tcp_and_preserves_orientation(self):
        console = Console(CFG, True)
        console.observe = AsyncMock(
            return_value=({}, [], {"data": {"joint_positions": {"joint": 1}}})
        )
        pose = {"position_m": [0.2, 0.3, 0.4], "orientation": [0, 1, 0, 0]}
        console.links["left"] = Mock()
        console.links["left"].pose.return_value = pose
        body = {"id": str(uuid.uuid4()), "side": "left", "axis": "Z", "step_mm": -5}
        console.execute = AsyncMock(
            return_value={"request_id": body["id"], "state": "running"}
        )
        await console.motion("jog", body)
        console.observe.assert_awaited_once_with()
        console.links["left"].pose.assert_called_once_with({"joint": 1})
        name, args = console.execute.await_args.args
        self.assertEqual(name, "action_submit")
        (command,) = args["segment"]["commands"]
        self.assertEqual(command["position_m"], [0.2, 0.3, 0.395])
        self.assertEqual(command["orientation_xyzw"], pose["orientation"])
        self.assertEqual(command["tcp_id"], "left_work_tcp")
        self.assertEqual(command["mode"], "cartesian_movep")
        self.assertEqual(command["frame_id"], "base_link")
        with self.assertRaises(ValueError):
            await console.motion("jog", body)
        console.execute.assert_awaited_once()

    def test_same_work_frame(self):
        for side in ("left", "right"):
            body = target(side)
            (cmd,) = segment(CFG, body)["commands"]
            self.assertEqual(cmd["mode"], "cartesian_movep")
            self.assertEqual(cmd["frame_id"], "base_link")
            self.assertEqual(cmd["component"], side + "_arm")
            self.assertEqual(cmd["tcp_id"], side + "_work_tcp")
            self.assertEqual(cmd["position_m"], body["xyz"])
            self.assertEqual(cmd["orientation_xyzw"], body["q"])
        for q in [[0] * 4, [0, 0, 0, math.nan], [1, 1, 0, 0]]:
            with self.assertRaises(ValueError):
                segment(CFG, dict(target("left"), q=q))

    def test_camera_to_base_and_left_root(self):
        camera = {"position_m": [1, 2, 3], "orientation": [0, 1, 0, 0]}
        root = {"position_m": [1, 1, 1], "orientation": [1, 0, 0, 0]}
        result = project(camera, root, [0.25, 0, 1])
        self.assertEqual(result, {"base": (0.75, 2, 2), "left_root": (-0.25, -1, -1)})

    async def test_no_retry_and_stop(self):
        console = Console(CFG, True)
        body = target("right")
        running = {
            "state": "running",
            "request_id": body["id"],
            "action_id": "original",
        }
        console.execute = AsyncMock(
            side_effect=[
                running,
                running,
                {},
                dict(running, state="cancelled", queue_paused=True),
            ]
        )
        await console.motion("submit", body)
        with self.assertRaises(ValueError):
            await console.motion("submit", body)
        result = await console.motion("stop", body)
        self.assertTrue(result["queue_paused"])
        calls = [c.args for c in console.execute.await_args_list]
        self.assertEqual(
            [c[0] for c in calls],
            ["action_submit", "action_status", "action_stop", "action_status"],
        )
        self.assertEqual(calls[2][1], {"action_id": "original"})

    def test_download_uses_selected_snapshot(self):
        console = Console(CFG, False)
        for token, data in [("first", "YQ=="), ("second", "Yg==")]:
            images = {"head": {"url": "data:image/jpeg;base64," + data, "stamp": token}}
            poses = {"left": {"stamp": token}, "right": None}
            console.captures[token] = ("ref", poses, images, token)
        with zipfile.ZipFile(io.BytesIO(console.archive("first"))) as bundle:
            self.assertEqual(bundle.read("head.jpg"), b"a")
            meta = json.loads(bundle.read("snapshot.json"))
            self.assertEqual(meta["images"]["head"], "first")
            self.assertEqual(meta["tcp"]["left_work_tcp"]["stamp"], "first")
            self.assertEqual(meta["frame"], "base_link")
        with self.assertRaises(ValueError):
            console.archive("missing")

    async def test_read_only(self):
        console = Console(CFG, False)
        console.execute = AsyncMock()
        for action in ["submit", "stop", "resume"]:
            with self.assertRaises(ValueError):
                await console.motion(action, target("left"))
        console.execute.assert_not_awaited()
