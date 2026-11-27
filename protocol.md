# 资料协议

observations.ndjson 每行一条观测，seq 是连续的回放序号，at 是协议约定单位下的事件时间，device 是来源，kind 指明观测类型。ref 或 refs 只在类型约定给出时用来关联记录。除明示的设备独立时钟外，时间都按场地共同时间处理。

GET /observations?after=0&limit=16 返回游标之后的原始消息。GET /policy 读取现场设备与用途约定。POST /intents 收到包含 device、id、action 的结构时返回待交设备的传输凭据，实际作用另由设备观测确认。回放在进程关停时结束，不改输入资料。

stage 显示台架实际生效的练习标识与模式，coach_assign 确认带教人。attach 是本次台面辅具，action 报辅具会话、教具时钟和实际动作来源。只计算 source=learner 的合成按钮和灯，手动工装亮灯可调试但无教学结果。pause 与 resume 当地生效，ref 是对应台架。move 提供教学上允许继续的边界，已签认的轮次保持历史。clock 从指定设备的 tick 映射场地秒，以 offset 和 err 确定闭区间。 例行记录 at 为回放收到的场地秒，action 的 tick 是设备本地值，at_local 是台架确认的现场生效秒。 步骤必须依 segments 中的列示顺序，设备可证明的时间范围需要支持步骤上限 max_gap_s；没有证明时当前步骤待查。clock_review 是对本次开机原时钟证据的修订，保留原签认中实际采用的时钟证据。
