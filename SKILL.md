---
name: gy-migration-prompts
description: 连接光影工坊 2.0 人物迁移工作台（C002）的局域网双向 API，拉取 10 秒分镜视频与 1–6 张参考图原图，自主看图判断单人普通照/三视图/多视角/背景图，逐段分析镜头变化与人物映射并按 H3 Ref2VA 规范批量写回中文提示词草稿。当用户给出光影工坊人物迁移地址、项目 ID 和 Bearer Token 并要求写提示词时触发。
---

# 光影工坊 2.0 · 人物迁移提示词技能（DeepSeek Harness）

本技能仅负责**读取工作台分镜素材 → 看图看片分析 → 写回逐段 H3 中文提示词草稿**。不提交 ComfyUI GPU 任务、不直接合成视频（由用户在工作台检查后一键提交 C002）。

## 一、首次配置与调用前提（无需主机磁盘路径）

本技能全程通过**局域网 HTTP API** 与光影工坊 2.0 通信，**不需要访问或知道主机的本地磁盘路径**。

1. **首次使用保存工作台地址**（写到本机 `scripts/config.json`，不提交进仓库）：
   - 若用户未提供地址且 `scripts/config.json` 不存在，先向用户询问光影工坊工作台的局域网地址（例如 `http://192.168.1.100:8773`），然后保存：
     ```bash
     python -X utf8 "S/scripts/client.py" setup --server "<SERVER>"
     ```
2. **每次任务只需项目级 Token**（在工作台顶栏「Harness 局域网接口」生成）：
   - `--token`：项目级 Bearer 凭证（`gym_...`，严禁放入 URL 或写入日志）
   - `--server`：已运行过 `setup` 或设置了环境变量 `GY_MIGRATION_SERVER` 时可省略
   - `--project`：省略时自动通过 `list-projects` 识别该凭证获授权的唯一项目 ID

## 二、标准执行流程

把下文 `S` 替换为本技能目录，`W` 替换为当前机器上的独立临时工作目录。

### 第 1 步 · 拉取待写分镜与原始素材
```bash
# 查看项目待写分镜（已 setup 后可省略 --server；单项目凭证可省略 --project）
python -X utf8 "S/scripts/client.py" --token "<TOKEN>" list-segments --only-pending

# 下载分段视频和原始参考图（若当前模型不支持直接解码视频，请加 --keyframes 6 抽取关键帧）
python -X utf8 "S/scripts/client.py" --token "<TOKEN>" download --out "W" --only-pending --keyframes 6
```

### 第 2 步 · 实看参考图并自主判定图型（禁止猜图）
逐张查看 `W/refs/` 中的参考图原图（按 `slot` 顺序对应 `<Picture 1>` .. `<Picture N>`）：
- **严禁用文件名或列数代替看图**。
- **不要把单人普通照写成三视图！** 当 `kind == "auto"` 或未显式指定时，按画面实际构图自主判定：
  - **单人普通照（`single`）**：单一视角（正面半身、全身侧身等）→ 写 `<Picture N> 是单人{实际可见视角与景别}参考图，只作角色外观参考——{5~11 项外观锚点}`，绝不出现“三视图/并排/多视角”，不虚构背面/侧面/特写。
  - **单人三视图（`three`）**：同一角色正/侧/背三个视角并排 → 写 `<Picture N> 是同一个角色的三视图角色卡（{实际可见视角}），只作角色外观参考——{5~11 项外观锚点}`。
  - **同人多视角（`multi`）**：双视角、四视图或其他同人多角度排版 → 按实际可见视角写。
  - **多人合照（`group_photo`）**：未明确指定取谁时不要猜，回传 `needs_confirm: true`。
  - **背景参考图（`scene`）**：仅当 `replace_mode` 为 `background` 或 `both` 时按场景锚点（5~8 项）写。

### 第 3 步 · 逐段看片分析并按规范成稿
详细骨架与避坑清单见 `references/prompt_template.md`。核心硬规则：
1. **逐段独立分析**每段内的镜头切点、人物出入画、遮挡与朝向；严禁把通用模板复制到每段。
2. **按演员衣着/出场认人**，跨镜交叉走位不能按画面左右映射。
3. **外观锚点 5~11 项、场景锚点 5~8 项**，每项只给「名词 + 主色/材质」；不写源片显著体征（耳机/工牌/猫耳/兔耳/角等）；不复述分辨率/帧率/时长/画质风格；不写否定句或负面词表。
4. **空镜或目标未出场**：保留原背景且本段无目标人物时，不硬编人物，回传 `"prompt": ""`, `"needs_confirm": true`, `"confirm_reason": "本段未出现目标替换人物，建议勾选沿用原段"`。
5. 保留原背景时补 `场景沿用参考视频原背景`；有声原片收尾写 `音频整轨 1:1 保留`。

### 第 4 步 · 分批写回工作台草稿
将写好的条目保存为 `W/prompts_batch.json`（携带从 `manifest.json` 读到的 `input_revision` 与 `prompt_revision`），执行回写：
```bash
python -X utf8 "S/scripts/client.py" --server "<SERVER>" --token "<TOKEN>" --project "<PROJECT_ID>" write-batch --file "W/prompts_batch.json" --request-id "dsh-run-01"
```
- 重复执行同一个 `request_id` 幂等安全。
- 若某条返回 `conflict`：
  - `manual_locked`：用户已手工编辑锁定，尊重人工修改，不要覆盖。
  - `input_revision_mismatch`：用户修改了参考图或映射，重新执行第 1 步拉取最新素材与版本号后再写。
- 完成后向用户汇报：已写回段数、待确认段（如有）及跳过/冲突项，请用户在工作台检查后一键排队生成。

## 三、参考资料
- 提示词完整骨架与避坑清单：`references/prompt_template.md`
- 局域网 API 契约与权限说明：`references/API.md`
