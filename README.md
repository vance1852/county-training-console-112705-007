# 合成演练教具的有效互动与带教接续

仓库提供合成的本地设备观测和回放程序。设备能力见 policy.json，原始记录和时钟约定见 [资料协议](protocol.md)。

使用 Python 3.11 标准库。项目根目录运行 python3 bench.py 浏览回放并检查行序。python3 -m unittest discover -s tests -v 用于核对资料关系和本机回放通道。python3 bench.py --listen 8765 在回环地址提供回放，--scene 可改用结构相同的记录。

## 核对与接续

python3 review.py 按轮次核对签到、暂停、辅具、时钟与搬迁，并打印给带教看的观察依据：

- `python3 review.py --run train-1` 只看一轮，`--until 16` 只看游标之前的观测（可按下一批模拟输入接续）。
- `python3 review.py --json` 输出结构化结果，便于对照或二次处理。
- `python3 review.py --url http://127.0.0.1:8765` 直接从回放通道取资料，先 `/policy` 再按 `/observations` 游标分批读取。

只采用 `source=learner` 的合成按钮和灯；手动亮灯、设备提示、暂停期间和搬迁后旧台面的迟到动作都不会计入本轮练习反馈，缺时钟证据的动作标为待查。

