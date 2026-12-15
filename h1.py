"""ROS 2 Jazzy adapter for the Onero H1 public topics."""

import json
import math
import threading
import time
from datetime import datetime, timezone

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
from rclpy.executors import SingleThreadedExecutor
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage, JointState
from std_msgs.msg import Empty, Int32, String

VELOCITY = {
    "head": {
        "up": ("angular", "y", -0.2),
        "down": ("angular", "y", 0.2),
        "left": ("angular", "z", -0.2),
        "right": ("angular", "z", 0.2),
    },
    "lift": {"up": ("linear", "z", 0.04), "down": ("linear", "z", -0.04)},
    "base": {
        "forward": ("linear", "x", 0.08),
        "back": ("linear", "x", -0.08),
        "left": ("angular", "z", 0.2),
        "right": ("angular", "z", -0.2),
    },
}


class H1:
    demo = False

    def __init__(self, enabled, frames, model=None):
        self.enabled = enabled
        self.frames = dict(zip(("left_arm", "right_arm"), frames or []))
        self.arms = {}
        if model:
            from kinematics import Arm
            from pathlib import Path

            config = json.loads(Path(model).read_text())
            for key in ("left_arm", "right_arm"):
                self.arms[key] = Arm(config["urdf"], config[key])
                self.frames[key] = self.arms[key].frame
        self.feedback = {}
        self.images = {}
        self.outputs = {}
        rclpy.init()
        self.node = rclpy.create_node("cua_for_robot")

        def sub(kind, topic, callback):
            self.node.create_subscription(
                kind, topic, callback, qos_profile_sensor_data
            )

        def pub(key, kind, topic):
            if enabled:
                self.outputs[key] = self.node.create_publisher(kind, topic, 1)

        for camera, source in [
            ("left_wrist", "left"),
            ("right_wrist", "right"),
            ("head", "head"),
        ]:
            sub(
                CompressedImage,
                f"/{source}/camera/rgb",
                lambda m, k=camera: self.camera(k, m),
            )
        sub(JointState, "/h1/joint_states", self.head)
        sub(JointState, "/lift/joint_states", self.lift)
        for side in ["left", "right"]:
            key = side + "_arm"
            sub(
                PoseWithCovarianceStamped,
                f"/{side}_pose",
                lambda m, k=key: self.pose(k, m),
            )
            pub(key, String, f"/{key}/movep")
            pub(key + "_stop", Empty, f"/{key}/stop")
        for key in VELOCITY:
            pub(key, Twist, "/cmd_vel" if key == "base" else f"/{key}/cmd_vel")
        pub("grip", Int32, "/joystick_info")
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)
        self.thread = threading.Thread(target=self.executor.spin, daemon=True)
        self.thread.start()

    def camera(self, key, msg):
        t = msg.header.stamp
        stamp = datetime.fromtimestamp(t.sec + t.nanosec / 1e9, timezone.utc).isoformat(
            timespec="milliseconds"
        )
        self.images[key] = (
            time.monotonic(),
            dict(captured_at=stamp, jpeg=bytes(msg.data)),
        )

    def head(self, msg):
        values = dict(zip(msg.name, msg.position))
        for key, arm in self.arms.items():
            pose = arm.pose(values)
            if pose:
                self.feedback[key] = (time.monotonic(), pose)
        if "head_yaw" in values and "head_pitch" in values:
            self.feedback["head"] = (
                time.monotonic(),
                dict(positions_rad=[values["head_yaw"], values["head_pitch"]]),
            )

    def lift(self, msg):
        if len(msg.position):
            self.feedback["lift"] = (time.monotonic(), dict(height_m=msg.position[0]))

    def pose(self, key, msg):
        if key in self.arms:
            return
        p = msg.pose.pose
        values = [getattr(p.position, a) for a in "xyz"]
        quat = [getattr(p.orientation, a) for a in "xyzw"]
        if all(map(math.isfinite, values)) and abs(math.hypot(*quat) - 1) < 0.001:
            self.feedback[key] = (
                time.monotonic(),
                dict(frame_id=msg.header.frame_id, position_m=values, orientation=quat),
            )

    def snapshot(self):
        now = time.monotonic()

        def recent(data):
            return {k: v for k, (ts, v) in data.copy().items() if now - ts < 0.5}

        return recent(self.feedback), recent(self.images)

    def move(self, part, op):
        if part in VELOCITY:
            group, axis, value = VELOCITY[part][op]
            msg = Twist()
            setattr(getattr(msg, group), axis, value)
            self.outputs[part].publish(msg)
        elif part.endswith("_gripper"):
            self.outputs["grip"].publish(
                Int32(data=(11 if part == "left_gripper" else 13) + int(op == "close"))
            )
        else:
            pose = self.snapshot()[0].get(part)
            if (
                not pose
                or not pose["frame_id"]
                or self.frames.get(part) != pose["frame_id"]
            ):
                raise ValueError("需要匹配臂根坐标系的 TCP 反馈")
            xyz = pose["position_m"].copy()
            xyz["xyz".index(op[0])] += 0.005 if op[1] == "+" else -0.005
            target = dict(
                position=dict(zip("xyz", xyz)),
                orientation=dict(zip("xyzw", pose["orientation"])),
            )
            self.outputs[part].publish(
                String(
                    data=json.dumps(dict(pose=target, speed_scale=0.3), allow_nan=False)
                )
            )

    def stop(self, part):
        if part in VELOCITY:
            self.outputs[part].publish(Twist())
        elif part.endswith("_arm"):
            self.outputs[part + "_stop"].publish(Empty())

    def close(self):
        self.executor.shutdown()
        self.thread.join()
        self.node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
