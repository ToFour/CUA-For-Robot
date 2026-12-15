"""Forward kinematics for a verified, fixed-base serial arm. Units are m and rad."""

import hashlib
import math
import xml.etree.ElementTree as ET
from pathlib import Path


def multiply(a, b):
    x, y, z, w = a
    i, j, k, r = b
    return (
        w * i + x * r + y * k - z * j,
        w * j + y * r + z * i - x * k,
        w * k + z * r + x * j - y * i,
        w * r - x * i - y * j - z * k,
    )


def inverse(q):
    x, y, z, w = q
    return -x, -y, -z, w


def rotate(q, p):
    return multiply(multiply(q, (*p, 0)), inverse(q))[:3]


def rotation(axis, angle):
    scale = math.sin(angle / 2) / math.hypot(*axis)
    return (*(v * scale for v in axis), math.cos(angle / 2))


def compose(a, b):
    p, q = a
    d, r = b
    return tuple(x + y for x, y in zip(p, rotate(q, d))), multiply(q, r)


def calibration(cfg):
    p = cfg["translation"]
    q = cfg["xyzw"]
    if (
        len(p) != 3
        or len(q) != 4
        or not all(map(math.isfinite, p + q))
        or abs(math.hypot(*q) - 1) > 1e-5
    ):
        raise ValueError("Invalid mounting transform")
    return p, q


def vector(element, attr):
    return tuple(map(float, element.get(attr, "0 0 0").split()))


class Arm:
    def __init__(self, model, cfg):
        data = Path(model).read_bytes()
        if hashlib.sha256(data).hexdigest() != cfg["sha256"]:
            raise ValueError("Check the URDF version")
        joints = {
            j.find("child").get("link"): j for j in ET.fromstring(data).findall("joint")
        }
        self.frame = cfg["frame"]
        p, q = calibration(cfg["base"])
        self.start = rotate(inverse(q), [-v for v in p]), inverse(q)
        self.tool = calibration(cfg["tool"])
        self.chain = []
        link = cfg["tip"]
        while link != cfg["root"]:
            joint = joints.pop(link)
            link = joint.find("parent").get("link")
            origin = joint.find("origin")
            if origin is None:
                origin = ET.Element("origin")
            roll, pitch, yaw = vector(origin, "rpy")
            q = multiply(
                rotation((0, 0, 1), yaw),
                multiply(rotation((0, 1, 0), pitch), rotation((1, 0, 0), roll)),
            )
            kind = joint.get("type")
            if kind not in ("fixed", "revolute", "continuous", "prismatic"):
                raise ValueError("Unsupported joint type")
            axis = None if kind == "fixed" else vector(joint.find("axis"), "xyz")
            self.chain.append(
                (joint.get("name"), (vector(origin, "xyz"), q), axis, kind)
            )

    def pose(self, values):
        result = self.start
        for name, mount, axis, kind in reversed(self.chain):
            result = compose(result, mount)
            if axis:
                if name not in values or not math.isfinite(values[name]):
                    return None
                if kind == "prismatic":
                    result = compose(
                        result, ([v * values[name] for v in axis], (0, 0, 0, 1))
                    )
                else:
                    result = compose(result, ((0, 0, 0), rotation(axis, values[name])))
        p, q = compose(result, self.tool)
        return {"frame_id": self.frame, "position_m": list(p), "orientation": list(q)}
