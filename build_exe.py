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
if dist_p.exists():
    old_exe = dist_p / f"{NAME}.exe"
    if old_exe.exists():
        old_exe.unlink()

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