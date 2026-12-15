# CUA For Robot

Browser teleoperation for computer-use agents and Onero H1. Three fisheye previews, labeled buttons, separate control and video WebSockets. Experimental software.

## 本机模拟

用 Python 3.12 和 uv 在项目目录运行 `uv run --locked server.py`，打开 [遥控台](http://127.0.0.1:8090/)。模拟不导入 ROS。点击相机放大，Esc 返回。

## ROS 2 Jazzy

工作站加载 ROS 和现场通信环境后运行 `uv run --locked server.py --ros`。默认只读。远程使用同端口 SSH 隧道，例如 `ssh -NT -L 127.0.0.1:8090:127.0.0.1:8090 user@workstation`。不要将服务开放到公网。

确认控制权、机构限位、急停和现场安全条件后才可加 `--live`。不要与其他控制器同时使用。实机运动尚未验收。

- 底盘、头部和升降使用速度指令。按名称点击，例如“底盘 前进”、“头部 左转”、“升降 上升”。每秒重复点击 10 次可续期。切换方向只保留当前输入。
- 双臂使用各自臂根系 XYZ 小步 MoveP（每步 5 mm，速度倍率 0.3），末端路径不保证直线。仅在确认 /left_pose、/right_pose 反馈为对应臂根坐标系下的控制 TCP 后使用 `--arm-frame LEFT RIGHT` 指定两路 frame ID。无匹配反馈时不能计算相对位移。点位动作不保证每秒到位 10 次。
- 夹爪开合是独立指令，不随输入超时撤销。300 ms 无方向输入或控制连接断开时请求停止当前方向动作。停止全部仅作用于本服务发起的当前动作，无法代替硬件急停。断电、进程崩溃或 ROS 链路故障可能导致停止消息无法送达。
- 预览使用压缩图像，刷新率与往返延迟受网络和设备影响。回执不表示物理停稳。

接口依据 [传感器](https://onerobot-sdk.github.io/onerobot-H1/hardware/sensors.html) 和 [执行器](https://onerobot-sdk.github.io/onerobot-H1/hardware/actuators.html)。

### 从关节状态计算 TCP

不发布末端位姿的工作站可用 `--model arms.local.json`。它读取 `/h1/joint_states` 中按 URDF 命名的弧度关节角。工作站本地提供模型和两臂标定，模型和标定都不在仓库中。配置为 JSON 对象。

| 字段 | 含义 |
|---|---|
| `urdf` | URDF 文件路径 |
| `left_arm` 与 `right_arm` | 各一个对象，分别包含下列字段 |
| `sha256` | URDF 文件的 SHA-256 |
| `root`, `tip` | URDF 臂根与法兰连杆名 |
| `frame` | 页面显示的该侧控制器坐标系名 |
| `base` | 控制器臂根在 URDF 臂根中的位姿 |
| `tool` | 控制器 TCP 在法兰中的位姿 |

两个位姿均使用 `translation`（三元素米制数组）和 `xyzw`（四元素单位四元数）。控制 TCP 位姿由 base 的逆变换、臂链正运动学和 tool 依次相乘得到。模型启用时不混用直接位姿反馈。

### 响应测试

`uv run --locked python -m unittest` 检查方向切换、输入失效、只读模式、控制权及合成臂链。通过 `/control` 发送递增序号的 `{"action":"ping","seq":1}` 可测试不触发动作的往返延迟。视频流用独立 WebSocket 传输三张 JPEG，普通预览上限 320×240，放大查看上限 800×600。最多两批画面在途。指令过期后不自动重发。

一次 10 秒只读测试中，三路相机开启，100 个 10 Hz 探测全部返回，往返中位数 14 ms、P95 63 ms、最大 93 ms。头部画面按不同源时间戳计约 15.1 fps，显示间隔 P95 为 97 ms。该结果只描述一次网络和页面测试，不能保证实时性或机械执行速率。
