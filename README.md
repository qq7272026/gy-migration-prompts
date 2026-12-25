# gy-migration-prompts

光影工坊 2.0「人物迁移工作台（C002）」专用的 DeepSeek Harness 提示词技能。

## 功能特点

- 通过局域网双向 API 拉取光影工坊 2.0 的 10 秒分镜视频与 1–6 张参考图原图（支持 HTTP Range 与关键帧抽样）。
- **自主看图判断参考图构图**：自动区分单人普通照、单人三视图角色卡、同人多视角图、多人合照与背景图，绝不把普通单人照误写成三视图。
- 严格遵循 H3 Ref2VA 人物替换规范，逐段分析镜头变化与人物出入画，按 `<Picture 1>`..`<Picture 6>` 槽位顺序批量写回中文提示词草稿。
- 支持双版本锁（`input_revision` / `prompt_revision`）、幂等重试（`request_id`）、人工编辑锁定保护；凭证默认不含 GPU 提交权。

## 安装方式（DeepSeek Harness）

直接对 DeepSeek Harness 说：

> 请从 `https://github.com/qq7272026/gy-migration-prompts`（或 Gitee 镜像 `https://gitee.com/huoquans/gy-migration-prompts`）安装 `gy-migration-prompts` 技能。

或手动克隆到你的技能目录：

```bash
git clone https://github.com/qq7272026/gy-migration-prompts.git
```

## 使用方式

在光影工坊 2.0 人物迁移工作台点击「Harness 局域网接口」生成一次性项目级凭证后，发给 DeepSeek Harness：

> 使用 `gy-migration-prompts` 技能帮我写人物迁移提示词：
> - 服务地址：`http://<工作台局域网IP>:8773`
> - 项目 ID：`mig_xxxxxxxxxx`
> - Token：`gym_xxxxxxxxxxxx`
