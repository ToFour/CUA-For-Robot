# CUA For Robot

Browser teleoperation for computer-use agents and Onero H1. Three fisheye previews, labeled buttons, separate control and video WebSockets. Experimental software.

## 本机模拟

用 Python 3.12 和 uv 在项目目录运行 `uv run --locked server.py`，打开 [遥控台](http://127.0.0.1:8090/)。模拟不导入 ROS。点击相机放大，Esc 返回。

## ROS 2 Jazzy

工作站加载 ROS 和现场通信环境后运行 `uv run --locked server.py --ros`。默认只读。远程使用同端口 SSH 隧道，例如 `ssh -NT -L 127.0.0.1:8090:127.0.0.1:8090 user@workstation`。不要将服务开放到公网。

确认控制权、机构限位、急停和现场安全条件后才可加 `--live`。不要与其他控制器同时使用。实机运动尚未验收。

- 底盘、头部和升降使用速度指令。按名称点击，例如“底盘 前进”、“头部 左转”、“升降 上升”。每秒重复点击 10 次可续期。切换方向只保留当前输入。
- 双臂使用各自臂根系 XYZ 小步 MoveL。仅在确认 /left_pose、/right_pose 反馈为对应臂根坐标系下的控制 TCP 后使用 `--arm-frame LEFT RIGHT` 指定两路 frame ID。无匹配反馈时不能计算相对位移。点位动作不保证每秒到位 10 次。
- 夹爪开合是独立指令，不随输入超时撤销。300 ms 无方向输入或控制连接断开时请求停止当前方向动作。停止全部仅作用于本服务发起的当前动作，无法代替硬件急停。断电、进程崩溃或 ROS 链路故障可能导致停止消息无法送达。
- 预览使用压缩图像，刷新率与往返延迟受网络和设备影响。回执不表示物理停稳。

接口依据 [传感器](https://onerobot-sdk.github.io/onerobot-H1/hardware/sensors.html) 和 [执行器](https://onerobot-sdk.github.io/onerobot-H1/hardware/actuators.html)。
