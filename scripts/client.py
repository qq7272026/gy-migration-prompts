"""Standalone LAN Python client for DeepSeek Harness <-> Guangying 2.0 Migration Workbench.

Zero third-party dependencies (standard library only). Explicitly bypasses local HTTP proxies
so LAN calls to e.g. http://192.168.1.100:8773 work out of the box.

Usage examples:
  python harness/client.py --server http://192.168.1.100:8773 --token gym_xxx list-projects
  python harness/client.py --server http://192.168.1.100:8773 --token gym_xxx --project mig_xxxx list-segments --only-pending
  python harness/client.py --server http://192.168.1.100:8773 --token gym_xxx --project mig_xxxx download --out ./dl_work --keyframes 6
  python harness/client.py --server http://192.168.1.100:8773 --token gym_xxx --project mig_xxxx write-batch --file prompts.json --request-id run-42-batch-01
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any


class HarnessMigrationClient:
    """Reusable Python client for DeepSeek Harness integration."""

    def __init__(self, server_url: str, token: str, timeout: int = 30) -> None:
        self.server_url = server_url.rstrip("/")
        self.token = token.strip()
        if not self.token:
            raise ValueError("必须提供项目级 Harness Bearer Token")
        self.timeout = int(timeout)
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {"Authorization": f"Bearer {self.token}"}
        if extra:
            h.update(extra)
        return h

    def _request(self, method: str, url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        full_url = url if url.startswith(("http://", "https://")) else (self.server_url + "/" + url.lstrip("/"))
        req = urllib.request.Request(full_url, data=data, method=method, headers=self._headers(headers))
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()
            raise RuntimeError(f"HTTP {exc.code} {full_url}: {body.decode('utf-8', errors='replace')[:500]}") from exc

    def list_projects(self) -> dict[str, Any]:
        _, _, raw = self._request("GET", "/api/migration/projects")
        return json.loads(raw.decode("utf-8"))

    def list_segments(self, project_id: str, *, only_pending: bool = False, offset: int = 0, limit: int = 0) -> dict[str, Any]:
        q: dict[str, Any] = {}
        if only_pending:
            q["only_pending"] = "1"
        if offset > 0:
            q["offset"] = offset
        if limit > 0:
            q["limit"] = limit
        ep = f"/api/migration/projects/{urllib.parse.quote(project_id)}/segments"
        if q:
            ep += "?" + urllib.parse.urlencode(q)
        _, _, raw = self._request("GET", ep)
        return json.loads(raw.decode("utf-8"))

    @staticmethod
    def _detect_image_ext(raw: bytes, headers: dict[str, str]) -> str:
        # 1. Magic bytes first (most reliable)
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return ".png"
        if raw.startswith(b"\xff\xd8\xff"):
            return ".jpg"
        if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            return ".webp"
        # 2. Fallback to Content-Type header
        ctype = ""
        for k, v in headers.items():
            if k.lower() == "content-type":
                ctype = v.split(";", 1)[0].strip().lower()
                break
        if ctype == "image/png":
            return ".png"
        if ctype in ("image/jpeg", "image/jpg"):
            return ".jpg"
        if ctype == "image/webp":
            return ".webp"
        return ".png"

    def download_url(self, url: str, dest: Path, *, byte_range: tuple[int, int] | None = None) -> Path:
        headers = {}
        if byte_range is not None:
            headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
        _, _, raw = self._request("GET", url, headers=headers)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        return dest

    def download_image(self, url: str, dest_without_ext: Path) -> Path:
        _, resp_headers, raw = self._request("GET", url)
        ext = self._detect_image_ext(raw, resp_headers)
        dest = dest_without_ext.with_suffix(ext)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        return dest

    def fetch_keyframes(self, project_id: str, segment_id: str, count: int = 6) -> dict[str, Any]:
        ep = f"/api/migration/projects/{urllib.parse.quote(project_id)}/segments/{urllib.parse.quote(segment_id)}/keyframes?count={int(count)}"
        _, _, raw = self._request("GET", ep)
        return json.loads(raw.decode("utf-8"))

    def write_prompts_batch(
        self,
        project_id: str,
        items: list[dict[str, Any]],
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        payload = {
            "request_id": request_id or f"harness-{uuid.uuid4().hex[:12]}",
            "items": items,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        _, _, raw = self._request(
            "POST",
            f"/api/migration/projects/{urllib.parse.quote(project_id)}/prompts/batch",
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        return json.loads(raw.decode("utf-8"))

    def download_project_bundle(self, project_id: str, out_dir: Path, *, only_pending: bool = False, keyframes: int = 0) -> dict[str, Any]:
        """Download segment videos, original-byte reference images (with real .png/.jpg/.webp ext),
        and optional keyframes for analysis."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        manifest = self.list_segments(project_id, only_pending=only_pending)
        downloaded_refs: dict[str, str] = {}

        for seg in manifest.get("segments") or []:
            seg_id = seg["segment_id"]
            seg_file = out_dir / "segments" / f"{seg_id}.mp4"
            self.download_url(seg["video_url"], seg_file)
            seg["local_video"] = str(seg_file)

            for ref in seg.get("refs") or []:
                rid = ref["ref_id"]
                if rid not in downloaded_refs:
                    saved_ref = self.download_image(ref["url"], out_dir / "refs" / f"slot{ref['slot']}_{rid}")
                    downloaded_refs[rid] = str(saved_ref)
                ref["local_image"] = downloaded_refs[rid]

            if keyframes > 0:
                seg_fc = int(seg.get("frame_count") or keyframes)
                req_kf = max(1, min(int(keyframes), seg_fc))
                try:
                    kf_res = self.fetch_keyframes(project_id, seg_id, count=req_kf)
                except RuntimeError:
                    # Fallback for ultra-short segments on older server versions
                    if req_kf > 1:
                        kf_res = self.fetch_keyframes(project_id, seg_id, count=1)
                    else:
                        raise
                local_kfs = []
                for kf in kf_res.get("keyframes") or []:
                    kf_path = out_dir / "keyframes" / seg_id / kf["file"]
                    self.download_url(kf["url"], kf_path)
                    local_kfs.append({"time_sec": kf["time_sec"], "local_path": str(kf_path)})
                seg["local_keyframes"] = local_kfs

        (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return manifest


def _config_path() -> Path:
    return Path(__file__).resolve().parent / "config.json"


def _load_saved_server() -> str:
    env_srv = (os.getenv("GY_MIGRATION_SERVER") or "").strip()
    if env_srv:
        return env_srv
    cfg = _config_path()
    if cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            return str(data.get("server") or "").strip()
        except Exception:
            pass
    return ""


def _save_server(server_url: str) -> Path:
    cfg = _config_path()
    cfg.write_text(json.dumps({"server": server_url.rstrip("/")}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="光影工坊 2.0 人物迁移工作台 DeepSeek Harness 客户端")
    parser.add_argument("--server", default="", help="工作台地址（省略时自动读取 GY_MIGRATION_SERVER 或本地 config.json）")
    parser.add_argument("--token", default="", help="项目级 Harness Bearer 凭证（不放进 URL）")
    parser.add_argument("--project", default="", help="迁移项目 ID（省略时若凭证仅授权 1 个项目则自动识别）")

    sub = parser.add_subparsers(dest="cmd", required=True)
    p_setup = sub.add_parser("setup", help="首次安装后保存默认工作台局域网地址到本地 config.json")
    p_setup.add_argument("--server", dest="setup_server", required=True, help="例如 http://192.168.1.100:8773")

    sub.add_parser("list-projects", help="列出获授权的项目")

    p_ls = sub.add_parser("list-segments", help="列出项目分镜清单")
    p_ls.add_argument("--only-pending", action="store_true", help="仅获取待写提示词的分镜")
    p_ls.add_argument("--offset", type=int, default=0)
    p_ls.add_argument("--limit", type=int, default=0)

    p_dl = sub.add_parser("download", help="下载分段视频与原始参考图到本地工作区")
    p_dl.add_argument("--out", required=True, help="本地保存目录")
    p_dl.add_argument("--only-pending", action="store_true")
    p_dl.add_argument("--keyframes", type=int, default=0, help="若模型无法直接解码视频，抽取的关键帧数量")

    p_wr = sub.add_parser("write-batch", help="批量写回提示词草稿")
    p_wr.add_argument("--file", required=True, help="包含 items 数组的 JSON 文件路径")
    p_wr.add_argument("--request-id", default="", help="幂等请求 ID")

    args = parser.parse_args(argv)
    if args.cmd == "setup":
        saved = _save_server(args.setup_server)
        print(json.dumps({"ok": True, "server": args.setup_server.rstrip("/"), "config": str(saved)}, ensure_ascii=False))
        return 0

    server = (args.server or _load_saved_server()).strip()
    if not server:
        parser.error("未指定工作台地址：请传 --server，或先运行 setup --server <地址> 保存到本地 config.json")
    if not args.token:
        parser.error("必须提供 --token（在工作台顶栏「Harness 局域网接口」生成）")

    client = HarnessMigrationClient(server, args.token)

    if args.cmd == "list-projects":
        print(json.dumps(client.list_projects(), ensure_ascii=False, indent=2))
        return 0

    project_id = args.project.strip()
    if not project_id:
        # Auto-discover single authorized project from token
        projs = client.list_projects().get("projects") or []
        if len(projs) == 1:
            project_id = projs[0]["id"]
        else:
            parser.error("此命令需要 --project 参数（或使用仅授权单个项目的凭证自动识别）")

    if args.cmd == "list-segments":
        res = client.list_segments(project_id, only_pending=args.only_pending, offset=args.offset, limit=args.limit)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "download":
        res = client.download_project_bundle(project_id, Path(args.out), only_pending=args.only_pending, keyframes=args.keyframes)
        print(json.dumps({"ok": True, "project_id": project_id, "segment_count": len(res.get("segments") or []), "out": args.out}, ensure_ascii=False))
        return 0

    if args.cmd == "write-batch":
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
        items = raw["items"] if isinstance(raw, dict) and "items" in raw else raw
        rid = args.request_id or (raw.get("request_id") if isinstance(raw, dict) else "") or None
        res = client.write_prompts_batch(project_id, items, request_id=rid)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
