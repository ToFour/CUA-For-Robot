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

## Agentloop 工作 TCP 控制台

头部、底盘、升降支持 10 Hz 连点，左右夹爪点击一次执行一次。「停止连续控制」释放当前页面的连续控制，「停止 TCP」停止已提交的绝对目标。连续控制沿用遥控服务的 300 ms 输入超时。启用实机控制时，工作台和现场遥控服务均须以 `--live` 启动。

双臂可选「目标 TCP」或「增量 TCP」。目标模式填写 `base_link` 下的 XYZ（米）和 XYZW 四元数。增量模式选择 1、5、10 或 20 mm，每次点击按当前工作 TCP 的基座 XYZ 移动一步并保持朝向。两种模式共用 MoveP 状态查询和停止，上一条手臂指令结束后可提交下一条。

图像区上排显示左腕、头部、右腕实时画面，点击可放大。下排保留取点快照，点击「重新采集」才会替换。点击「下载快照 ZIP」保存当前快照原图和 snapshot.json（各路源时间、关节时间、双臂工作 TCP 位姿）。服务器只缓存最近 8 次采集，实时预览不占用快照缓存。

实时预览复用同一机器人工作站的 `/remote/preview`，默认端口 18091，可在 tcp.local.json 设置 `preview_port`。没有预览服务时，先加载该机器人 ROS 环境，在独立终端运行 `uv run --locked --extra agent server.py --ros --port 18091`（只读）。仅需转发下方 TCP 工作台端口。预览断开时快照仍可独立使用。


```sh
uv run --locked --extra agent python -m unittest
uv run --locked --extra agent tcp.py --config tcp.local.json --port 8092
```

本机浏览器打开 `http://127.0.0.1:8092/`。默认只读，现场授权后启动命令加 `--live`。此端口需同端口 SSH 转发。请只使用一个运动控制入口，操作工作台时，请勿通过其他网页、客户端或策略模型发动作。

1. 重新采集三路鱼眼快照。画面冻结，角落显示各帧源时间。点击图像或先放大再点选。页面把显示位置还原到原图像素，用同一次观察的关节数据和相机标定换算 MoGe 的单目预测。观察的各个采样时间可能不同。换姿态或移动物体后重新采集。
2. 点选只返回物体表面位置。基座 XYZ 使用 `base_link`，左臂根 XYZ 仅供参考。测距误差、遮挡、外参误差和目标朝向均影响抓取。表面点不能直接当作抓取位姿。
3. 读取对应侧快照姿态，再编辑目标。目标是 `base_link` 下工作 TCP 的 XYZ（m）和单位四元数（x,y,z,w）。执行一次只提交该侧的 `cartesian_movep`，TCP 为 `left_work_tcp` 或 `right_work_tcp`。不要在目标上重复添加工具偏移。执行器使用实时机器人状态将目标转换到控制器坐标。
4. 绝对目标不需要连点。用原请求 ID 查询 `action_status`，关闭浏览器不会取消已提交动作。手动停止调用 `action_stop(action_id)`，会暂停共享队列，恢复会继续执行其他待处理动作。状态未知时核对原请求和物理反馈，不重发。

私有配置 `tcp.local.json` 的字段如下。不要发布真实配置、模型或快照。

- `observer`、`geometry`、`executor` 为工作站各自的 HTTP MCP 地址。分别提供 `robot_observe`、`geometry_estimate` 与 `geometry_query`、`action_submit` 与查询/停止/恢复。
- `robot_id`、`config_version` 取执行器身份。`joints` 指向输出 URDF 关节值的观察源。`urdf` 为本地模型路径，`sha256` 为模型摘要。可配置 `timeout_s` 和 `speed_scale`，默认 30 秒和 0.1。
- `links` 是以 `head`、`left_wrist`、`right_wrist`、`left_root`、`left`、`right` 为键的对象。每项含父连杆名 `tip` 和位姿 `tool`（父连杆到目标帧的 translation 和 xyzw）。前三项使用相机光学外参，左臂根使用单位变换，最后两项使用执行器工作 TCP 定义。根连杆统一为 `base_link`。
