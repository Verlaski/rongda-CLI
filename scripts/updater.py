"""In-place upgrades of installed Rongda Agent releases. No Git or account required."""
from contextlib import contextmanager
import hashlib
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZipFile, BadZipFile

import httpx

REPO = "Verlaski/rongda-agent"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
MODULE_DIR = Path(__file__).resolve().parent
DEV_ROOT = MODULE_DIR if MODULE_DIR.name != "scripts" else None
ROOT = DEV_ROOT or MODULE_DIR.parent
VERSION = "1.5.10"


def version(text):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", text):
        raise ValueError("版本格式异常")
    return tuple(map(int, text.split(".")))


def installed(root):
    manifest=(root/"distribution" if root==DEV_ROOT else root)/"SKILL.md"
    doc=manifest.read_text(encoding="utf-8-sig")
    header = doc.split("---", 2)[1] if doc.startswith("---") else ""
    found = re.search(r'''(?m)^\s*version:\s*["']?([0-9.]+)["']?\s*$''', header)
    if not found or "name: rongda-cli" not in header.splitlines():
        raise ValueError("无法识别当前安装的技能版本")
    return found[1]


@contextmanager
def exclusive(root):
    # An OS file lock is released even if the updating process terminates.
    with (root/".update.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_NB | fcntl.LOCK_EX)
        except OSError as exc:
            raise RuntimeError("此安装已有更新任务或无法锁定") from exc
        yield


def unpack(data, digest, stage, latest):
    if "sha256:"+hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("安装包 SHA-256 不匹配，已停止更新")
    names=set()
    with ZipFile(io.BytesIO(data)) as z:
        for item in z.infolist():
            name=item.filename
            if name in ("install.py","install.sh","install.ps1"):
                continue
            if name not in ("SKILL.md","requirements.txt") and not re.fullmatch(
                    r"scripts/[a-zA-Z0-9_-]+\.(py|html)",name):
                raise ValueError("安装包路径异常")
            if name.casefold() in names or (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("安装包存在重复路径或链接")
            names.add(name.casefold())
            path=stage/name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(z.read(item))
    if not {"skill.md","requirements.txt","scripts/server.py","scripts/panel.html",
            "scripts/updater.py","scripts/rongda.py"} <= names or installed(stage)!=latest:
        raise ValueError("安装包不完整或版本不匹配")


def _self_check(py, scripts, label, *args):
    seconds = int(os.environ.get("RONGDA_CHECK_TIMEOUT", "30"))
    if seconds < 0:
        raise ValueError("RONGDA_CHECK_TIMEOUT 需为非负整数，0 表示不限时")
    # MCP owns stdin. On Windows, even initializing Python on a duplicated
    # pipe can wait for the next message. Keep child output off JSON-RPC too.
    try:
        with tempfile.TemporaryFile() as output:
            subprocess.run([str(py), "-B", "-X", "utf8", *args], cwd=scripts,
                           stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                           check=True, timeout=seconds or None)
            output.seek(0)
            return output.read()
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{label}自检超过 {seconds} 秒，已停止本次更新。") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"{label}自检失败，已停止本次更新。") from exc


def validate(stage, py):
    scripts=stage/"scripts"
    for file in scripts.glob("*.py"):
        compile(file.read_bytes(),str(file),"exec")
    result=_self_check(py, scripts, "CLI", "rongda.py", "doctor")
    if not json.loads(result)["ready"]:
        raise RuntimeError("新版 CLI 环境自检未通过")
    _self_check(py, scripts, "MCP", "-c", "import server; assert server.app and server.html()")


def deploy(root, stage, py):
    """Only replace managed files. Keep the previous set on disk for recovery."""
    if (root/"scripts").is_symlink() or (root/"scripts").resolve().parent != root:
        raise ValueError("安装目录含重定向，请改用安装器")
    if (root/"requirements.txt").read_bytes()!= (stage/"requirements.txt").read_bytes():
        subprocess.run([str(py),"-m","pip","install","--disable-pip-version-check","--no-input",
                        "-r",str(stage/"requirements.txt")],stdin=subprocess.DEVNULL,capture_output=True,check=True)
    validate(stage,py)
    backup=Path(tempfile.mkdtemp(prefix=".rongda-previous-",dir=root))
    changed=[]
    try:
        # Replace each file atomically, marking the new version last.
        for source in [*sorted((stage/"scripts").iterdir()),stage/"requirements.txt",stage/"SKILL.md"]:
            rel=source.relative_to(stage)
            dest=root/rel
            if dest.is_symlink():
                raise ValueError("更新目标不可为链接")
            old=backup/(str(rel)+".previous")
            if dest.exists():
                old.parent.mkdir(exist_ok=True)
                old.write_bytes(dest.read_bytes())
            source.replace(dest)
            changed.append(rel)
        validate(root,py)
    except Exception:
        for rel in reversed(changed):
            old=backup/(str(rel)+".previous")
            if old.exists():
                old.replace(root/rel)
            else:
                (root/rel).unlink(missing_ok=True)
        raise
    return str(backup)


def record_install(root, source, release_version):
    """Keep local facts only. A backup directory alone does not identify a source."""
    receipt = dict(version=release_version, source=source,
                   installed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    with tempfile.NamedTemporaryFile("w", dir=root, encoding="utf8", delete=False) as f:
        json.dump(receipt, f)
    Path(f.name).replace(root/".rongda-install.json")
    return receipt


def provenance(root, here):
    if root == DEV_ROOT:
        return {"source":"development"}
    try:
        data=json.loads((root/".rongda-install.json").read_text(encoding="utf8"))
        if data["version"]==here and data["source"] in ("github_release","installer"):
            datetime.fromisoformat(data["installed_at"])
            return {k:data[k] for k in ("source","installed_at")}
    except (OSError,KeyError,ValueError,TypeError):
        pass
    return {"source":"unknown"}


def update(apply=False, *, runtime="CLI"):
    # VERSION is captured when the process starts. The installation can change
    # underneath a long-running MCP server, even before its first update check.
    result = _update(apply)
    disk = result.get("current")
    latest = result.get("latest")
    stale = disk is not None and disk != VERSION
    result.update(installed_version=disk, running_version=VERSION, runtime=runtime,
                  latest_version=latest, reload_required=stale or result.get("reload_required", False))
    if stale and result["status"]!="updated":
        if result["status"]=="current":
            result["status"]="restart_required"
        result["message"]="运行版本与磁盘安装版本不同，请重启荣大 MCP 并开启新对话。"+result["message"]
    result["summary"]=(f"磁盘安装版本 {disk or '未知'} · 当前运行版本（{runtime}）{VERSION} · "
                       f"GitHub 最新正式版 {latest or '未能获取'}。"+result["message"])
    return result


def _update(apply):
    here=latest=None
    try:
        here=installed(ROOT)
        with httpx.Client(follow_redirects=True,timeout=60) as client:
            info=client.get(LATEST).raise_for_status().json()
            tag=info["tag_name"]
            if info["draft"] or info["prerelease"] or not tag.startswith("v"):
                raise ValueError("未找到正式版")
            latest=tag[1:]
            newer=version(latest)>version(here)
            state="available" if newer else "ahead" if version(here)>version(latest) else "current"
            summary={"available":"有更新可用。","ahead":"本地版本高于最新正式版，无需更新，不会降级。",
                     "current":"本地版本与最新正式版一致，无需更新。"}
            result=dict(current=here,latest=latest,available=newer,release=info["html_url"],
                        installation=provenance(ROOT,here))
            if not newer or not apply:
                return dict(result,status=state,message=summary[state])
            filename=f"rongda-agent-{latest}.zip"
            url=f"https://github.com/{REPO}/releases/download/{tag}/{filename}"
            asset=next((a for a in info["assets"] if a["name"]==filename and a["browser_download_url"]==url),None)
            if not asset or not asset.get("digest"):
                raise ValueError("正式版缺少对应的完整包或 SHA-256，已停止更新")
            py=ROOT/".venv"/("Scripts/python.exe" if os.name=="nt" else "bin/python")
            if ROOT == DEV_ROOT or (ROOT/".git").exists() or not py.is_file() or not (ROOT/"scripts/updater.py").is_file():
                raise ValueError("仅可原地更新安装器创建的独立安装，请在目标技能目录运行")
            with exclusive(ROOT), tempfile.TemporaryDirectory(dir=ROOT,prefix=".rongda-") as temp:
                if installed(ROOT)!=here:
                    raise ValueError("本地版本已变化，请重新检查")
                data=client.get(url).raise_for_status().content
                unpack(data,asset["digest"],Path(temp),latest)
                backup=deploy(ROOT,Path(temp),py)
                try:
                    result["installation"]=record_install(ROOT,"github_release",latest)
                except OSError:
                    result["installation"]={"source":"unknown"}
            return dict(result,status="updated",previous=here,current=latest,available=False,
                        backup=backup,reload_required=True,message="已更新磁盘文件，请重启荣大 MCP 并开启新对话。")
    except httpx.HTTPError as exc:
        return dict(status="failed",current=here,message="GitHub 更新请求失败，请检查网络和 API 限额。")
    except (KeyError, BadZipFile, OSError, SyntaxError, subprocess.CalledProcessError):
        return dict(status="failed",current=here,latest=latest,message="更新未完成，请检查安装目录、依赖和安装包。")
