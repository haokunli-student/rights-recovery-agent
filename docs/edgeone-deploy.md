# EdgeOne Pages 云端版部署说明

把权益追回工作台部署到腾讯云 EdgeOne Pages（现名 EdgeOne Makers），手机打开网址就能用。
**本地版完全不受影响**：电脑上照常 `python -m rights_agent.web_server --open`，离线、隐私、本地台账都在。

## 架构一览

| 部分 | 位置 | 说明 |
|---|---|---|
| 静态前端 | 构建时从 `src/rights_agent/web/index.html` 复制到 `public/` | 与本地版同一份文件，不双份维护 |
| 云端 API | `cloud-functions/api/[[default]].py` | Python 3.10 Handler 模式，`/api/*` 全部接口，复用本地版同一套核心逻辑 |
| 依赖 | `cloud-functions/requirements.txt` | RapidOCR / Pillow / pypdf / reportlab，装不上自动降级报错不崩溃 |
| 构建配置 | 仓库根目录 `edgeone.json` | 构建命令、输出目录、函数最长 120 秒已写好，控制台不用手填 |

## 你需要亲手做的步骤（约 10 分钟）

### 1. 登录并创建项目

1. 打开 EdgeOne Pages 控制台：https://pages.edgeone.ai （或腾讯云控制台搜「边缘安全加速平台 EO」→ Makers / Pages）。
2. 用你的腾讯云账号登录（没有就先注册并实名，免费版即可）。
3. 点「创建项目」→ 选择「通过导入 Git 仓库创建」→ 授权 GitHub → 选择仓库 `haokunli-student/rights-recovery-agent`，分支 `main`。
4. 成功标志：进入项目设置页，能看到仓库名和分支。

### 2. 确认构建配置（一般自动读取 edgeone.json）

在「项目设置 → 构建部署配置」里核对，没自动填的就手填：

| 字段 | 填什么 |
|---|---|
| 框架预设 | 无 / Other（不要选 Next.js 等框架） |
| 根目录 | `./` |
| 构建命令 | 留空或与 `edgeone.json` 的 `buildCommand` 一致（平台优先读 edgeone.json） |
| 输出目录 | `public` |
| 安装命令 | 留空（Python 依赖由平台按 `cloud-functions/requirements.txt` 自动安装） |

### 3. 设置访问密码（重要，别跳过）

不设密码 = 任何人拿到网址都能用你的解析服务、上传文件消耗你的额度。

1. 「项目设置 → 环境变量」→ 新增变量：
   - 名称：`ACCESS_PASSWORD`
   - 值：你自己定一个强密码（只填在腾讯云控制台，不要写进代码、不要发聊天里）
2. 保存。之后所有 `/api` 请求都要带这个密码；手机第一次打开页面会弹框让你输入，输入正确后本次浏览会话内不用再输。
3. 改密码后需要重新部署一次才生效（部署列表里点「重新部署」）。

### 4. 部署

1. 点「部署」，等构建完成（首次装 OCR 依赖可能要几分钟）。
2. 成功标志：部署状态「成功」，控制台给出一个访问域名（形如 `xxx.edgeone.run` 或 `xxx.pages...` 的平台域名）。
3. 构建失败先看构建日志：最常见是代码包超限（免费版含依赖上限 128 MB，RapidOCR 较大）。超限就把 `cloud-functions/requirements.txt` 里 `rapidocr-onnxruntime` 和 `onnxruntime` 相关两行删掉再推一次——截图 OCR 会不可用（页面会明确报错），但 txt/PDF/JSON 解析、索赔函、台账都照常。

### 5. 手机验证

1. 手机浏览器打开部署域名 → 应看到「权益追回工作台」，右上角显示「云端运行」（不是「本地离线运行」）。
2. 若设了密码：页面加载时会弹密码框，输入后能正常刷出台账（空台账也算成功）。
3. 点「一键生成中国境内 6 场景索赔包」→ 应生成台账和索赔函，总额 ¥1530.60。
4. 传一张订单截图测试 OCR（首次可能慢，冷启动 + OCR 模型加载，几秒到几十秒都正常；超过 120 秒会超时）。
5. 直接访问 `你的域名/api/health`：设了密码时应返回 401 未授权 JSON（这是对的）；没设密码时返回 `{"status":"ok","runtime":"edgeone-cloud",...}`。

## 必须知道的限制

- **台账不保证持久**：EdgeOne Python 云函数不支持 KV 和持久磁盘（官方文档明示），云端台账存在临时文件系统里，冷启动/实例回收后可能清空。重要案件进度以本地版台账为准；云端台账当临时用。
- **隐私**：云端版上传的截图/PDF 会发送到腾讯云服务器处理，不再是「文件不出本地」。页面文案已自动切换为云端表述。别上传与维权无关的敏感文件。
- **请求体上限 6 MB**（平台限制）：单次上传文件总大小（base64 后）别超约 4.5 MB，大批量/大 PDF 回本地版处理。
- **函数最长 120 秒**（免费版上限，已在 edgeone.json 配满）：批量 OCR 可能超时，拆小批传。
- **冷启动**：闲置后第一次请求慢几秒属正常。
- **自定义域名**：用平台默认域名免备案；绑自己的域名且走中国大陆节点通常需要 ICP 备案，按控制台提示办。

## 本地调试云端版（可选，Windows PowerShell）

```powershell
npm install -g edgeone
cd "C:\Users\Haokun LI\Projects\rights-recovery-agent"
edgeone makers dev
```

成功标志：终端打印本地地址（默认 http://localhost:8088 ），浏览器打开能看到工作台且接口可用。
（本地调试需要本机装有 Python；`edgeone pages dev` 是旧命令名，等价。）

## 回滚 / 下线

云端版是纯新增文件。不要了就在 EdgeOne 控制台删项目即可；仓库里的 `cloud-functions/`、`edgeone.json` 留着不影响本地版任何功能。
