import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
MAIN = ROOT / "bridge_probability.py"
NAME = "BridgeDealer"

print(f"==> 清理旧产物...")
for d in ["build"]:
    p = ROOT / d
    if p.exists():
        shutil.rmtree(p)

dist_p = ROOT / "dist"
hands_backup = None
if dist_p.exists():
    hands_dir = dist_p / "hands"
    if hands_dir.exists():
        hands_backup = ROOT / "_hands_backup"
        if hands_backup.exists():
            shutil.rmtree(hands_backup)
        shutil.copytree(hands_dir, hands_backup)
    shutil.rmtree(dist_p)

for f in ROOT.glob(f"{NAME}.spec"):
    f.unlink()

print(f"==> 安装/更新 PyInstaller...")
subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"],
                      stdout=subprocess.DEVNULL)

print(f"==> 开始打包 {MAIN.name} ...")
subprocess.check_call([
    sys.executable, "-m", "PyInstaller",
    "--onefile",
    "--windowed",
    "--name", NAME,
    str(MAIN),
], cwd=str(ROOT))

if hands_backup and hands_backup.exists():
    dest = ROOT / "dist" / "hands"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(hands_backup, dest)
    shutil.rmtree(hands_backup)
    print(f"==> 已恢复 hands/default.json")

exe = ROOT / "dist" / f"{NAME}.exe"
if not exe.exists():
    print("\n✗ 打包失败")
    sys.exit(1)

size_mb = exe.stat().st_size / 1024 / 1024

print(f"==> 清理构建中间产物...")
for d in ["build"]:
    p = ROOT / d
    if p.exists():
        shutil.rmtree(p)
for f in ROOT.glob(f"{NAME}.spec"):
    f.unlink()

print(f"\n✓ 完成: {exe}  ({size_mb:.1f} MB)")