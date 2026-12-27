"""The built COCFARM.exe keeps every Qt module the app imports (1.9.0 pruned
QtNetwork, which the window needs to open: issue 19)."""

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _build():
    spec = importlib.util.spec_from_file_location("cocfarm_build", ROOT / "packaging" / "build.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("cocfarm_build", module)
    spec.loader.exec_module(module)
    return module


def test_no_qt_module_the_app_imports_is_left_out_of_the_build():
    build = _build()
    used = set()
    for path in (ROOT / "farmbot").rglob("*.py"):
        used |= set(re.findall(r"PySide6\.(Qt\w+)", path.read_text(encoding="utf-8")))
    assert "QtNetwork" in used and "QtWidgets" in used
    excluded = {m.split(".", 1)[1] for m in build.UNUSED_QT if m.startswith("PySide6.")}
    pruned = {re.sub(r"\.pyd$", "", Path(f).name) for f in build.UNUSED_FILES if f.startswith("PySide6/") and f.endswith(".pyd")}
    pruned_dlls = {re.sub(r"^Qt6|\.dll$", "", Path(f).name) for f in build.UNUSED_FILES if f.startswith("PySide6/Qt6")}
    for module in used:
        assert module not in excluded, f"{module} is imported but excluded from the build"
        assert module not in pruned, f"{module}.pyd is imported but pruned from the build"
        assert module.removeprefix("Qt") not in pruned_dlls, f"Qt6{module.removeprefix('Qt')}.dll is pruned"


def test_no_python_part_the_app_uses_is_left_out_of_the_build():
    import ast

    gone = set(_build().UNUSED_PYTHON)
    used = set()
    for path in [*(ROOT / "farmbot").rglob("*.py"), ROOT / "packaging" / "farmbot_app.py"]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                used |= {name.name for name in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                used |= {node.module, *(f"{node.module}.{name.name}" for name in node.names)}
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "np":
                used.add(f"numpy.{node.attr}")
    assert {"json", "numpy", "numpy.uint8"} <= used
    said = {".".join(name.split(".")[:n]) for name in used for n in (1, 2, 3)}
    assert not said & gone, "used by COCFARM, but left out of the build"


def test_the_window_and_the_detectors_load_without_the_parts_left_out():
    """The libraries COCFARM uses don't need them either (each asks for some only in what COCFARM doesn't use)."""
    import subprocess

    code = f"""
import sys
class Out:
    def find_spec(self, name, path=None, target=None):
        if name in {set(_build().UNUSED_PYTHON)!r}:
            raise ModuleNotFoundError(name)
sys.meta_path.insert(0, Out())
import importlib, pkgutil, farmbot
from farmbot.cvcheck import failing, missing
assert missing() == []
assert failing() == []
import farmbot.gui, qfluentwidgets, qframelesswindow
for module in pkgutil.walk_packages(farmbot.__path__, "farmbot."):
    if not module.name.endswith("__main__"):
        importlib.import_module(module.name)
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=300,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert done.returncode == 0, done.stderr[-2000:]
