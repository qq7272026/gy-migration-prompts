# 光影工坊 2.0 · 人物迁移工作台局域网 API 与 DeepSeek Harness 接入说明

## 1. 隔离启动与回滚说明

开发/测试环境使用独立端口和隔离工程目录，绝不覆盖生产 `studio/`：

```powershell
cd <GUANGYING_DEV_DIR>
$env:PYTHONPATH = (Resolve-Path ..\studio\runtime).Path
$env:GY_PROJECTS = (Resolve-Path .\projects\dev_migration).Path
$env:COMFY_URL = "http://<COMFYUI_HOST>:8188"   # 离线模拟测试时可设为 http://127.0.0.1:1
$env:GY_LOCAL_ONLY = "0"                     # 仅本机测试时设为 1；局域网联调设为 0（仍仅放行私网 IP）
$env:GY_PORT = "8773"
python -X utf8 studio\desk.py
```

- 光影工坊 2.0 首页：`http://<主机IP>:8773/`
- 经典版入口（完整保留）：`http://<主机IP>:8773/classic`
- **人物迁移工作台独立页面**：`http://<主机IP>:8773/migration`
- **回滚方法**：直接停止 8773 测试进程即可；生产目录 `<GUANGYING_PROD_DIR>` 与 8766 服务全程未修改。

## 2. 局域网鉴权与权限边界

1. 在人物迁移工作台顶栏点击「Harness 局域网接口」→「生成新凭证」，获得一次性项目级凭证（`gym_...`）。
2. 所有 Harness 请求必须通过 HTTP 请求头传递凭证：
   ```http
   Authorization: Bearer gym_xxxxxxxxxxxxxxxxxxxxxxxxxxxx
   ```
3. **安全硬约束**：
   - 凭证严禁放进 URL Query（`?token=` 将直接返回 `400`），不写入日志、项目 JSON 或导出文件。
   - 仅限私网 IP / 本机访问，无需公网暴露。
   - 项目级隔离：凭证只能访问其绑定的单个项目，跨项目返回 `401`。
   - 最小权限：默认仅授予 `read_media`、`write_prompts`；**不含 GPU 提交权**，Harness 调用 `/submit`、`/compose`、`/tokens`、`/delete` 一律返回 `403`。
   - 随时可在工作台一键撤销凭证。

## 3. DeepSeek Harness 双向接口契约

### 3.1 枚举获授权项目
- `GET /api/migration/projects`
- 返回当前凭证获授权的项目摘要列表。

### 3.2 获取分镜与素材清单
- `GET /api/migration/projects/{id}/segments`
- 可选查询参数：`only_pending=1`、`offset=0`、`limit=50`
- 返回每段的稳定 `segment_id`、序号、`start_ms`、`end_ms`、`frame_count`、可由客户端按服务地址直接访问的 `video_url`、`keyframes_url`、按槽位排序的 `refs[]`（含 `<Picture 1>`..`<Picture 6>` 与原始字节 `url`）、替换模式与映射、`aspect_ratio`、当前 `prompt` 及来源、`input_revision`、`prompt_revision`、`prompt_locked`。

### 3.3 下载媒体原始字节
- 分段视频（支持 `Range: bytes=...` HTTP 206）：
  `GET /api/migration/projects/{id}/media/segments/{seg_id}`
- 参考图原始字节（非缩略图）：
  `GET /api/migration/projects/{id}/media/refs/{ref_id}`
- 关键帧（供不支持直接解码视频的模型）：
  `GET /api/migration/projects/{id}/segments/{seg_id}/keyframes?count=6`

### 3.4 批量/分批/乱序写回提示词草稿
- `POST /api/migration/projects/{id}/prompts/batch`
- 请求示例：
  ```json
  {
    "request_id": "run-42-batch-01",
    "items": [
      {
        "segment_id": "seg_002",
        "input_revision": 7,
        "prompt_revision": 0,
        "prompt": "这里传该段完整的 H3 提示词"
      }
    ]
  }
  ```
- 校验规则：
  - `request_id` 幂等：重复提交返回首次结果（`idempotent_replay: true`）。
  - 双版本锁：`input_revision` 或 `prompt_revision` 不一致返回 `status: "conflict"` 及当前版本号。
  - 人工编辑锁：用户手工编辑过的段默认 `prompt_locked: true`，Harness 迟到回复被拒收（`reason: "manual_locked"`）。
  - 待确认回传：若目标人物未出场或身份存疑，可传 `"needs_confirm": true, "confirm_reason": "..."`。
  - 写回仅更新草稿，绝不自动触发 GPU 提交；工作台页面自动轮询无感显示，不打断用户正在输入的文本框。

## 4. Python 客户端快速测试

```powershell
python -X utf8 harness/client.py --server http://192.168.1.100:8773 --token gym_xxx list-projects
python -X utf8 harness/client.py --server http://192.168.1.100:8773 --token gym_xxx --project mig_xxxxxxxxxx list-segments --only-pending
python -X utf8 harness/client.py --server http://192.168.1.100:8773 --token gym_xxx --project mig_xxxxxxxxxx download --out .\harness_work --keyframes 6
python -X utf8 harness/client.py --server http://192.168.1.100:8773 --token gym_xxx --project mig_xxxxxxxxxx write-batch --file .\prompts.json --request-id run-01
```
