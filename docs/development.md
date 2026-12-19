# DouAI 开发文档

[返回 README](../README.md) · [模型适配器](../agent.py) · [牌局规则](../rules.py) · [API 入口](../main.py)

## 运行配置

[Windows](../start.bat) 与 [Linux](../start.sh) 启动脚本优先使用项目内的 `.venv`，否则使用 PATH 中的 Python。一个 Uvicorn 进程同时提供 API、WebSocket 和 [Web 静态文件](../web/)。保持单 worker，避免重复加载模型，也让房间订阅与 AI 任务共享同一进程。

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `DOUAI_DEVICE` | `auto` | 可选 `cpu`、`cuda`。自动模式在 CUDA 不可用或推理失败时可回退 CPU |
| `DOUAI_HOST` | `0.0.0.0` | 普通 HTTP 启动脚本的绑定地址 |
| `DOUAI_PORT` | HTTP 8000，HTTPS 8443 | 更换监听端口，客户端也要同步改网址 |
| `DOUAI_DB` | 项目根目录的 `games.sqlite3` | SQLite 数据库文件，目标目录须存在且可写 |
| `DOUAI_LAN_IP` | 交互输入 | [HTTPS 启动器](../secure.py) 为该地址生成证书 |

Windows 仅本机使用 CPU 时，在 PowerShell 运行下列命令。

```powershell
$env:DOUAI_HOST = "127.0.0.1"
$env:DOUAI_DEVICE = "cpu"
.\start.bat
```

Ubuntu 等效命令为 `DOUAI_HOST=127.0.0.1 DOUAI_DEVICE=cpu sh start.sh`。

### CUDA

先用 `nvidia-smi` 查看显卡与驱动。在 [PyTorch 安装选择器](https://pytorch.org/get-started/locally/) 选择与本机兼容的安装命令，替换 README 中安装 CPU 版 torch 的步骤。下面是开发环境使用的组合，在已激活的虚拟环境中执行。

```bash
python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124
python -m pip install -r requirements.txt
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
```

启动后访问 [模型状态](http://localhost:8000/api/model/status) 检查实际设备、已加载角色和错误信息。显式指定 `cuda` 时，若无法加载模型，界面会显示未就绪。模型不可用时，仍可线下手动记牌或使用三人真人房。

## 手机相机配置

浏览器对连续取景有[安全上下文要求](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia)。仅使用照片上传时可以继续运行普通 HTTP。要在手机上连续取景，请先停止普通服务，避免同一局同时由两个服务进程管理。

1. 双击 [start-https.bat](../start-https.bat)，或在 Python 环境中运行 `python -B secure.py`，输入与手机同网的电脑 IPv4。
2. 打开 `https://电脑IPv4:8443/`。启动器会在 `.tls/该地址/` 下为该地址和 localhost 生成本地服务器证书，签发私钥不落盘。HTTPS 启动器固定监听所有网卡。
3. 启动器不会更改系统信任设置。如果手机不信任本地签发者，可以使用已有的受信任 HTTPS 反向代理并转发 WebSocket，或按设备管理要求核对并信任自己生成的 `DouAI-local.crt`。不要分享 `server.key`、整个 `.tls` 目录或数据库。
4. 用同一 HTTPS 地址建局，授权浏览器访问相机。关闭识牌面板会停止采集。若要继续原 HTTP 网址下的历史，请恢复原协议和端口。

## 权重清单

出牌模型取自 [上游 baseline/best](https://github.com/EdwardPooh/douzero-resnet-2.0/tree/85afd773abd01c411f543d6ade5b99a4fde327d2/Douzero_Resnet/baseline/best)，固定提交 `85afd773abd01c411f543d6ade5b99a4fde327d2`。三份 ckpt 共 42,600,979 字节。启动时逐个校验 SHA-256 并严格匹配参数。文件损坏时可从此仓库恢复对应文件并重启。自训识牌权重单独按需加载到 CPU。

| 权重 | 用途 | SHA-256 |
| --- | --- | --- |
| `models/landlord.ckpt` | 地主 | `df11501facc740b10bb5f8ea32e7476b4aa32af9eff4371ffb6c27aef85009ef` |
| `models/landlord_down.ckpt` | 地主下家 | `ab356cd313e871f2cc0ad33018e5aa3b2a8b5524e22c5731a6465152c7ff20b7` |
| `models/landlord_up.ckpt` | 地主上家 | `a4b502fa1a7a04b2cce34c404e7f6f5c5c6b54e7865c1129b136e1e5aa28e72c` |
| `models/ranks.pt` | 牌角字符 CNN | `ed88cfe52688680a4bfba6aaf95f22417ecd43d5436999ff0673bdfa0c6d5d6d` |

### 从牌局到推荐

- [game.py](../game.py) 只保存当前座位的手牌和公开事件。线下助手能核对牌型、剩余张数和已知底牌等约束，无法证明对手确实持有某张未见牌。[rooms.py](../rooms.py) 在服务端保存实际发牌，为每个参与者重建独立视图。
- [vendor/moves.py](../vendor/moves.py) 整合上游 `move_generator.py` 和 `utils.py` 的动作生成逻辑。[rules.py](../rules.py) 负责牌型与压制关系。顺子、连对与飞机只允许 3 至 A，分别至少 5 单、3 对或 2 个三张。飞机单翼可重复但不能使用机身点数，双翼需要不同对子。四带二单可带一对，四带二对需要两种不同点数。歧义牌型先判纯连三，再按符合长度的较高机身判定。
- [agent.py](../agent.py) 按上游 `env_res.py` 和 `deep_agent.py` 的 best 分支编码。每个候选的 `z` 为 `40 × 54`，前八行是动作、三家剩余张数、我的牌、其他两家合计、已知底牌和地主、上家、下家各自已出牌。余下 32 行使用最近 32 手倒序，左侧补 -1，过牌填零。`x` 使用 15 个固定角色参数。`T / 2 / X / D` 对应 `10 / 17 / 20 / 30`。
- [vendor/resnet.py](../vendor/resnet.py) 从上游 `models_res.py` 提取 BasicBlock 和 ResnetModel。三种角色的样例张量已与上游逐元素比对。推理使用 `eval()` 和 `torch.inference_mode()`，每批最多 128 个动作，按原始 `values` 排序。
- [vision.py](../vision.py) 使用 OpenCV 分割连通域，再用 [glyph.py](../glyph.py) 中的字符 CNN 分类。训练样本由多字体、旋转、模糊和笔画扰动合成。数字 1 与 0 可合并为 10，竖排 JOKER 依据红黑色区分大小王。字符分数不能代表整手识别准确率。

## API 速查

启动后查看 [Swagger UI](http://localhost:8000/docs) 或 [OpenAPI JSON](http://localhost:8000/openapi.json)。Swagger UI 的外部脚本可能需要联网。牌局和房间 HTTP 请求需要 `X-Client`，值为同一客户端持久保存的 32 位小写十六进制随机标识。它关联本地记录，请勿在日志或公开示例中粘贴自己的值。

下面的 Python 示例会在当前服务中创建一局独立的测试牌局。

```python
import secrets
import httpx

game_id = secrets.token_hex(16)
with httpx.Client(base_url="http://127.0.0.1:8000/api/",
                  headers={"X-Client": secrets.token_hex(16)}, timeout=15) as client:
    state = client.post("game/create", json={
        "game_id": game_id, "my_position": "landlord",
        "hand": "33445566778899JQK", "bottom": "A2D",
    }).raise_for_status().json()
    result = client.get(f"game/{game_id}/recommend",
                        params={"version": state["state_version"]})
    print(result.raise_for_status().json()["options"])
```

| 请求 | 用途 |
| --- | --- |
| `GET /api/health`、`GET /api/model/status` | 服务与模型状态 |
| `POST /api/game/create`、`GET /api/games` | 创建助手牌局、列出本客户端历史 |
| `GET /api/game/{id}` | 恢复当前可见状态。子路径有 `history`、`counter`、`legal-actions` 和 `recommend?version=N` |
| `POST /api/game/{id}/{op}` | `action`、`pass`、`undo`、`reset`、`edit` 都需要 `version`。出牌传 `player` 和 `cards`，过牌只需再传 `player`。修改记录另传 `seq`，可选 `truncate` |
| `POST /api/rooms` | `humans` 取 1、2、3，决定真人座位数 |
| `GET /api/rooms/{code}` | 获取本人视图。使用 POST 子路径 `join` 加入或 `act` 提交带版本的动作 |
| `WS /api/rooms/{code}/live` | 第一条消息发送客户端标识，后续接收座位视图和保活消息 |
| `POST /api/vision/scan` | JPEG、PNG 或 WebP 原始字节，最多 4 MiB、600 万像素。返回候选牌与检测结果，不修改牌局 |

版本冲突返回 409，应先刷新状态。非法输入通常返回 422，模型不可用返回 503。修正早期出牌导致后续动作失效时，先检查冲突步数，用户明确同意后再提交 `truncate=true`。

## 测试与性能

在项目根目录激活虚拟环境，运行 `python -B -m unittest discover -s tests -v`。16 个测试覆盖牌型、底牌约束、胜负、重放、版本冲突、模型推理、对战、手牌隔离和图片输入。

浏览器回归还需本机 Chrome、Node.js 和 Playwright。确保 `python` 指向已安装依赖的环境，或通过 `PYTHON` 指定解释器路径。

```bash
npm install --no-save --package-lock=false playwright
node tests/browser.cjs
```

测试使用独立临时数据库和端口 18304。Chrome 已覆盖桌面、手机横竖屏视口、三种对战人数、重连、图片上传和模拟摄像头自动记牌。尚未在 Ubuntu、实体手机和多副实体牌上系统验证。

性能样例来自 Windows、Python 3.11.7、PyTorch 2.6.0+cu124 和 RTX 3050 Ti Laptop。使用 README 中的地主起手牌，首轮 41 个合法动作。下表每项取 10 次样本，CPU 与 GPU 分开测量，不含启动和浏览器网络延迟。

| 测量项 | 中位耗时 | 最大耗时 |
| --- | ---: | ---: |
| CUDA 推荐，含合法动作、编码、评分与排序 | 9.74 ms | 32.40 ms |
| CPU 推荐 | 49.84 ms | 87.74 ms |
| TestClient 提交出牌 | 16.40 ms | 18.03 ms |

另一次连续 75 次 CUDA 推荐中，每 25 次采样时 PyTorch 已分配显存均为 60,144,640 字节，预留显存均为 75,497,472 字节。该统计不含驱动上下文。首次推理、不同手牌复杂度与系统负载都会影响结果。
