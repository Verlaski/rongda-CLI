"""Install both local entry points and register an available MCP host."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

ROOT = Path(__file__).resolve().parent


def configure(path, server, replace):
    if path.is_symlink():
        path = path.resolve()
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers,dict):
        raise ValueError("mcpServers 必须是 JSON 对象")
    current = servers.get("rongda")
    if current == server:
        return
    if current is not None and not replace:
        raise ValueError("已有 rongda 配置，保留原值。要切换安装目录请加 --replace。")
    servers["rongda"] = server
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        tmp = Path(f.name)
        json.dump(data,f,ensure_ascii=False,indent=2)
    try:
        if path.exists():
            shutil.copymode(path,tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def register(args, server):
    if args.config:
        configure(args.config.expanduser(),server,args.replace)
        print("已写入",args.config)
        return
    codex = shutil.which("codex.exe" if os.name=="nt" else "codex")
    if args.host == "auto":
        configs = [p for p in (Path.home()/".cursor/mcp.json",
            Path.home()/".gemini/antigravity/mcp_config.json") if p.is_file()]
        if len(configs) == 1 and not codex:
            configure(configs[0],server,args.replace)
            print("已写入",configs[0])
            return
        if configs:
            print("检测到多个宿主，请用 --host codex 或 --config <配置路径> 指定一个。")
            args.host = "manual"
    if args.host != "manual" and codex:
        cmd = [codex,"mcp"]
        found=subprocess.run(cmd+["get","rongda"],capture_output=True)
        if found.returncode==0 and not args.replace:
            print("保留现有 rongda 注册。要改用本次安装请加 --replace。")
            return
        subprocess.run(cmd+["add","rongda","--",server["command"],*server["args"]],check=True)
        return
    print("可将以下配置合并到宿主的 MCP 配置中")
    print(json.dumps({"mcpServers":{"rongda":server}},ensure_ascii=False,indent=2))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--host",choices=["auto","codex","manual"],default="auto")
    group.add_argument("--config",type=Path,help="使用 mcpServers 的 JSON 配置文件")
    parser.add_argument("--replace",action="store_true",help="允许替换已有 rongda 入口")
    parser.add_argument("--target",type=Path,default=Path.home()/".agents/skills/rongda-cli")
    args=parser.parse_args()
    if sys.version_info < (3,11):
        parser.error("请使用 Python 3.11 或更新版本")
    dest=args.target.expanduser().resolve()
    if dest!=ROOT and dest.exists() and any(dest.iterdir()):
        skill=dest/"SKILL.md"
        if not skill.is_file() or "name: rongda-cli" not in skill.read_text(encoding="utf-8-sig").splitlines()[:6]:
            parser.error("安装目录已有其他内容，请用 --target 指定新的目录")
    dest.mkdir(parents=True,exist_ok=True)
    env=dest/".venv"
    py=env/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    if not py.is_file():
        venv.create(env,with_pip=True)
    subprocess.run([str(py),"-m","pip","install","-r",str(ROOT/"requirements.txt")],check=True)
    if dest!=ROOT:
        (dest/"scripts").mkdir(exist_ok=True)
        for path in [ROOT/"SKILL.md",ROOT/"requirements.txt",*(ROOT/"scripts").iterdir()]:
            if path.is_file() and path.suffix in {".md",".txt",".py",".html"}:
                shutil.copy2(path,dest/path.relative_to(ROOT))
    scripts=dest/"scripts"
    subprocess.run([str(py),"-B","-X","utf8",str(scripts/"rongda.py"),"doctor"],check=True)
    subprocess.run([str(py),"-B","-X","utf8","-c","import server; assert server.app"],cwd=scripts,check=True)
    subprocess.run([str(py),"-B","-X","utf8","-c",
                    "import updater; updater.record_install(updater.ROOT,'installer',updater.installed(updater.ROOT))"],
                   cwd=scripts,check=True)
    print("安装目录",dest)
    register(args,dict(command=str(py),args=["-B","-X","utf8",str(scripts/"server.py")]))
    print("重新加载宿主后，优先使用 rongda MCP。CLI 仍可独立调用。")


if __name__=="__main__":
    main()
