# Windows exe 版使用说明（给不懂代码的人分享）

## 拿到 zip 后怎么用

1. 把 `RightsRecovery-Windows.zip` 解压到任意文件夹（建议桌面或 D 盘，不要解压到 `C:\Program Files`）。
2. 打开解压出的 `RightsRecovery` 文件夹，双击 **`RightsRecovery.exe`**。
3. 会弹出一个黑色控制台窗口，显示「权益追回工作台已启动」和打开地址；默认浏览器会自动打开工作台页面。
4. 正常使用：上传订单截图/发票解析、生成索赔包、看台账，和本地版功能完全一致，截图 OCR 在本机运行、文件不出电脑。
5. 用完后**关闭黑色控制台窗口**即退出程序（浏览器页面关不关都行）。

注意事项：

- 黑色窗口使用期间不要关，关了页面就打不开了；地址一般是 `http://127.0.0.1:8765`，端口被占用时程序会自动换一个，以窗口里显示的为准。
- 文件夹里的 `_internal` 是程序组件，**不要删、不要只把 exe 单独拷走**，要移动就整个 `RightsRecovery` 文件夹一起移动。
- 台账（理赔进度）保存在 exe 同目录的 `data\claims_tracker.db`，备份/换电脑时把这个文件一起带走即可；如果程序放在不可写的目录，台账会自动改存到「文档\RightsRecovery\claims_tracker.db」。

## 杀毒软件误报

exe 没有购买代码签名证书，Windows SmartScreen 或杀毒软件可能提示「未知发布者」：

- SmartScreen 蓝色弹窗：点「更多信息」→「仍要运行」。
- 杀毒软件拦截/隔离：把 `RightsRecovery` 文件夹加入信任/白名单后重新解压。
- 本程序只在本机 `127.0.0.1` 开服务，不联网上传文件；介意的话可以断网使用，功能不受影响。

## 体积

zip 预估 **250–450 MB**（RapidOCR + onnxruntime + opencv 占大头），解压后约 500–700 MB。发微信/QQ 可能超限，建议用网盘链接或 U 盘分享。

## 维护者：如何发新版

打包在 GitHub Actions 的 Windows 机器上完成（`.github/workflows/build-exe.yml`），本地不需要 Windows：

- **手动触发**：仓库 Actions 页 → 「Build Windows EXE」→ Run workflow。完成后在该次运行页面底部 Artifacts 下载 `RightsRecovery-Windows.zip`。
- **打 tag 发版**：推送 `v*` 标签（如 `v0.8.3`）会自动构建，并把 zip 附到对应 GitHub Release，分享 Release 链接即可。
- 构建后 CI 会自动冒烟测试：启动 exe、检查 `/api/health`（含 OCR 可用）和一键演示接口，失败则整个 job 标红、不产出包。

本地手动打包（Windows 上）：

```powershell
pip install ".[ocr,pdf,pdf-cjk]" pyinstaller
python packaging/build_exe.py
```

产物在 `dist\RightsRecovery-Windows.zip`。

## 设计取舍

- **onedir + zip，不用 onefile**：onefile 每次双击都要把几百 MB 解压到临时目录，启动慢且杀毒误报率明显更高；onedir 解压一次、秒开。
- **exe 用英文名 `RightsRecovery.exe`**：中文 exe/文件夹名在部分 Windows 代码页和解压工具下会乱码甚至打不开；界面本身是中文。
- **保留控制台窗口**：让用户明确知道程序在运行、地址在哪、关窗口即退出，避免后台进程残留。
