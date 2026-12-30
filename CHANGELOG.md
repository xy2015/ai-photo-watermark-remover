# Changelog

## v0.1.10 - 2026-12-30

- 安全：四个接口的 500 响应不再把内部异常细节（文件路径、库报错）
  拼进错误信息回给客户端，改为只记服务端日志、回通用错误文案；
  客户端输入错误（400）的具体提示不受影响。
- 测试：新增 500 不泄露异常细节回归测试 2 项（共 52 项）。

## v0.1.9 - 2026-12-29

- 修复：数值环境变量（`PORT`、`MAX_UPLOAD_MB`、`MAX_IMAGE_MEGAPIXELS`、
  `GUNICORN_WORKERS`、`GUNICORN_TIMEOUT`）写成非数字、负数、NaN/Inf 或
  越界值时原先在 import 阶段直接抛错、服务起不来；现回退到默认值，
  合法值照常生效。
- 测试：新增环境变量容错回归测试 2 项（共 50 项）。

## v0.1.8 - 2026-12-26

- 安全：`DEBUG` 默认改为关闭（此前默认开启）。服务默认监听 `0.0.0.0`，
  Flask debugger 可执行任意代码，未显式设置环境变量直接启动即对外暴露；
  本地开发需显式设 `DEBUG=true`。`.env.example` 与 README 同步更新。
- 测试：新增 DEBUG 默认关闭/显式开启回归测试 2 项（共 48 项）。

## v0.1.7 - 2026-12-25

- 安全：`/api/*` 响应统一加 `Cache-Control: no-store`。API 响应含用户
  上传图片与处理结果（base64），禁止浏览器与中间代理缓存，避免共享
  设备或缓存留存他人图片；静态资源不受影响。
- 测试：新增 API 禁缓存回归测试 3 项（共 46 项）。

## v0.1.6 - 2026-12-24

- 安全：所有响应统一加安全响应头 `X-Content-Type-Options: nosniff`、
  `X-Frame-Options: SAMEORIGIN`、`Referrer-Policy: strict-origin-when-cross-origin`，
  防 MIME 嗅探、第三方 iframe 点击劫持与来源 URL 泄露；API 错误与静态页同样生效。
- 测试：新增安全响应头回归测试 3 项（共 43 项）。

## v0.1.5 - 2026-12-23

- 修复：未知 `/api/*` 路径与错误请求方法原先返回 Flask 默认 HTML 404/405，
  现统一返回 JSON 错误（405 保留 `Allow` 头），与本 API 其余错误格式一致；
  前端静态资源 404 不受影响。
- 测试：新增 API 错误格式回归测试 4 项（共 40 项）。

## v0.1.4 - 2026-12-22

- 安全：新增图片像素上限（默认 40 百万像素，可用环境变量
  `MAX_IMAGE_MEGAPIXELS` 调整）。`/api/upload`、各 base64 图片接口与 mask
  在解码像素数据前先按图片头尺寸校验，压缩体积小但尺寸巨大的图片
  （解压炸弹）返回 400，不再解码后占满内存。
- 修复：`/api/detect`、`/api/process/manual`、`/api/process/background`
  收到畸形 JSON、空请求体或非 JSON Content-Type 时原先返回 Flask 默认的
  HTML 400/415，现统一返回 JSON 400，与本 API 其余错误响应格式一致。
- 测试：新增像素上限回归测试 4 项、畸形 JSON 回归测试 3 项（共 36 项）。

## v0.1.3 - 2026-12-20

- 安全：新增请求体大小上限（默认 20 MB，可用环境变量 `MAX_UPLOAD_MB` 调整），
  `/api/upload` 与各 base64 JSON 接口超限时返回 413 JSON 错误，不再把超大请求
  整份读入内存。
- 测试：新增请求体超限回归测试 3 项（共 29 项）。

## v0.1.2 - 2026-12-19

- 修复：`/api/detect`、`/api/process/manual`、`/api/process/background` 收到非法 base64、解码后非图片、非字符串图片/mask、非对象 JSON 或非整数 `edge_feather` 时原先返回 500，现统一返回 400 并给出明确错误信息；`base64_to_image` 与 mask 解码改为严格校验并抛 `ValueError`。
- 测试：新增无效输入回归测试 6 项（共 26 项）。

## v0.1.1 - 2026-12-18

- 文档：README 新增「水印识别原理与局限」一节，说明 CLAHE + Sobel 梯度 + 局部残差 + TELEA 的经典 CV 流水线、半透明水印的识别难点与调参建议（回应 issue #2）。
- 修复：LA（灰度+透明）等非 RGB 模式图片经 `/api/detect` 等接口时因通道数不符返回 500；`base64_to_image` 现在统一将图片转换为 RGB。
- 测试：新增 LA 模式图片检测的回归测试（共 20 项）。
