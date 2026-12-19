# PyInstaller spec (onedir) — dibangun lewat build.bat. Model Whisper TIDAK dibundel (SPEC §4.6).
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
datas = [(str(ROOT / "config.toml"), "."), (str(ROOT / "presets" / "*.toml"), "presets")]
hidden = ["app.align", "app.models", "app.watcher", "keyring.backends.Windows"]
for pkg in ("gradio", "gradio_client", "safehttpx", "groovy", "whisper", "stable_whisper",
            "faster_whisper", "tiktoken_ext", "hf_gradio"):
    datas += collect_data_files(pkg)
for pkg in ("gradio", "gradio_client", "huggingface_hub", "safehttpx", "groovy", "stable-ts",
            "openai-whisper", "faster-whisper", "google-genai", "keyring", "torch", "tqdm",
            "numpy", "tokenizers", "filelock", "requests", "regex", "packaging", "httpx"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass
hidden += collect_submodules("tiktoken_ext")

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["pytest", "tkinter", "matplotlib", "IPython", "notebook", "torch.utils.tensorboard",
               "PyInstaller"],
    # gradio membaca kode sumbernya sendiri saat berjalan -> simpan sebagai .py, bukan .pyc di arsip
    module_collection_mode={"gradio": "py", "gradio_client": "py", "hf_gradio": "py"},
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SYNORV VO Pipeline",
          console=True, icon=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="SYNORV VO Pipeline", upx=False)
