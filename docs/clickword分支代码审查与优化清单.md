# `feature/clickword-captcha` 分支代码审查与功能优化清单

- **审查日期**：2026-12-25
- **审查范围**：`main (5282ef3)..feature/clickword-captcha (8dadfb2)`（共 2 个提交，涉及 34 个文件）
- **基线验证**：`git diff --check` 无格式告警；离线回归测试 `320 passed`（依赖本地未入库抓包图的 5 个用例跳过）
- **清单原则**：
  - **第一部分（本轮进行优化）**：仅聚焦本分支修改涉及的**核心代码功能、边界正确性、抢票关键路径耗时与打包运行可用性**（共 13 项，`F-01` ~ `F-13`）。
  - **第二部分（本轮不进行优化）**：离线实验脚本、依赖去重、仓库元数据、Git 历史拆分与纯文档同步等非核心功能项，完整列出备查并统一标注 **【本轮不进行优化】**（共 6 项，`N-01` ~ `N-06`）。

---

## 一、本分支代码功能优化清单（本轮拟实施）

优先级定义：
- **P0**：明确功能缺陷（逻辑错位、异常被静默吞没、非法输入未拦截）
- **P1**：流程健壮性与兼容层边界缺陷（错误恢复联动、重试浪费、垫片通道序、CLI 行为）
- **P2**：抢票关键路径耗时优化、发布包功能自检与功能单测补强

### 总览表

| 编号 | 优先级 | 模块 / 文件 | 问题摘要 | 本轮动作 |
| --- | :---: | --- | --- | --- |
| F-01 | P0 | `xdty_booking/core/booking_engine.py:317-339` | `addOrder` 响应处理混入错位的预校验 `think\Error` 分支，日志误导、暴露服务端路径且跳过课程占用判断 | 本轮修复 |
| F-02 | P0 | `xdty_booking/solver/captcha_solver.py:155-185`<br>`xdty_booking/solver/clickword.py:276-279` | `solve_clickword` 在 `secret_key=""` 时未抛 `ClickWordError`，跑完推理后静默返回 `None` | 本轮修复 |
| F-03 | P0 | `xdty_booking/solver/clickword.py:192-196, 249-256` | `wordList` 含重复字且框不足时会漏检返回残缺坐标；`len(boxes) < len(words)` 未过滤无效框并快速失败 | 本轮修复 |
| F-04 | P0 | `xdty_booking/solver/clickword.py:72-84` | 窄框单时间步 `T=1` 时 `ddddocr` 概率输出被 `np.squeeze` 压成一维数组，触发 `TypeError` 后被静默吞为 `0.0` | 本轮修复 |
| F-05 | P0 | `xdty_booking/core/booking_engine.py:125-175, 256-260` | `Captcha/get` 遇到登录失效、类型不匹配或本地模型不可用时盲目重试 3 次，且吞掉登录失效关键词导致自动续登与通知归类失效 | 本轮修复 |
| F-06 | P1 | `xdty_booking/core/booking_engine.py:555-561`<br>`xdty_booking/core/scheduler.py:390-405` | 余量监测 `snipe_booking` 与多优先级调度遇到 `captcha_unsupported` / 非满额 `not_appointable` 时未及时终止 | 本轮修复 |
| F-07 | P1 | `xdty_booking/core/booking_engine.py:165, 321-343` | `addOrder` 最后一次重试失败仍白跑一轮点选获取与校验；验证失败匹配词偏窄；`Captcha/check` 的 `data` 缺 `dict` 类型判断 | 本轮修复 |
| F-08 | P1 | `xdty_booking/solver/cv2_shim.py:27-29, 48-53`<br>`packaging/hook-cv2-mock.py:1-5` | `cv2_shim.imdecode` 的 `IMREAD_UNCHANGED` RGBA 通道序误转为 `ABGR`（应为 `BGRA`）；空 `cv2` 桩在直接调用 `ddddocr` 检测时存在顺序耦合 | 本轮修复 |
| F-09 | P1 | `main.py:298-316` | `main.py test-captcha` 未预检/恢复登录态，也未检查 `Captcha/get` 的 `status`，会话过期时误报“验证码图片为空” | 本轮修复 |
| F-10 | P1 | `xdty_booking/solver/clickword.py:187-191`<br>`xdty_booking/solver/captcha_solver.py:143-154, 177` | `wordList` 未做首尾空白清洗；`_save_image` 直接拼接远端 `wordList` 作为文件名，缺少非法字符过滤 | 本轮修复 |
| F-11 | P2 | `xdty_booking/solver/captcha_solver.py:128-137`<br>`xdty_booking/core/scheduler.py:317-328` | `common_det.onnx`（20 MB）未在定时任务预检阶段预热，推迟到 `07:00:00` 抢票窗口内冷启动加载 | 本轮优化 |
| F-12 | P2 | `xdty_booking/runtime/diagnostics.py:37-49`<br>`packaging/XMU_Gym_Booking.spec:33-39, 118-128` | 冻结包 `self-test` 未校验 `encrypt_point_json` 加密链路且检测断言可能假阳性；`spec` 未强制双模型齐全及显式声明 `ciphers` | 本轮优化 |
| F-13 | P2 | `xdty_booking/solver/clickword.py:112-127`<br>`tests/` | 字形概率兜底轮次由贪心改为微秒级最优二分匹配；补齐不依赖本地未入库抓包图的独立功能单测（含 `cv2_shim`） | 本轮优化 |

---

### 逐项详细说明与修复方案

#### F-01（P0）：清理 `addOrder` 响应中错位的预校验 `think\Error` 分支
- **位置**：`xdty_booking/core/booking_engine.py:317-339`
- **现状与影响**：
  - 在 `add_order` 返回 `status != 1` 后，第 317 行判断 `if "think\\Error" in info_msg or "/www/bdlp_h5_fitness_test" in info_msg:` 并记录警告 `"检测到服务端预校验接口内部异常，跳过预校验继续提交"`。
  - 实际此时早已完成 `chooseVerify` 并进入 `addOrder` 阶段；而且该分支没有 `continue` 或专门返回，会直接落入末尾 `else` 返回 `{"reason": "order_rejected", "info": info_msg}`——既没有继续提交，又将包含服务端目录/堆栈的原始 `info_msg` 暴露到返回结果，还跳过了紧随其后的 `elif` 课程占用判断。
- **修复建议**：
  - 移除此处误合入的“跳过预校验”日志与错位分支；若 `addOrder` 返回服务端 ThinkPHP 内部异常，无法确认服务端事务是否已落库时应脱敏提示并按异常终止本轮，避免重复提交或暴露原始异常路径；同时保证课程占用判断正常生效。

#### F-02（P0）：`CaptchaSolver.solve_clickword` 严格校验 `secret_key`
- **位置**：`xdty_booking/solver/captcha_solver.py:155-185`、`xdty_booking/solver/clickword.py:276-279`
- **现状与影响**：
  - `CaptchaSolver.solve_clickword` 文档与类型标注均约定返回加密后的 `str`，失败一律抛 `ClickWordError`。
  - 但 `solve_clickword_image` 第 276 行写了 `if secret_key:`，当调用方传入空字符串 `""`（例如 `main.py:308` 的 `str(data.get("secretKey") or "")`）时，不会触发 `encrypt_point_json` 的密钥长度校验，而是在跑完 ONNX 检测与识别后返回 `None`。
- **修复建议**：
  - 在 `CaptchaSolver.solve_clickword` 入口（调用 ONNX 模型前）即校验 `secret_key` 为非空字符串且 UTF-8 字节长度属于 `(16, 24, 32)`，否则直接抛 `ClickWordError`。
  - `solve_clickword_image` 中将 `if secret_key:` 改为 `if secret_key is not None:`（仅显式传 `None` 时表示调用方不需要加密）。

#### F-03（P0）：修复 `wordList` 重复字漏检并增加框数不足快速失败
- **位置**：`xdty_booking/solver/clickword.py:192-196, 249-256`
- **现状与影响**：
  - 第 250 行 `matched_words = {words[wi] for wi, _, _, _ in pairs}` 以**字符集合**而非**目标字下标 `wi`**判断缺失。当 `wordList` 中含重复汉字且检测框总数少于 `len(words)` 时，只要该字被匹配过一次，`missing` 即为空，函数会返回少于目标字数的 `points` 而不报错。
  - 同时，若检测出的有效文字框少于 `len(words)`，一对一匹配在数学上必败，但当前代码仍会跑完 6 个旋转角度与字形概率推理后才报错。
- **修复建议**：
  1. 转换 `raw_boxes` 后过滤退化框（要求 `right > left and bottom > top`），若 `len(boxes) < len(words)` 立即抛 `ClickWordError`；
  2. 最终配对校验改为按索引集合 `matched_indices = {wi for wi, _, _, _ in pairs}` 检查缺失项，并断言 `len(pairs) == len(words)`。

#### F-04（P0）：兼容 `ddddocr` 概率输出在 `T=1` 时降维为一维数组
- **位置**：`xdty_booking/solver/clickword.py:72-84`
- **现状与影响**：
  - `ddddocr.DdddOcr.classification(..., probability=True)` 内部使用 `np.squeeze(ort_outs_probability).tolist()`。当某个裁剪框较窄导致序列时间步 `T == 1` 时，`(1, 1, C)` 会被挤压成一维 `List[float]`。
  - 此时 `_glyph_probs` 中 `max((step[idx] for step in steps), default=0.0)` 会抛出 `TypeError: 'float' object is not subscriptable`，被 `except Exception: pass` 静默吞掉并返回 `{}`，导致字形概率兜底失效。
- **修复建议**：
  - 在 `_glyph_probs` 中若 `steps and isinstance(steps[0], (int, float))` 则归一为 `[steps]`；预先构建一次目标字在 `charset` 中的索引映射减少重复线性查找，并在异常分支记录 `logger.debug`。

#### F-05（P0）：`Captcha/get` 透传登录失效与不可重试错误，避免吞错与无效重试
- **位置**：`xdty_booking/core/booking_engine.py:125-175, 256-260`
- **现状与影响**：
  1. **登录失效被吞**：若 `Captcha/get` 返回 `status=0` 且 `info` 含 `"登录"` / `"失效"` 等提示，`_obtain_clickword_verification` 仍重试 3 次后返回 `None`，`_submit_slot` 随后把 `info` 固定覆盖为 `"文字点选验证码获取或识别失败，未提交预约"`（`reason="captcha_failed"`）。这会导致 `snipe_booking`、`web/server.py:book_gym_slot` 的自动续登恢复以及 `scheduler.py:classify_failure` 的“登录失效”通知分类全部失灵。
  2. **不可恢复错误盲目重拉挑战**：当 `getVenueConfig` 因网络抖动走默认降级、而 `Captcha/get` 实际返回非 `clickWord` 类型，或本地 `CaptchaSolver` 处于 `use_mock=True` / ONNX 模型初始化失败状态时，循环重试 3 次 `Captcha/get` 只会白发请求。
- **修复建议**：
  - 将 `_obtain_clickword_verification` 返回结构调整为 `(verification, error_result)`（或抛出带 `reason`/`info` 的专用异常）：
    - 检测到登录失效关键词时立即停止重试，保留服务端原始 `info` 以便上层触发续登自愈；
    - 检测到 `captchaType != "clickWord"` 时立即返回 `reason="captcha_unsupported"`；
    - 检测到本地模型初始化失败 / `use_mock` 时立即停止重试并返回明确提示。

#### F-06（P1）：补齐 `snipe_booking` 与 `BookingScheduler` 对新增不可恢复 `reason` 的终止条件
- **位置**：`xdty_booking/core/booking_engine.py:555-561`、`xdty_booking/core/scheduler.py:390-405`
- **现状与影响**：
  - 本分支新增了 `reason="captcha_unsupported"` 和 `reason="not_appointable"`。
  - 在 `snipe_booking` 中，第 555 行仅对 `("outcome_unknown", "booking_in_progress", "precheck_error")` 直接退出；若场馆切换验证码类型或返回非满额的不可预约（如已达当日预约上限、场馆暂停预约），余量监测会无休止轮询（默认最长 24 小时）。
  - 在 `BookingScheduler` 多优先级轮询中，同一场馆出现 `captcha_unsupported` 或非满额 `not_appointable` 时，继续尝试该场馆的备选 1、备选 2 时段同样必败。
- **修复建议**：
  - `snipe_booking` 遇到 `captcha_unsupported` 或（非 `capacity_full` 的）`not_appointable` 时立即返回并结束监测；
  - `BookingScheduler` 遇到上述场馆级不可恢复错误时同样清空 `pending` 结束本轮并发送对应通知。

#### F-07（P1）：避免 `addOrder` 末次重试白跑验证码，并完善验证失败判断
- **位置**：`xdty_booking/core/booking_engine.py:165, 321-343`
- **现状与影响**：
  - 在 `for attempt in range(retry_count):` 的**最后一次循环**（`attempt == retry_count - 1`）中，若 `addOrder` 返回验证码错误，当前逻辑仍会执行 `sleep(0.2)` -> 重新拉取点选图 -> ONNX 识别 -> `Captcha/check` -> `sleep(retry_interval_ms)`，随后循环直接结束，新换取的 `captchaVerification` 完全作废（`"频繁"` 分支在末次迭代也会白等 1 秒）。
  - 第 321 行仅判断 `"验证码" in info_msg`；AJ-Captcha 后端在票据过期或校验不通过时可能返回 `"行为验证"`、`"验证失败"`、`"验证已过期"` 等不含“码”字的文案。
  - 第 165 行 `(check_res.get("data") or {}).get("captchaVerification")` 未先检查 `isinstance(..., dict)`（ThinkPHP 异常响应有时返回非空列表或字符串）。
- **修复建议**：
  - 当 `attempt + 1 >= retry_count` 时不再重取验证码或额外 `sleep`，直接结束循环返回失败结果；
  - 将验证码重取匹配条件扩展为覆盖 `"验证码"` 或（排除 `"预校验"` 后的）`"行为验证"` / `"点选验证"` / `"验证失败"` / `"验证已过期"`；
  - 对 `check_res.get("data")` 显式做 `isinstance(check_data, dict)` 校验。

#### F-08（P1）：修正 `cv2_shim` RGBA 通道序并消除空 `cv2` 桩的调用顺序隐患
- **位置**：`xdty_booking/solver/cv2_shim.py:27-29, 48-53`、`packaging/hook-cv2-mock.py:1-5`
- **现状与影响**：
  1. `cv2_shim.imdecode` 在 `IMREAD_UNCHANGED` 分支对 `RGBA` 执行 `np.asarray(image)[:, :, ::-1]`，输出通道为 `ABGR`，与 OpenCV 标准 `BGRA`（`[2, 1, 0, 3]`）不一致；`resize` 对 4 通道图像截断了 Alpha 通道（`arr[:, :, :3]`），且 `np.ascontiguousarray` 后多余 `.copy()` 了一次。
  2. `hook-cv2-mock.py` 与 `launcher.py` 启动时注入的是空 `types.ModuleType("cv2")`，只有走过 `captcha_solver._get_cached_model()` 才会挂载 `imdecode`/`resize`；若其他入口先直接调用 `ddddocr.DdddOcr(det=True)` 会抛 `AttributeError`。
- **修复建议**：
  - 修正 `IMREAD_UNCHANGED` 为 `arr[:, :, [2, 1, 0, 3]].copy()`，并在 `resize` 中支持 4 通道图像、去掉多余拷贝；
  - 为注入的 `cv2` 桩模块定义模块级 `__getattr__`（Python 3.7+ 原生支持），仅在首次访问 `imdecode`/`resize` 等属性时才导入并挂载 `cv2_shim`，既保持 GUI 零额外启动开销，又彻底消除导入顺序耦合。

#### F-09（P1）：修复 `main.py test-captcha` 登录态预检与响应校验
- **位置**：`main.py:298-316`
- **现状与影响**：
  - `python main.py test-captcha` 未先调用 `ensure_valid_session(...)`，也未检查 `challenge.get("status") == 1`。当本地 `PHPSESSID` 过期或未配置时，服务端返回 `{"status": 0, "info": "登录信息失效"}`，程序却对空字符串做 Base64 解码并报 `"验证码图片为空"`。
- **修复建议**：
  - 先调用 `ensure_valid_session(cfg, session_mgr, client, config_path, timeout=args.timeout)`；
  - 检查 `challenge` 是否为 `status == 1` 的字典且 `data` 为字典，失败时直接打印服务端返回的 `info`；校验完成后根据 `check_res.get("status") == 1` 明确输出成功或失败（失败时返回非零退出码或 `logger.error`）。

#### F-10（P1）：清洗 `wordList` 空白与落盘图片文件名
- **位置**：`xdty_booking/solver/clickword.py:187-191`、`xdty_booking/solver/captcha_solver.py:143-154, 177`
- **现状与影响**：
  - `_classify_clean` 移除了识别文本中的所有空白字符，但 `solve_clickword_image` 未对 `words` 做 `.strip()`，若远端词条带首尾空格会导致文本匹配和 `charset` 索引双双失配。
  - `_save_image` 直接将 `result["wordList"]` 拼入本地文件名，未过滤 `/ \ : * ? " < > |` 等非法文件名或路径分隔字符。
- **修复建议**：
  - 在 `solve_clickword_image` 入口将 `words` 规范化为 `[w.strip() for w in words]` 后再校验非空；
  - 在 `_save_image` 中使用正则过滤 `label` 中的非安全字符（仅保留中英文、数字、下划线和连字符）。

#### F-11（P2）：早 7 点抢票前在预检阶段预热 `common_det.onnx` 检测模型
- **位置**：`xdty_booking/solver/captcha_solver.py:128-137`、`xdty_booking/core/scheduler.py:317-328`
- **现状与影响**：
  - `CaptchaSolver.__init__` 仅初始化了识别模型 `common_old.onnx`（约 13 MB），未加载检测模型 `common_det.onnx`（约 20 MB）。
  - 在 `schedule` 定时预约模式下，检测模型直到 `07:00:00` 选场预校验通过并拉到点选图后才首次从磁盘读取并初始化 `onnxruntime.InferenceSession`，在最关键的准点窗口引入几百毫秒至秒级的冷启动耗时。
- **修复建议**：
  - 在 `CaptchaSolver` 新增 `warmup_clickword()` 方法（非 `use_mock` 时预热 `_get_cached_detector(self.model_dir)` 与 `_get_cached_ocr(self.model_dir)`），并在 `BookingScheduler` 提前 5 分钟预检时刻调用，确保 `07:00:00` 推理全程命中内存热实例。

#### F-12（P2）：补强冻结包 `self-test` 与 PyInstaller 打包规范校验
- **位置**：`xdty_booking/runtime/diagnostics.py:37-49`、`packaging/XMU_Gym_Booking.spec:33-39, 118-128`
- **现状与影响**：
  1. `diagnostics.py` 的 `clickword_detection()` 仅判断 `isinstance(boxes, list)`，但 `ddddocr.DdddOcr.get_bbox` 内部捕获所有异常后都返回 `[]`，因此即使 `cv2_shim` 或检测推理报错，`self-test` 也会误判通过；且 `run_self_test()` 未覆盖 `encrypt_point_json()`（AES-ECB/PKCS7 加密）。
  2. `XMU_Gym_Booking.spec` 收集 `("common_det.onnx", "common_old.onnx")` 时，若只存在其中一个文件不会报错；`hidden_imports` 显式列出了 `cryptography.hazmat.primitives.*` 的其他子模块，但漏列了 `cryptography.hazmat.primitives.ciphers`（及其 `algorithms`、`modes`）。
- **修复建议**：
  - 在 `diagnostics.py` 中校验 `cv2_shim` 解码/缩放与检测模型实际检出 `len(boxes) > 0`，并新增 `encrypt_point_json` 固定测试向量校验；
  - 在 `XMU_Gym_Booking.spec` 中强制要求两个必需 `.onnx` 文件均存在否则抛 `FileNotFoundError`，并在 `hidden_imports` 补齐 `cryptography.hazmat.primitives.ciphers`、`algorithms`、`modes`。

#### F-13（P2）：字形概率兜底改为最优二分匹配，并补齐独立功能单测
- **位置**：`xdty_booking/solver/clickword.py:112-127`、`tests/test_clickword_solver.py`、`tests/test_booking_engine.py`
- **现状与影响**：
  1. 当前 0° 及旋转文本匹配快路径在实测样本上准确率已达 ~99%（保持不动）；仅在罕见未命中进入第 3 轮字形概率兜底时，`match()` 采用贪心分配，若两个剩余目标字在同一框上概率最高可能出现争抢次优解。由于规模仅约 3 字 × 5 框（排列数 $\le 60$），穷举最大总分分配耗时不足 `0.05 ms`，可无损替代贪心。
  2. `cv2_shim.py` 目前没有任何单元测试（开发机若已装 OpenCV，本地跑 `pytest` 完全不会执行 `cv2_shim`）；同时 5 个端到端单测依赖 `.gitignore` 忽略的 `captchas/clickword/live/...` 与 `request/...`，在全新克隆环境下全部跳过。
- **修复建议**：
  - 将 `match()` 的第 2 阶段（`glyph` 轮次）升级为基于排列穷举的最大得分二分匹配（框数或待配字数较大时自动回退贪心）；
  - 新增纯内存/桩模型功能单测，覆盖：`cv2_shim` 全模式与无 OpenCV 环境挂载、1D 概率输出、重复字/退化框/框不足、`secret_key` 校验、`Captcha/get` 登录失效透传、`snipe_booking` 不可恢复终止及末次重试不白跑验证码。

---

## 二、非核心代码功能项（记录备查 · 本轮不进行优化）

以下项目属于离线实验工具、依赖策略、仓库元数据、提交历史整理或文档同步范畴，**不影响本分支主程序的预约与识别功能**，按约定仅作记录：

1. **N-01 【本轮不进行优化】`tools/clickword_pointjson.py` 与生产模块 `xdty_booking/solver/clickword.py` 代码去重**
   - 说明：`tools/clickword_pointjson.py` 为离线单张/批量调试脚本，内部复制了约 250 行点选识别与加密代码（并残留旧版 `recognize` / `_collect` 及部分细节差异）。因该脚本不参与主程序运行与发布打包，本轮不作重构合并。

2. **N-02 【本轮不进行优化】`tools/fetch_captcha_87.py` 与 `tools/replay_captcha_87.py` 离线辅助脚本细节改进**
   - 说明：`replay_captcha_87.py` 回放输出 `87.png` 时未同步写出同名 `87.json`、`fetch_captcha_87.py` 循环内每次重读抓包文件并新建 `requests.Session()`，均属离线逆向分析辅助脚本问题，不影响主程序功能，本轮不进行优化。

3. **N-03 【本轮不进行优化】`requirements.txt` 中 `pycryptodome` 与 `cryptography` 加密依赖统一收敛**
   - 说明：`requirements.txt` 新增了 `pycryptodome>=3.15.0`，而 `packaging/constraints-python38.txt` 与 `packaging/build_release.py` 仅锁定 `cryptography==3.4.7`。当前 `encrypt_point_json` 已实现双后端自动回退且输出密文逐字节一致，功能正常（仅需按 `F-12` 补齐冻结包自检与 `hidden_imports`），依赖删减本轮不进行优化。

4. **N-04 【本轮不进行优化】`models/ddddocr/manifest.json` 及抓包分析文档中的本机路径脱敏**
   - 说明：`models/ddddocr/manifest.json` 与 `docs/文字点选验证码抓包分析.md:100` 记录了开发机本地路径 `D:\Anaconda3\lib\site-packages\ddddocr` 及生成时间戳，跨机器执行模型准备脚本时易产生工作区变更。属仓库卫生项，不影响运行时模型加载，本轮不进行优化。

5. **N-05 【本轮不进行优化】Git 提交 `c659c4e` 历史粒度拆分**
   - 说明：`c659c4e` 除 clickWord 切换外，同时纳入了 `docs/体育馆预约预校验故障复盘-2026-11-12.md` 及微信 Bot 相关说明/自检改动。除 `F-01` 涉及 `booking_engine.py` 实际运行逻辑需在本轮修复外，Git 提交历史拆分本轮不进行优化。

6. **N-06 【本轮不进行优化】`captchas/` 过程图片目录容量轮转与旧打包文档措辞同步**
   - 说明：`CaptchaSolver` 默认保存验证码过程图片沿用自原有设计；`docs/打包与发布部署指南.md:66`、`docs/打包与启动兼容性优化方案.md:353`、`packaging/XMU_Gym_Booking.spec:6` 顶部注释及 `packaging/build_release.py:273` 发布说明中的旧描述均属非功能性维护/文档同步项，本轮不进行优化。
