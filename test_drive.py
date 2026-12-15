import unittest
from server import Drive, Demo


class TestDrive(unittest.TestCase):
    def test_10hz(self):
        robot = Demo()
        events = []
        robot.stop = events.append
        drive = Drive(robot)
        for i in range(100):
            drive.expire(i / 10)
            drive.input("a", "base", "forward" if i < 50 else "back", i / 10)
        self.assertEqual(events, ["base"])
        drive.expire(10.19)
        self.assertEqual(drive.active, ("base", "back"))
        drive.expire(10.21)
        self.assertIsNone(drive.active)
        self.assertEqual(events, ["base", "base"])

    def test_owner(self):
        drive = Drive(Demo())
        drive.input("a", "lift", "up", 0)
        with self.assertRaises(ValueError):
            drive.input("b", "lift", "down", 0.1)
        drive.stop()
        drive.input("b", "lift", "down", 0.2)
        self.assertEqual(drive.owner, "b")

    def test_readonly(self):
        robot = Demo()
        robot.enabled = False
        with self.assertRaises(ValueError):
            Drive(robot).input("a", "head", "up", 0)


class TestKinematics(unittest.TestCase):
    def test_mount_and_tool(self):
        import tempfile, hashlib, math
        from pathlib import Path
        from kinematics import Arm

        data = b'<robot><joint type="revolute" name="j"><parent link="base"/><child link="tip"/><axis xyz="0 0 1"/></joint></robot>'
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "test.urdf"
            p.write_bytes(data)
            arm = Arm(
                p,
                dict(
                    sha256=hashlib.sha256(data).hexdigest(),
                    root="base",
                    tip="tip",
                    frame="test",
                    base=dict(translation=[1, 0, 0], xyzw=[0, 0, 0, 1]),
                    tool=dict(translation=[1, 0, 0], xyzw=[0, 0, 0, 1]),
                ),
            )
            self.assertIsNone(arm.pose({}))
            result = arm.pose({"j": math.pi / 2})
            for a, b in zip(result["position_m"], [-1, 1, 0]):
                self.assertAlmostEqual(a, b)
