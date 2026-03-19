# pyright: reportAll=false
# pyre-ignore-all-errors
# type: ignore
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import subprocess, sys, os, threading, json, queue, webbrowser, importlib, shutil, time
from pathlib import Path
from collections import defaultdict
import tempfile

# Silenciar avisos pesados de PyTorch y Torchaudio
import torch, warnings
torch.backends.cuda.matmul.allow_tf32 = True
torch.backends.cudnn.allow_tf32 = True

import logging
logging.getLogger("torchaudio").setLevel(logging.ERROR)
logging.getLogger("transformers").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", category=UserWarning, module="torchaudio")
warnings.filterwarnings("ignore", message=".*MPEG_LAYER_III.*")
warnings.filterwarnings("ignore", message=".*degrees of freedom is <= 0.*")
warnings.filterwarnings("ignore", message=".*pipelines sequentially on GPU.*")
warnings.filterwarnings("ignore", message=".*task name 'translation' is now deprecated.*")

# ── Paleta ────────────────────────────────────────────────────────────────────
BG    = "#0f0f1a"; SURF  = "#16162a"; CARD  = "#1c1c35"; CARD2 = "#22223f"
ACC   = "#7c3aed"; ACC2  = "#9d5bf4"; ACC3  = "#5b21b6"
TXT   = "#e2e8f0"; TXT2  = "#94a3b8"; TXT3  = "#4a5568"
GREEN = "#22c55e"; RED   = "#ef4444"; AMBER = "#f59e0b"; BLUE  = "#60a5fa"

DIR   = Path(sys.argv[0]).parent
CFG_F = DIR / "config.json"

DEFS = {
    "hf_token": "", "device": "cpu", "whisper_model": "medium",
    "traductor": "opus-mt", "deepl_key": "", "ref_max_seg": 30,
    "silencio_ms": 300, "omitir": True,
    "entrada": str(DIR / "audios_en"), "salida": str(DIR / "audios_es"),
    # XTTS v2 params
    "tts_temperature": 0.3, "tts_rep_penalty": 7.0,
    "tts_speed_base": 1.15, "tts_adaptive_speed": True,
    # Output params
    "output_bitrate": "192k", "trim_silence": True,
    "fade_ms": 50, "restore_quality": True,
}

WHISPER_INFO = {
    "tiny":     ("~75 MB",  "Rapidisimo. Solo para pruebas rapidas."),
    "base":     ("~150 MB", "Rapido. Funciona bien con voz clara."),
    "small":    ("~490 MB", "Buen equilibrio calidad/velocidad en CPU."),
    "medium":   ("~1.5 GB", "Alta calidad. Recomendado para CPU."),
    "large-v3": ("~3.1 GB", "Maxima precision. Ideal con GPU."),
}

DEPS = [
    ("torch",           "torch==2.4.1",   "PyTorch — motor base de IA"),
    ("torchaudio",      "torchaudio==2.4.1", "TorchAudio — audio para PyTorch"),
    ("faster_whisper",  "faster-whisper", "faster-whisper — voz a texto"),
    ("transformers",    "transformers==4.38.2", "transformers — modelos de lenguaje"),
    ("tokenizers",      "tokenizers==0.15.2", "tokenizers — procesado de texto"),
    ("deep_translator", "deep-translator","deep-translator — traduccion EN>ES"),
    ("sacremoses",      "sacremoses",      "sacremoses — dep. de modelos Opus-MT"),
    ("pyannote.audio",  "pyannote-audio==3.1.1", "pyannote — deteccion de hablantes"),
    ("TTS",             "TTS",            "Coqui XTTS v2 — clonado de voz"),
    ("pydub",           "pydub",          "pydub — lectura/montaje de audio"),
    ("tqdm",            "tqdm",           "tqdm — barras de progreso"),
]
EXTS = {".mp3",".wav",".m4a",".ogg",".flac",".webm",".mp4"}


def dep_ok(imp):
    import importlib.util
    try:
        # Usar find_spec evita cargar el módulo en memoria y bloquear archivos en Windows
        name = imp.replace("-","_").split(".")[0] if imp != "pyannote.audio" else "pyannote"
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


        # pyre-ignore
def btn(parent, text, cmd, primary=True, **kw):
    bg = ACC if primary else CARD
    fg = "white" if primary else TXT2
    return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                     font=("Segoe UI", 9, "bold"), bd=0, padx=16, pady=8,
                     activebackground=ACC2, activeforeground="white",
                     cursor="hand2", **kw)

class LogRedirector:
    def __init__(self, q): self.q = q
    def write(self, s):
        if not s: return
        try: self.q.put(("muted", s), block=False)
        except: pass
    def flush(self): pass


def lbl(parent, text, size=10, fg=None, bold=False, **kw):
    return tk.Label(parent, text=text, bg=kw.pop("bg", BG),
                    fg=fg or TXT, font=("Segoe UI", size, "bold" if bold else "normal"), **kw)


def hint(parent, text, bg=CARD):
    tk.Label(parent, text=text, bg=bg, fg=TXT2,
             font=("Segoe UI", 8), justify="left", wraplength=680).pack(anchor="w")


def card_frame(parent, pady=(0, 6)):
    f = tk.Frame(parent, bg=CARD, padx=18, pady=12)
    f.pack(fill="x", padx=26, pady=pady)
    return f


def section_title(parent, text):
    tk.Label(parent, text=text, bg=BG, fg=ACC2,
             font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=26, pady=(20, 6))


# ── App principal ─────────────────────────────────────────────────────────────
class App(tk.Tk):
    cfg: dict
    _nav: dict
    _pages: dict
    _area: tk.Frame
    _lbl_gpu: tk.Label
    _dep_lbl: dict
    _lbl_ff: tk.Label
    _btn_ff: tk.Button
    _b_cpu: tk.Button
    _b_gpu: tk.Button
    _lbl_ist: tk.Label
    _pb_inst: "ttk.Progressbar"
    _ilog: scrolledtext.ScrolledText
    _cv_device: tk.StringVar
    _cv_wm: tk.StringVar
    _cv_tr: tk.StringVar
    _cv_ref: tk.IntVar
    _cv_sil: tk.IntVar
    _lbl_saved: tk.Label
    _lbl_dir: tk.Label
    _lbox: tk.Listbox
    _lbl_st: tk.Label
    _lbl_cur: tk.Label
    _pb: "ttk.Progressbar"
    _lbl_pct: tk.Label
    _lbl_eta: tk.Label
    _btn_go: tk.Button
    _btn_stop: tk.Button
    _v_skip: tk.BooleanVar
    _rlog: scrolledtext.ScrolledText
    _running: bool
    _stop_req: bool
    _q: queue.Queue

    def __init__(self):
        super().__init__()
        self.title("Traductor de Audios  EN → ES")
        self.geometry("1040x730"); self.minsize(900, 640)
        self.configure(bg=BG)
        self.cfg = self._load()
        self._build_style()
        self._build_ui()
        self._switch("deps")
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self):
        self._stop_req = True
        self.destroy()
        sys.exit(0)

    # ── Config ────────────────────────────────────────────────────────────────
    def _load(self):
        if CFG_F.exists():
            try:
                with open(CFG_F, encoding="utf-8") as f:
                    return {**DEFS, **json.load(f)}
            except Exception:
                pass
        return DEFS.copy()

    def _save(self):
        with open(CFG_F, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f, indent=2, ensure_ascii=False)

    # ── Estilos ttk ──────────────────────────────────────────────────────────
    def _build_style(self):
        s = ttk.Style(self); s.theme_use("clam")
        s.configure(".", background=BG, foreground=TXT, font=("Segoe UI", 10))
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=TXT)
        s.configure("TScrollbar", background=CARD, troughcolor=BG, borderwidth=0, arrowsize=12)
        s.configure("PB.Horizontal.TProgressbar",
                    troughcolor=SURF, background=ACC, borderwidth=0, thickness=6)
        s.configure("PB2.Horizontal.TProgressbar",
                    troughcolor=SURF, background=GREEN, borderwidth=0, thickness=4)

    # ── Layout ────────────────────────────────────────────────────────────────
    def _build_ui(self):
        # Header
        hf = tk.Frame(self, bg=SURF, height=56); hf.pack(fill="x"); hf.pack_propagate(False)
        tk.Label(hf, text="  Traductor de Audios  EN → ES", bg=SURF, fg=TXT,
                 font=("Segoe UI", 14, "bold")).pack(side="left", pady=10)
        tk.Label(hf, text="detección de hablantes · clonado de voz · 100% local y gratuito",
                 bg=SURF, fg=TXT3, font=("Segoe UI", 9)).pack(side="left", padx=10, pady=16)

        # Sidebar
        sb = tk.Frame(self, bg=CARD, width=176); sb.pack(side="left", fill="y"); sb.pack_propagate(False)
        tk.Frame(sb, bg=CARD, height=16).pack()
        self._nav = {}
        for key, icon, label in [
            ("deps",   "①", "Dependencias"),
            ("config", "②", "Configuración"),
            ("run",    "③", "Procesar"),
        ]:
            b = tk.Button(sb, text=f"  {icon}  {label}", anchor="w",
                          bg=CARD, fg=TXT2, font=("Segoe UI", 10),
                          bd=0, pady=13, padx=12, cursor="hand2",
                          activebackground=CARD2, activeforeground=TXT,
                          command=lambda k=key: self._switch(str(k))) # pyre-ignore
            b.pack(fill="x"); self._nav[key] = b

        tk.Frame(sb, bg=CARD).pack(fill="both", expand=True)
        tk.Label(sb, text="v3.0", bg=CARD, fg=TXT3, font=("Segoe UI", 8)).pack(pady=10)

        # Content area
        self._area = tk.Frame(self, bg=BG); self._area.pack(side="left", fill="both", expand=True)
        self._pages = {
            "deps":   self._page_deps(),
            "config": self._page_config(),
            "run":    self._page_run(),
        }

    def _switch(self, key):
        for p in self._pages.values(): p.pack_forget()
        for k, b in self._nav.items():
            active = k == key
            b.configure(bg=ACC3 if active else CARD,
                        fg="white" if active else TXT2,
                        font=("Segoe UI", 10, "bold" if active else "normal"))
        self._pages[key].pack(fill="both", expand=True)
        if key == "deps":   self._check_deps()
        if key == "run":    self._refresh_list()

    # ── PÁGINA 1: DEPENDENCIAS ────────────────────────────────────────────────
    def _page_deps(self):
        root = tk.Frame(self._area, bg=BG)

        # GPU banner
        gf = tk.Frame(root, bg=CARD2, padx=18, pady=12); gf.pack(fill="x", padx=26, pady=(18,6))
        self._lbl_gpu = tk.Label(gf, text="Detectando GPU...", bg=CARD2, fg=TXT2,
                                  font=("Segoe UI", 10)); self._lbl_gpu.pack(anchor="w")

        # Tabla deps
        hdr = tk.Frame(root, bg=SURF, padx=14, pady=7); hdr.pack(fill="x", padx=26, pady=(10,1))
        tk.Label(hdr, text="Paquete",      bg=SURF, fg=TXT3, font=("Segoe UI",8,"bold"), width=16, anchor="w").pack(side="left")
        tk.Label(hdr, text="Para qué sirve", bg=SURF, fg=TXT3, font=("Segoe UI",8,"bold"), anchor="w").pack(side="left", fill="x", expand=True)
        tk.Label(hdr, text="Estado",       bg=SURF, fg=TXT3, font=("Segoe UI",8,"bold"), width=10, anchor="e").pack(side="right")

        self._dep_lbl = {}
        dep_frame = tk.Frame(root, bg=BG); dep_frame.pack(fill="x", padx=26)
        for i, (imp, pkg, desc) in enumerate(DEPS):
            bg = CARD if i%2==0 else CARD2
            row = tk.Frame(dep_frame, bg=bg, padx=14, pady=8); row.pack(fill="x")
            tk.Label(row, text=pkg,  bg=bg, fg=TXT,  font=("Segoe UI",9,"bold"), width=16, anchor="w").pack(side="left")
            tk.Label(row, text=desc, bg=bg, fg=TXT2, font=("Segoe UI",9),        anchor="w").pack(side="left", fill="x", expand=True)
            sl = tk.Label(row, text="...", bg=bg, fg=TXT3, font=("Segoe UI",9), width=10, anchor="e")
            sl.pack(side="right"); self._dep_lbl[imp] = sl

        # ffmpeg
        ff_frame = tk.Frame(root, bg=BG); ff_frame.pack(fill="x", padx=36, pady=2)
        tk.Label(ff_frame, text="ffmpeg — códecs de sistema", bg=BG, fg=TXT2, font=("Segoe UI",9,"bold")).pack(side="left")
        self._lbl_ff = tk.Label(ff_frame, text="...", bg=BG, fg=TXT3, font=("Segoe UI",9))
        self._lbl_ff.pack(side="right")
        self._btn_ff = btn(ff_frame, "⬇ Instalar automático", self._download_ffmpeg, primary=False) # pyre-ignore

        # Botones instalar
        bf = tk.Frame(root, bg=BG); bf.pack(fill="x", padx=26, pady=8)
        # pyre-ignore
        self._b_cpu = btn(bf, "⬇  Instalar todo  (CPU)",         lambda: self._install("cpu"))
        self._b_cpu.pack(side="left", padx=(0,8))
        # pyre-ignore
        self._b_gpu = btn(bf, "⬇  Instalar todo  (GPU NVIDIA)",  lambda: self._install("cuda"), primary=False)
        self._b_gpu.pack(side="left", padx=(0,12))
        self._lbl_ist = tk.Label(bf, text="", bg=BG, fg=GREEN, font=("Segoe UI",9))
        self._lbl_ist.pack(side="left")

        self._pb_inst = ttk.Progressbar(root, style="PB.Horizontal.TProgressbar", mode="determinate", maximum=100)
        self._pb_inst.pack(fill="x", padx=26, pady=(0,4))

        tk.Label(root, text="Log de instalación:", bg=BG, fg=TXT3, font=("Segoe UI",8)).pack(anchor="w", padx=26)
        self._ilog = scrolledtext.ScrolledText(root, bg="#05050f", fg=BLUE,
                                                font=("Consolas",8), bd=0, padx=8, pady=8,
                                                height=8, state="disabled")
        self._ilog.pack(fill="both", expand=True, padx=26, pady=(2,10))

        # pyre-ignore
        btn(root, "Siguiente: Configuración →", lambda: self._switch("config")).pack(anchor="e", padx=26, pady=(0,18))
        return root

    def _check_deps(self):
        threading.Thread(target=self._chk_gpu,  daemon=True).start()
        threading.Thread(target=self._chk_pkgs, daemon=True).start()
        self._chk_ff()

    def _chk_gpu(self):
        # Usar un proceso separado para detectar CUDA sin cargar torch en el proceso principal (evita bloqueos de archivos)
        try:
            cmd = [sys.executable, "-c", "import torch; print(f'{torch.cuda.is_available()}|{torch.cuda.get_device_name(0) if torch.cuda.is_available() else \"\"}|{torch.cuda.get_device_properties(0).total_memory//(1024**2) if torch.cuda.is_available() else 0}')"]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            if res.returncode == 0 and "|" in res.stdout:
                ok, name, vram = res.stdout.strip().split("|")
                if ok == "True":
                    self.after(0, lambda: self._lbl_gpu.configure( # pyre-ignore
                        text=f"✓  GPU detectada: {name}  ({vram} MB VRAM)  —  puedes usar instalación CUDA", fg=GREEN))
                    return
            self.after(0, lambda: self._lbl_gpu.configure( # pyre-ignore
                text="GPU CUDA no detectada o no compatible  —  se usará CPU", fg=TXT2))
        except Exception:
            self.after(0, lambda: self._lbl_gpu.configure( # pyre-ignore
                text="Instala PyTorch primero para detectar GPU", fg=TXT3))

    def _chk_pkgs(self):
        # Evitar 'import' aquí para no bloquear archivos en Windows
        for imp, _, _ in DEPS:
            # Para PyTorch (CPU/CUDA), verificamos 'torch' de forma genérica
            name = "torch" if "torch" in imp else (imp.split("==")[0] if "==" in imp else imp)
            ok = dep_ok(name)
            if imp in self._dep_lbl:
                self.after(0, lambda sl=self._dep_lbl[imp], o=ok: # pyre-ignore
                    sl.configure(text="✓  OK" if o else "✗  Falta", fg=GREEN if o else RED))

    def _chk_ff(self):
        local_ff = DIR / "ffmpeg" / "bin" / "ffmpeg.exe"
        if local_ff.exists():
            os.environ["PATH"] += os.pathsep + str(local_ff.parent)
            ok = True
        else:
            ok = shutil.which("ffmpeg") is not None
        
        if ok:
            self._lbl_ff.configure(text="✓  OK", fg=GREEN)
            self._btn_ff.pack_forget()
        else:
            self._lbl_ff.configure(text="✗  Falta", fg=RED)
            self._btn_ff.pack(side="right", padx=10)

    def _download_ffmpeg(self):
        self._btn_ff.configure(state="disabled", text="Descargando...")
        self._pb_inst.configure(value=0)
        self._log_inst("=== Descargando ffmpeg automáticamente ===\n")
        threading.Thread(target=self._do_download_ffmpeg, daemon=True).start()

    def _do_download_ffmpeg(self):
        import urllib.request, zipfile
        url = "https://github.com/GyanD/codexffmpeg/releases/download/7.0.1/ffmpeg-7.0.1-essentials_build.zip"
        zip_path = DIR / "ffmpeg.zip"
        try:
            def reporthook(blocknum, bs, size):
                if size > 0:
                    pct = min(100, int(blocknum * bs * 100 / size))
                    self.after(0, lambda p=pct: self._pb_inst.configure(value=p)) # pyre-ignore
            urllib.request.urlretrieve(url, zip_path, reporthook)
            self._log_inst("✓ Descargado. Extrayendo...\n")
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(DIR)
            zip_path.unlink()
            
            # Renombrar carpeta
            for d in DIR.iterdir():
                if d.is_dir() and d.name.startswith("ffmpeg-") and "essentials_build" in d.name:
                    d.rename(DIR / "ffmpeg")
                    break
            self._log_inst("✓ ffmpeg listo y configurado.\n")
            self.after(0, self._chk_ff) # pyre-ignore
        except Exception as e:
            self._log_inst(f"✗ Error: {e}\n")
            self.after(0, lambda: self._btn_ff.configure(state="normal", text="Reintentar")) # pyre-ignore
    def _install(self, device):
        self._b_cpu.configure(state="disabled"); self._b_gpu.configure(state="disabled")
        self._lbl_ist.configure(text="Procesando...", fg=TXT2)
        self._pb_inst.configure(value=0)
        self._log_inst(""); self._ilog.configure(state="normal"); self._ilog.delete("1.0","end"); self._ilog.configure(state="disabled")
        threading.Thread(target=self._do_install, args=(device,), daemon=True).start()

    def _do_install(self, device):
        # 0. Asegurar ffmpeg automáticamente primero si no existe
        local_ff = DIR / "ffmpeg" / "bin" / "ffmpeg.exe"
        if not local_ff.exists() and shutil.which("ffmpeg") is None:
            self._log_inst("=== Asegurando ffmpeg ===\n")
            self._do_download_ffmpeg()
            
        def run(*args: str):
            import re, time
            p = subprocess.Popen([sys.executable,"-m","pip"]+list(args),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            stdout = p.stdout
            if stdout is None: return 1
            
            buf: bytes = b""; last_ui = 0.0
            while True:
                # Leer en bloques para eficiencia
                chunk = stdout.read(256)
                if not chunk and p.poll() is not None: break
                if not chunk: continue
                
                buf += chunk
                now = time.time()
                # Solo procesar y actualizar UI si hay líneas completas o ha pasado tiempo (throttling)
                if b"\n" in buf or b"\r" in buf or (now - last_ui) > 0.1:
                    lines = buf.splitlines(keepends=True)
                    if not buf.endswith((b"\n", b"\r")):
                        buf = lines.pop() # Guardar parcial en buffer
                    else:
                        buf = b""
                    
                    for lb in lines:
                        line = lb.decode("utf-8", "replace")
                        m = re.search(r'(\d+)%', line)
                        # Throttling real de llamadas a la interfaz
                        if (now - last_ui) > 0.05:
                            if m:
                                self.after(0, lambda p=int(m.group(1)): self._pb_inst.configure(value=p)) # pyre-ignore
                            self.after(0, lambda l=line: self._log_inst(l)) # pyre-ignore
                            last_ui = now
            if buf:
                self.after(0, lambda l=buf.decode("utf-8", "replace"): self._log_inst(l)) # pyre-ignore
            return p.wait()

        self._log_inst("=== Actualizando pip ===\n")
        run("install","--upgrade","pip","--progress-bar","on")
        self._log_inst(f"\n=== Instalación Optimizada (en un solo bloque) ===\n")
        self._log_inst("Resolviendo todas las dependencias a la vez para evitar conflictos...\n")
        
        # Preparar un único comando global
        main_args = ["install", "--upgrade", "numpy<2.0.0", "pandas<2.0.0", "networkx<3.0.0", "transformers==4.38.2", "tokenizers==0.15.2", "sacremoses", "--progress-bar", "on"]
        
        if device == "cuda":
            main_args += [
                "torch==2.4.1+cu121", 
                "torchaudio==2.4.1+cu121",
                "--extra-index-url", "https://download.pytorch.org/whl/cu121"
            ]
        else:
            main_args += [
                "torch==2.4.1", 
                "torchaudio==2.4.1",
                "--extra-index-url", "https://download.pytorch.org/whl/cpu"
            ]
            
        for p in DEPS:
            if p[0] not in ("torch", "torchaudio"):
                main_args.append(p[1])
        
        main_args.append("--use-deprecated=legacy-resolver")
        # Ejecución única: pip resolverá las mejores versiones compatibles para todos
        errs = 0
        if run(*main_args) != 0:
            errs += 1
            self._log_inst("\n⚠ Hubo un problema en la fase de resolución global.\n")
        else:
            self._log_inst("\n✓ Instalación global completada.\n")

        # Verificación final
        self._log_inst("\n=== Verificando instalación ===\n")
        critical_missing = []
        
        if device == "cuda":
            try:
                c_res = subprocess.run([sys.executable, "-c", "import torch; print(torch.cuda.is_available())"], capture_output=True, text=True)
                if "True" not in c_res.stdout:
                    critical_missing.append("Soporte CUDA en PyTorch")
            except Exception:
                critical_missing.append("Soporte CUDA en PyTorch")
            
        for imp, pkg, _ in DEPS:
            if not dep_ok(imp):
                critical_missing.append(pkg)
        
        if critical_missing:
            critical_missing = sorted(list(set(critical_missing)))
            self._log_inst(f"⚠ FALTAN O ERRÓNEOS: {', '.join(critical_missing)}\n")
            self.after(0, lambda: self._install_done(False))
        else:
            self._log_inst("✓ Todos los paquetes verificados.\n")
            self.after(0, lambda: self._install_done(True))

    def _install_done(self, success):
        self._pb_inst.configure(value=100)
        self._b_cpu.configure(state="normal"); self._b_gpu.configure(state="normal")
        if success:
            self._lbl_ist.configure(text="✓  Instalación completada (Reinicia la App)", fg=GREEN)
        else:
            self._lbl_ist.configure(text="✗  Instalación con errores", fg=RED)
        self._check_deps()

    def _log_inst(self, t):
        self._ilog.configure(state="normal")
        if t.endswith("\r"):
            if self._ilog.get("end-2c", "end-1c") == "\n":
                pass
            else:
                self._ilog.delete("end-1l", "end")
                self._ilog.insert("end", "\n")
        self._ilog.insert("end", t.replace("\r", "")); self._ilog.see("end")
        self._ilog.configure(state="disabled")

    # ── PÁGINA 2: CONFIGURACIÓN ───────────────────────────────────────────────
    def _page_config(self):
        root = tk.Frame(self._area, bg=BG)
        canvas = tk.Canvas(root, bg=BG, bd=0, highlightthickness=0)
        sb = ttk.Scrollbar(root, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=BG)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y"); canvas.pack(side="left", fill="both", expand=True)
        self.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1*(e.delta/120)),"units"))

        def sep(): tk.Frame(inner, bg=CARD, height=1).pack(fill="x", padx=26, pady=14)
        def entry_var(parent, key, show=None):
            var = tk.StringVar(value=self.cfg.get(key,""))
            setattr(self, f"_cv_{key}", var)
            e = tk.Entry(parent, textvariable=var, bg=SURF, fg=TXT, insertbackground=TXT,
                         bd=0, font=("Segoe UI",10), show=show or "")
            return e, var

        # ══ CARPETAS ═══
        section_title(inner, "📁  Carpetas de trabajo")
        for key, label, tip in [
            ("entrada","Carpeta de entrada — audios en inglés:",
             "Pon aquí tus archivos MP3, WAV, M4A, etc. en inglés."),
            ("salida", "Carpeta de salida — audios traducidos:",
             "Aquí aparecerán los audios traducidos al español con el mismo nombre."),
        ]:
            c = card_frame(inner)
            tk.Label(c, text=label, bg=CARD, fg=TXT, font=("Segoe UI",9,"bold")).pack(anchor="w")
            hint(c, tip)
            row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
            e, var = entry_var(row, key)
            e.pack(side="left", fill="x", expand=True, ipady=7, padx=(0,8))
            tk.Button(row, text="Buscar…", bg=CARD2, fg=TXT2, bd=0,
                      font=("Segoe UI",9), padx=10, pady=5, cursor="hand2",
                      activebackground=SURF,
                      command=lambda k=key, v=var: self._pick(k,v)).pack(side="left")

        sep()

        # ══ TOKEN HUGGINGFACE ═══
        section_title(inner, "🔑  Token HuggingFace  (gratuito, obligatorio)")
        c = card_frame(inner)
        hint(c, "Necesario para detectar quién habla en cada momento (pyannote.audio).\n"
                "IMPORTANTE: Debes aceptar los términos de los modelos en la web.")
        
        def url_lbl(parent, text, url):
            l_lnk = tk.Label(parent, text=text, bg=CARD, fg=BLUE, cursor="hand2",
                             font=("Segoe UI", 8, "underline"), justify="left")
            l_lnk.pack(anchor="w")
            l_lnk.bind("<Button-1>", lambda e: webbrowser.open(url))

        url_lbl(c, "① Regístrate gratis en huggingface.co", "https://huggingface.co")
        url_lbl(c, "② Acepta términos: pyannote/speaker-diarization-3.1", "https://huggingface.co/pyannote/speaker-diarization-3.1")
        url_lbl(c, "③ Acepta términos: pyannote/segmentation-3.0", "https://huggingface.co/pyannote/segmentation-3.0")
        url_lbl(c, "④ Genera el token (tipo Read) en settings/tokens", "https://huggingface.co/settings/tokens")

        tk.Button(c, text="Abrir HuggingFace →", bg=CARD2, fg=ACC2,
                  font=("Segoe UI",9), bd=0, padx=10, pady=5, cursor="hand2",
                  activebackground=SURF,
                  command=lambda: webbrowser.open("https://huggingface.co/settings/tokens")
                  ).pack(anchor="w", pady=(8,6))
        e, _ = entry_var(c, "hf_token", show="*")
        e.pack(fill="x", ipady=7)

        sep()

        # ══ DISPOSITIVO ═══
        section_title(inner, "⚙️  Dispositivo de cómputo")
        self._cv_device = tk.StringVar(value=self.cfg.get("device","cpu"))
        for val, label, tip in [
            ("cpu",  "CPU  (cualquier PC Windows)",
             "Funciona en cualquier ordenador. Más lento pero 100% compatible."),
            ("cuda", "GPU NVIDIA  (CUDA)  — hasta 10× más rápido",
             "Requiere GPU NVIDIA con CUDA. Reduce el tiempo de proceso drásticamente."),
        ]:
            c = card_frame(inner, pady=(0,4))
            tk.Radiobutton(c, text=label, variable=self._cv_device, value=val,
                           bg=CARD, fg=TXT, font=("Segoe UI",10,"bold"),
                           activebackground=CARD, selectcolor=SURF).pack(anchor="w")
            hint(c, tip)

        sep()

        # ══ PASO 1: TRANSCRIPCIÓN ═══
        section_title(inner, "① TRANSCRIPCIÓN  —  Modelo Whisper")
        self._cv_wm = tk.StringVar(value=self.cfg.get("whisper_model","medium"))
        for model, (size, desc) in WHISPER_INFO.items():
            c = card_frame(inner, pady=(0,3))
            row = tk.Frame(c, bg=CARD); row.pack(fill="x")
            tk.Radiobutton(row, text=model, variable=self._cv_wm, value=model,
                           bg=CARD, fg=TXT, font=("Segoe UI",10),
                           activebackground=CARD, selectcolor=SURF).pack(side="left")
            tk.Label(row, text=size, bg=CARD, fg=ACC2,
                     font=("Segoe UI",9), padx=8).pack(side="left")
            hint(c, desc)

        sep()

        # ══ PASO 2: TRADUCCIÓN ═══
        section_title(inner, "② TRADUCCIÓN  —  Motor de texto")
        self._cv_tr = tk.StringVar(value=self.cfg.get("traductor","opus-mt"))
        for val, label, tip in [
            ("opus-mt","Helsinki-NLP Opus-MT  (local, sin límites)  ★ RECOMENDADO",
             "IA local de alta calidad entrenada en EN→ES. Sin internet tras descarga inicial (~300MB)."),
            ("google","Google Translate  (online, gratuito)",
             "Requiere internet. Sin API key. Traducción aceptable."),
            ("deepl", "DeepL  (online, 500k caract./mes gratis)",
             "Mejor para textos técnicos. Requiere API key gratuita en deepl.com."),
        ]:
            c = card_frame(inner, pady=(0,4))
            tk.Radiobutton(c, text=label, variable=self._cv_tr, value=val,
                           bg=CARD, fg=TXT, font=("Segoe UI",10),
                           activebackground=CARD, selectcolor=SURF).pack(anchor="w")
            hint(c, tip)
        c = card_frame(inner)
        tk.Label(c, text="API Key de DeepL  (solo si seleccionas DeepL):",
                 bg=CARD, fg=TXT2, font=("Segoe UI",9)).pack(anchor="w")
        e, _ = entry_var(c, "deepl_key", show="*")
        e.pack(fill="x", ipady=6, pady=(4,0))

        sep()

        # ══ PASO 3: SÍNTESIS DE VOZ ═══
        section_title(inner, "③ SÍNTESIS DE VOZ  —  Clonado con XTTS v2")
        c = card_frame(inner)
        tk.Label(c, text="Referencia máxima por hablante:", bg=CARD, fg=TXT,
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        hint(c, "Segundos de audio original para clonar la voz. Más = más fiel. (20-30s recomendado)")
        self._cv_ref = tk.IntVar(value=self.cfg.get("ref_max_seg",30))
        row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
        tk.Scale(row, from_=5, to=60, orient="horizontal", variable=self._cv_ref,
                 bg=CARD, fg=TXT, troughcolor=SURF, highlightthickness=0,
                 activebackground=ACC, showvalue=True, length=260).pack(side="left")
        tk.Label(row, text="seg.", bg=CARD, fg=TXT2, font=("Segoe UI",9)).pack(side="left",padx=6)

        c = card_frame(inner)
        tk.Label(c, text="Temperatura de generación:", bg=CARD, fg=TXT,
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        hint(c, "Baja = más estable y predecible. Alta = más expresiva pero riesgo de artefactos.\n"
                "Rango: 0.1 (robot) a 1.0 (caótico). Recomendado: 0.35 - 0.55")
        self._cv_temp = tk.DoubleVar(value=self.cfg.get("tts_temperature",0.3))
        row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
        tk.Scale(row, from_=0.1, to=1.0, resolution=0.05, orient="horizontal",
                 variable=self._cv_temp, bg=CARD, fg=TXT, troughcolor=SURF,
                 highlightthickness=0, activebackground=ACC,
                 showvalue=True, length=260).pack(side="left")

        c = card_frame(inner)
        tk.Label(c, text="Penalización de repetición:", bg=CARD, fg=TXT,
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        hint(c, "Evita que la IA repita sonidos. Alto = menos repeticiones pero puede sonar entrecortado.\n"
                "Rango: 1.0 (sin penalización) a 15.0. Recomendado: 5.0 - 8.0")
        self._cv_rep = tk.DoubleVar(value=self.cfg.get("tts_rep_penalty",7.0))
        row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
        tk.Scale(row, from_=1.0, to=15.0, resolution=0.5, orient="horizontal",
                 variable=self._cv_rep, bg=CARD, fg=TXT, troughcolor=SURF,
                 highlightthickness=0, activebackground=ACC,
                 showvalue=True, length=260).pack(side="left")

        c = card_frame(inner)
        tk.Label(c, text="Velocidad base del habla:", bg=CARD, fg=TXT,
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        hint(c, "Factor de velocidad base. 1.0 = velocidad natural del modelo.\n"
                "El español suele necesitar ~1.1-1.2 para sonar natural.")
        self._cv_speed = tk.DoubleVar(value=self.cfg.get("tts_speed_base",1.15))
        row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
        tk.Scale(row, from_=0.8, to=1.5, resolution=0.05, orient="horizontal",
                 variable=self._cv_speed, bg=CARD, fg=TXT, troughcolor=SURF,
                 highlightthickness=0, activebackground=ACC,
                 showvalue=True, length=260).pack(side="left")

        self._cv_adaptive = tk.BooleanVar(value=self.cfg.get("tts_adaptive_speed",True))
        c = card_frame(inner, pady=(0,4))
        tk.Checkbutton(c, text="Velocidad adaptativa automática",
                       variable=self._cv_adaptive, bg=CARD, fg=TXT,
                       font=("Segoe UI",9,"bold"), activebackground=CARD,
                       selectcolor=SURF).pack(anchor="w")
        hint(c, "Ajusta la velocidad de cada frase para encajar en el tiempo del original.")

        sep()

        # ══ PASO 4: ENSAMBLAJE FINAL ═══
        section_title(inner, "④ ENSAMBLAJE FINAL  —  Calidad de salida")

        self._cv_restore = tk.BooleanVar(value=self.cfg.get("restore_quality",True))
        c = card_frame(inner, pady=(0,4))
        tk.Checkbutton(c, text="Restaurar sample rate y canales del archivo original",
                       variable=self._cv_restore, bg=CARD, fg=TXT,
                       font=("Segoe UI",9,"bold"), activebackground=CARD,
                       selectcolor=SURF).pack(anchor="w")
        hint(c, "Si el original es 48kHz estéreo, el output se exporta en 48kHz estéreo.")

        self._cv_trim = tk.BooleanVar(value=self.cfg.get("trim_silence",True))
        c = card_frame(inner, pady=(0,4))
        tk.Checkbutton(c, text="Recortar silencios generados por la IA",
                       variable=self._cv_trim, bg=CARD, fg=TXT,
                       font=("Segoe UI",9,"bold"), activebackground=CARD,
                       selectcolor=SURF).pack(anchor="w")
        hint(c, "Elimina el silencio extra que XTTS v2 añade al principio y final de cada frase.")

        c = card_frame(inner)
        tk.Label(c, text="Suavizado fade in/out (ms):", bg=CARD, fg=TXT,
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        hint(c, "Aplica un fundido suave al inicio y final de cada frase para evitar cortes bruscos.\n"
                "0 = sin suavizado. 50ms recomendado.")
        self._cv_fade = tk.IntVar(value=self.cfg.get("fade_ms",50))
        row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
        tk.Scale(row, from_=0, to=200, resolution=10, orient="horizontal",
                 variable=self._cv_fade, bg=CARD, fg=TXT, troughcolor=SURF,
                 highlightthickness=0, activebackground=ACC,
                 showvalue=True, length=260).pack(side="left")
        tk.Label(row, text="ms", bg=CARD, fg=TXT2, font=("Segoe UI",9)).pack(side="left",padx=6)

        c = card_frame(inner)
        tk.Label(c, text="Bitrate de salida:", bg=CARD, fg=TXT,
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        hint(c, "Calidad del MP3 de salida. Mayor = mejor calidad pero archivo más grande.")
        self._cv_bitrate = tk.StringVar(value=self.cfg.get("output_bitrate","192k"))
        row = tk.Frame(c, bg=CARD); row.pack(fill="x", pady=(6,0))
        for br in ("128k","192k","256k","320k"):
            tk.Radiobutton(row, text=br, variable=self._cv_bitrate, value=br,
                           bg=CARD, fg=TXT, font=("Segoe UI",9),
                           activebackground=CARD, selectcolor=SURF).pack(side="left", padx=(0,12))

        # ── Botones guardar ──
        tk.Frame(inner, bg=BG, height=16).pack()
        brow = tk.Frame(inner, bg=BG); brow.pack(fill="x", padx=26, pady=(0,30))
        # pyre-ignore
        btn(brow, "💾  Guardar configuración", self._save_cfg).pack(side="left", padx=(0,10))
        # pyre-ignore
        btn(brow, "Siguiente: Procesar →", lambda:[self._save_cfg(), self._switch("run")],
            primary=False).pack(side="left")
        self._lbl_saved = tk.Label(brow, text="", bg=BG, fg=GREEN, font=("Segoe UI",9))
        self._lbl_saved.pack(side="left", padx=14)

        return root

    def _pick(self, key, var):
        p = filedialog.askdirectory(); 
        if p: var.set(p); self.cfg[key] = p

    def _save_cfg(self):
        for key in ("entrada","salida","hf_token","deepl_key"):
            v = getattr(self, f"_cv_{key}", None)
            if v: self.cfg[key] = v.get()
        self.cfg.update({
            "device":            self._cv_device.get(),
            "whisper_model":     self._cv_wm.get(),
            "traductor":         self._cv_tr.get(),
            "ref_max_seg":       self._cv_ref.get(),
            "tts_temperature":   self._cv_temp.get(),
            "tts_rep_penalty":   self._cv_rep.get(),
            "tts_speed_base":    self._cv_speed.get(),
            "tts_adaptive_speed":self._cv_adaptive.get(),
            "output_bitrate":    self._cv_bitrate.get(),
            "trim_silence":      self._cv_trim.get(),
            "fade_ms":           self._cv_fade.get(),
            "restore_quality":   self._cv_restore.get(),
        })
        self._save()
        self._lbl_saved.configure(text="✓ Guardado")
        # pyre-ignore
        self.after(2000, lambda: self._lbl_saved.configure(text=""))

    # ── PÁGINA 3: PROCESAR ────────────────────────────────────────────────────
    def _page_run(self):
        root = tk.Frame(self._area, bg=BG)

        # Panel izquierdo — lista de archivos
        left = tk.Frame(root, bg=BG, width=230)
        left.pack(side="left", fill="y", padx=(20,0), pady=18)
        left.pack_propagate(False)
        tk.Label(left, text="Archivos de entrada", bg=BG, fg=TXT,
                 font=("Segoe UI",10,"bold")).pack(anchor="w")
        self._lbl_dir = tk.Label(left, text="", bg=BG, fg=TXT3,
                                  font=("Segoe UI",8), wraplength=220, justify="left")
        self._lbl_dir.pack(anchor="w", pady=(2,6))
        lf = tk.Frame(left, bg=SURF); lf.pack(fill="both", expand=True)
        self._lbox = tk.Listbox(lf, bg=SURF, fg=TXT2, font=("Consolas",8),
                                 bd=0, highlightthickness=0, activestyle="none",
                                 selectbackground=CARD2)
        sb2 = ttk.Scrollbar(lf, command=self._lbox.yview)
        self._lbox.configure(yscrollcommand=sb2.set)
        sb2.pack(side="right", fill="y"); self._lbox.pack(fill="both", expand=True, padx=6, pady=6)
        # pyre-ignore
        btn(left, "↺  Actualizar", self._refresh_list, primary=False).pack(fill="x", pady=(8,0))

        # Panel derecho — controles + log
        right = tk.Frame(root, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=16, pady=18)

        # Tarjeta de estado
        sc = tk.Frame(right, bg=CARD, padx=18, pady=14); sc.pack(fill="x", pady=(0,10))
        self._lbl_st  = tk.Label(sc, text="Listo", bg=CARD, fg=TXT,
                                  font=("Segoe UI",12,"bold")); self._lbl_st.pack(anchor="w")
        self._lbl_cur = tk.Label(sc, text="Configura las carpetas y pulsa «Iniciar»",
                                  bg=CARD, fg=TXT2, font=("Segoe UI",9)); self._lbl_cur.pack(anchor="w", pady=(3,10))
        self._pb = ttk.Progressbar(sc, style="PB.Horizontal.TProgressbar",
                                    mode="determinate", maximum=100); self._pb.pack(fill="x")
        prow = tk.Frame(sc, bg=CARD); prow.pack(fill="x", pady=(4,0))
        self._lbl_pct  = tk.Label(prow, text="", bg=CARD, fg=TXT3, font=("Segoe UI",8)); self._lbl_pct.pack(side="left")
        self._lbl_eta  = tk.Label(prow, text="", bg=CARD, fg=TXT3, font=("Segoe UI",8)); self._lbl_eta.pack(side="right")

        # Controles
        cr = tk.Frame(right, bg=BG); cr.pack(fill="x", pady=(0,8))
        # pyre-ignore
        self._btn_go   = btn(cr, "▶  Iniciar traducción", self._start)
        self._btn_go.pack(side="left", padx=(0,8))
        # pyre-ignore
        self._btn_stop = btn(cr, "■  Detener", self._stop, primary=False)
        self._btn_stop.configure(fg=RED, state="disabled"); self._btn_stop.pack(side="left", padx=(0,14))
        self._v_skip = tk.BooleanVar(value=self.cfg.get("omitir",True))
        tk.Checkbutton(cr, text="Omitir archivos ya traducidos",
                       variable=self._v_skip, bg=BG, fg=TXT2,
                       font=("Segoe UI",9), activebackground=BG,
                       selectcolor=SURF).pack(side="left")

        # Log
        tk.Label(right, text="Actividad en tiempo real:", bg=BG, fg=TXT3,
                 font=("Segoe UI",8)).pack(anchor="w", pady=(4,2))
        self._rlog = scrolledtext.ScrolledText(right, bg="#050510", fg=BLUE,
                                                font=("Consolas",9), bd=0,
                                                padx=10, pady=10, state="disabled")
        self._rlog.pack(fill="both", expand=True)
        self._rlog.tag_configure("ok",    foreground=GREEN)
        self._rlog.tag_configure("err",   foreground=RED)
        self._rlog.tag_configure("warn",  foreground=AMBER)
        self._rlog.tag_configure("head",  foreground=TXT)
        self._rlog.tag_configure("muted", foreground=TXT3)

        self._running  = False
        self._stop_req = False
        self._q        = queue.Queue()
        return root

    def _refresh_list(self):
        self._lbox.delete(0,"end")
        entrada = Path(self.cfg.get("entrada",""))
        salida  = Path(self.cfg.get("salida",""))
        if not entrada.exists():
            self._lbl_dir.configure(text="Carpeta de entrada no configurada"); return
        files = sorted(f for f in entrada.iterdir() if f.suffix.lower() in EXTS)
        self._lbl_dir.configure(text=f"{len(files)} archivo(s)\n{entrada}")
        for f in files:
            done = (salida/(f.stem + f.suffix)).exists()
            self._lbox.insert("end", ("✓ " if done else "  ")+f.name)
            self._lbox.itemconfigure("end", fg=GREEN if done else TXT2)

    def _start(self):
        self._save_cfg()
        if not self.cfg.get("hf_token","").strip():
            messagebox.showwarning("Token faltante",
                "Introduce tu token de HuggingFace en la pestaña Configuración.\n"
                "Es gratuito — solo necesitas registrarte en huggingface.co")
            self._switch("config"); return
        entrada = Path(self.cfg.get("entrada",""))
        if not entrada.exists():
            messagebox.showerror("Error","La carpeta de entrada no existe."); return
        files = sorted(f for f in entrada.iterdir() if f.suffix.lower() in EXTS)
        if not files:
            messagebox.showinfo("Sin archivos","No se encontraron archivos de audio."); return
        self._running = True; self._stop_req = False
        self._btn_go.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._rlog.configure(state="normal"); self._rlog.delete("1.0","end"); self._rlog.configure(state="disabled")
        # Configuración de entorno para Hugging Face y supresión de avisos
        if self.cfg.get("hf_token"):
            os.environ["HF_TOKEN"] = self.cfg["hf_token"]
        os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
        os.environ["COQUI_TOS_AGREED"] = "1"
        
        threading.Thread(target=self._worker, args=(files,), daemon=True).start()
        self._poll()


    def _stop(self):
        self._stop_req = True
        self._lbl_st.configure(text="Deteniendo…")
        self._btn_stop.configure(state="disabled")

    def _poll(self):
        try:
            while True:
                tag, text = self._q.get_nowait()
                if not text: continue
                self._rlog.configure(state="normal")
                # Manejo de \r para que las barras de progreso tqdm no llenen el log de líneas
                if "\r" in text:
                    self._rlog.delete("end-1c linestart", "end")
                    text = text.replace("\r", "")
                self._rlog.insert("end", text, tag)
                self._rlog.see("end")
                self._rlog.configure(state="disabled")
        except queue.Empty:
            pass
        if self._running:
            self.after(50, self._poll)

    def _rl(self, text, tag=""):
        self._q.put((tag, text))

    def _worker(self, files):
        import time as _t, tempfile, warnings
        from collections import defaultdict
        from pydub.silence import detect_nonsilent
        import numpy as np
        
        # Filtro de avisos conocidos
        warnings.filterwarnings("ignore", category=UserWarning, message=".*set_audio_backend.*")
        
        # Redirección de consola para capturar TQDM y otros logs de librerías
        old_stdout, old_stderr = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = LogRedirector(self._q)
        
        t0 = _t.time()
        
        # PRE-CHECK: Contar qué archivos se van a procesar realmente
        salida = Path(self.cfg["salida"]); salida.mkdir(parents=True, exist_ok=True)
        skip   = self._v_skip.get()
        archivos_a_procesar = []
        archivos_omitidos = []
        
        for idx, ruta in enumerate(files):
            out = salida / (ruta.stem + ruta.suffix)
            if skip and out.exists():
                archivos_omitidos.append((idx, ruta))
            else:
                archivos_a_procesar.append((idx, ruta))
                
        # Si no hay nada que procesar, salimos rápido
        if not archivos_a_procesar:
            self._rl("  → Todos los archivos ya están traducidos. Omitiendo proceso.\n","ok")
            for idx, ruta in archivos_omitidos:
                self._upd(idx+1, len(files), ruta.name, "Omitido")
            self._running = False
            self.after(0, lambda: self._finish())
            return
            
        # Si hay archivos omitidos, reportarlos rápido en la GUI
        for idx, ruta in archivos_omitidos:
            self._rl(f"[{idx+1}/{len(files)}] {ruta.name} → Ya traducido, omitido\n","muted")
            self._upd(idx+1, len(files), ruta.name, "Omitido")

        try:
            self._rl("  [SISTEMA] Iniciando cargador de modelos...\n", "head")
            self._rl("  (Este proceso puede tardar varios minutos si es la primera vez)\n\n")
            
            # Imports locales para evitar bloqueos
            # pyre-ignore
            import torch
            from pydub import AudioSegment
            from faster_whisper import WhisperModel
            from pyannote.audio import Pipeline as DP
            # pyre-ignore
            from TTS.api import TTS
            import huggingface_hub

            # Parche para HuggingFace y supresión de avisos
            if not hasattr(huggingface_hub, "_ptch"):
                orig_hfd = huggingface_hub.hf_hub_download
                def patched_hfd(*args, **kwargs):
                    if 'use_auth_token' in kwargs:
                        kwargs['token'] = kwargs.pop('use_auth_token')
                    return orig_hfd(*args, **kwargs)
                huggingface_hub.hf_hub_download = patched_hfd
                for mod in list(sys.modules.values()):
                    if getattr(mod, "hf_hub_download", None) is orig_hfd:
                        mod.hf_hub_download = patched_hfd
                huggingface_hub._ptch = True

            dev     = self.cfg["device"]
            compute = "float16" if dev=="cuda" else "int8"
            
            self._rl(f"  [SISTEMA] Dispositivo seleccionado: {dev.upper()}\n", "muted")
            if dev == "cuda" and not torch.cuda.is_available():
                self._rl("  ⚠ AVISO: Has seleccionado CUDA pero PyTorch no detecta GPU. Se usará CPU.\n", "warn")
                dev = "cpu"; compute = "int8"

            self._rl("  [1/4] Cargando Whisper... ", "head")
            self._upd(0, 0, "Cargando Whisper...", "")
            wm = WhisperModel(self.cfg["whisper_model"], device=dev, compute_type=compute)
            self._rl(f"✓ ({dev})\n","ok")

            self._rl("  [2/4] Cargando pyannote (Diarización)... ", "head")
            self._upd(0, 0, "Cargando pyannote...", "")
            dz = DP.from_pretrained("pyannote/speaker-diarization-3.1",
                                    use_auth_token=self.cfg["hf_token"])
            if dev=="cuda": dz = dz.to(torch.device("cuda"))
            self._rl(f"✓ ({dev})\n","ok")

            self._rl("  [3/4] Cargando Coqui XTTS v2... ", "head")
            self._upd(0, 0, "Cargando XTTS v2...", "")
            os.environ["COQUI_TOS_AGREED"] = "1"
            tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2", 
                      gpu=(dev=="cuda")).to(dev)
            self._rl(f"✓ ({dev})\n","ok")

            # [4/4] Cargar motor de traducción local
            traductor_cfg = self.cfg.get("traductor", "opus-mt")
            nm_model = None
            if traductor_cfg == "opus-mt":
                self._rl("  [4/4] Cargando Opus-MT (traducción local)... ", "head")
                self._upd(0, 0, "Cargando Opus-MT...", "")
                try:
                    from transformers import pipeline
                    dev_id = 0 if dev == "cuda" else -1
                    nm_model = pipeline("translation", model="Helsinki-NLP/opus-mt-en-es", device=dev_id)
                    self._rl(f"✓ ({dev})\n\n","ok")
                except Exception as ex:
                    self._rl(f"⚠ {ex}. Se usará Google como backup.\n\n","warn")
            else:
                self._rl(f"  [4/4] Motor de traducción: {traductor_cfg}\n\n", "head")

            # Volver a modo normal de barra
            def _reset_pb():
                self._pb.stop()
                self._pb.configure(mode="determinate")
            self.after(0, _reset_pb)
            
            # --- Inicio de procesamiento de archivos ---
            total  = len(files)
            ok_n: int = len(archivos_omitidos)
            fail: list[str] = []
            
            # Config y xtts_model una sola vez
            xtts_model = tts.synthesizer.tts_model
            cfg_temp = self.cfg.get("tts_temperature", 0.3)
            cfg_rep = self.cfg.get("tts_rep_penalty", 7.0)
            cfg_speed = self.cfg.get("tts_speed_base", 1.15)
            cfg_adaptive = self.cfg.get("tts_adaptive_speed", True)
            cfg_trim = self.cfg.get("trim_silence", True)
            cfg_fade = self.cfg.get("fade_ms", 50)
            cfg_bitrate = self.cfg.get("output_bitrate", "192k")
            cfg_restore = self.cfg.get("restore_quality", True)
            
            processed_count = 0
            max_cpu_workers = min(4, (os.cpu_count() or 2))
            
            from concurrent.futures import ThreadPoolExecutor, Future
            
            # ── Función auxiliar: extraer refs de UN hablante ──
            def _extract_refs_for_speaker(hab, hs, audio_seg, tmp_dir, ref_max):
                ordered = sorted(hs, key=lambda x:x["f"]-x["i"], reverse=True)
                wav_paths = []; dur_a = 0.0; max_clips = 5
                for si, s in enumerate(ordered):
                    if len(wav_paths) >= max_clips: break
                    d = s["f"]-s["i"]
                    if d < 1.5: continue
                    clip = audio_seg[int(s["i"]*1000):int(s["f"]*1000)]
                    clip = clip.set_channels(1).set_frame_rate(22050)
                    clip = clip.normalize(headroom=1.5)
                    ns = detect_nonsilent(clip, min_silence_len=300, silence_thresh=clip.dBFS-16)
                    if ns: clip = clip[ns[0][0]:ns[-1][1]]
                    rp = tmp_dir / f"ref_{hab}_{si}.wav"
                    clip.export(str(rp), format="wav")
                    wav_paths.append(str(rp))
                    dur_a += d
                    if dur_a >= ref_max: break
                if not wav_paths and ordered:
                    s = ordered[0]
                    clip = audio_seg[int(s["i"]*1000):int(s["f"]*1000)]
                    clip = clip.set_channels(1).set_frame_rate(22050)
                    rp = tmp_dir / f"ref_{hab}_fb.wav"
                    clip.export(str(rp), format="wav")
                    wav_paths.append(str(rp))
                    dur_a = s["f"]-s["i"]
                return hab, wav_paths, dur_a
            
            # ── Función auxiliar: post-procesar un segmento TTS ──
            def _postprocess_segment(seg_out_path, do_trim, do_fade, fade_ms):
                seg_audio = AudioSegment.from_wav(str(seg_out_path))
                if do_trim:
                    ns = detect_nonsilent(seg_audio, min_silence_len=100,
                                         silence_thresh=max(seg_audio.dBFS-20, -45))
                    if ns: seg_audio = seg_audio[ns[0][0]:ns[-1][1]]
                if do_fade > 0:
                    seg_audio = seg_audio.fade_in(fade_ms).fade_out(fade_ms)
                return seg_audio
            
            # ── Pre-carga: función para cargar audio del siguiente archivo ──
            preloaded = {}  # ruta -> (audio, ext, orig_rate, orig_channels)
            def _preload_audio(file_path):
                ext = file_path.suffix.lower().lstrip(".")
                a = AudioSegment.from_file(str(file_path), format=ext)
                return (a, ext, a.frame_rate, a.channels)

            with ThreadPoolExecutor(max_workers=max_cpu_workers) as cpu_pool:
                for file_idx, (idx, ruta) in enumerate(archivos_a_procesar):
                    if self._stop_req:
                        self._rl("\nDetenido por el usuario.\n","warn"); break

                    out = salida/(ruta.stem + ruta.suffix)
                    self._rl(f"\n{'─'*50}\n[{idx+1}/{total}]  {ruta.name}\n","head")
                    file_t0 = _t.time()

                    try:
                        # ③ Pre-carga: lanzar carga del siguiente archivo en background
                        next_preload_future = None
                        if file_idx + 1 < len(archivos_a_procesar):
                            next_ruta = archivos_a_procesar[file_idx + 1][1]
                            if next_ruta not in preloaded:
                                next_preload_future = cpu_pool.submit(_preload_audio, next_ruta)

                        # Cargar audio (o usar pre-cargado)
                        if ruta in preloaded:
                            audio, ext, orig_rate, orig_channels = preloaded.pop(ruta)
                            self._rl("  (Pre-cargado ✓)\n","muted")
                        else:
                            ext = ruta.suffix.lower().lstrip(".")
                            audio = AudioSegment.from_file(str(ruta), format=ext)
                            orig_rate = audio.frame_rate
                            orig_channels = audio.channels

                        # ── PASO A: Diarización (GPU) ──
                        self._upd(idx+1, total, ruta.name, "Detectando hablantes…")
                        res   = dz(str(ruta))
                        segs  = sorted([{"i":t.start,"f":t.end,"h":sp}
                                        for t,_,sp in res.itertracks(yield_label=True)],
                                       key=lambda x:x["i"])
                        segs = [s for s in segs if (s["f"]-s["i"]) >= 0.4]
                        habs  = sorted({s["h"] for s in segs})
                        self._rl(f"  Hablantes: {', '.join(habs)}  |  {len(segs)} segmentos\n")

                        with tempfile.TemporaryDirectory() as tmp_s:
                            tmp = Path(tmp_s)

                            # ── PASO B: ② Referencias en PARALELO por hablante ──
                            self._upd(idx+1, total, ruta.name, "Extrayendo voces de referencia (paralelo)…")
                            por_h = defaultdict(list)
                            for s in segs: por_h[s["h"]].append(s)
                            
                            ref_max = self.cfg.get("ref_max_seg", 30)
                            ref_futures = {
                                cpu_pool.submit(_extract_refs_for_speaker, hab, hs, audio, tmp, ref_max): hab
                                for hab, hs in por_h.items()
                            }
                            refs = {}
                            for future in ref_futures:
                                hab, wav_paths, dur_a = future.result()
                                if wav_paths:
                                    refs[hab] = wav_paths
                                    self._rl(f"  Ref {hab}: {dur_a:.1f}s ({len(wav_paths)} clips)\n","muted")
                                else:
                                    self._rl(f"  ⚠ No hay audio válido para {hab}\n","warn")

                            # ── PASO C: Embeddings (GPU) ──
                            self._upd(idx+1, total, ruta.name, "Calculando embeddings de voz…")
                            speaker_latents = {}
                            for hab, wav_list in refs.items():
                                try:
                                    gpt_cond_latent, speaker_embedding = xtts_model.get_conditioning_latents(
                                        audio_path=wav_list,
                                        gpt_cond_len=30,
                                        gpt_cond_chunk_len=6,
                                        max_ref_length=30,
                                        sound_norm_refs=True,
                                    )
                                    speaker_latents[hab] = (gpt_cond_latent, speaker_embedding)
                                    self._rl(f"  Embedding {hab}: OK\n","muted")
                                except Exception as ex:
                                    self._rl(f"  ⚠ Embedding {hab} falló: {ex}\n","warn")

                            # ── PASO D: Transcripción BATCH (GPU) ──
                            self._upd(idx+1, total, ruta.name, "Transcribiendo audio completo…")
                            tmp_full = tmp / "_full.wav"
                            audio.export(str(tmp_full), format="wav")
                            
                            w_segs_it, _ = wm.transcribe(str(tmp_full), language="en",
                                                          beam_size=5, vad_filter=True,
                                                          word_timestamps=True)
                            w_segs = list(w_segs_it)
                            self._rl(f"  Whisper: {len(w_segs)} fragmentos transcritos\n","muted")

                            seg_texts = {}
                            for si, seg in enumerate(segs):
                                seg_start, seg_end = seg["i"], seg["f"]
                                texts = []
                                for ws in w_segs:
                                    overlap = min(seg_end, ws.end) - max(seg_start, ws.start)
                                    ws_dur = ws.end - ws.start
                                    if ws_dur > 0 and overlap > ws_dur * 0.3:
                                        t = ws.text.strip()
                                        if t: texts.append(t)
                                full_text = " ".join(texts).strip()
                                if full_text:
                                    seg_texts[si] = full_text
                            
                            self._rl(f"  Segmentos con texto: {len(seg_texts)}/{len(segs)}\n","muted")
                            
                            if not seg_texts:
                                self._rl("  ⚠ No se detectó habla en este archivo\n","warn")
                                fail.append(ruta.name); continue

                            # ── PASO E: Traducción BATCH ──
                            self._upd(idx+1, total, ruta.name, "Traduciendo todo el texto…")
                            seg_indices = sorted(seg_texts.keys())
                            texts_en = [seg_texts[si] for si in seg_indices]
                            texts_es = []
                            
                            try:
                                if nm_model:
                                    results = nm_model(texts_en, truncation=True, batch_size=16)
                                    texts_es = [r['translation_text'] for r in results]
                                elif traductor_cfg == "deepl" and self.cfg.get("deepl_key"):
                                    from deep_translator import DeeplTranslator
                                    tr = DeeplTranslator(api_key=self.cfg["deepl_key"],source="en",target="es")
                                    texts_es = [tr.translate(t) for t in texts_en]
                                else:
                                    from deep_translator import GoogleTranslator
                                    tr = GoogleTranslator(source="en",target="es")
                                    texts_es = [tr.translate(t) for t in texts_en]
                            except Exception as e:
                                self._rl(f"  ⚠ Error traducción batch: {e}. Google backup.\n","warn")
                                from deep_translator import GoogleTranslator
                                tr = GoogleTranslator(source="en",target="es")
                                texts_es = [tr.translate(t) for t in texts_en]
                            
                            seg_translations = {}
                            for si, txt_es in zip(seg_indices, texts_es):
                                if txt_es: seg_translations[si] = txt_es
                            
                            self._rl(f"  Traducidos: {len(seg_translations)} segmentos\n","ok")

                            # ── PASO F: ① Síntesis con overlap GPU↔CPU ──
                            self._upd(idx+1, total, ruta.name, "Generando voz (paralelo)…")
                            pistas = []; last_f = -1.0
                            pending_postprocess: Future | None = None
                            pending_gap_before: AudioSegment | None = None
                            
                            for i, seg in enumerate(segs):
                                if self._stop_req: break
                                
                                txt_es = seg_translations.get(i)
                                if not txt_es: continue
                                
                                hab = seg["h"]; dur = seg["f"]-seg["i"]
                                
                                # Calcular gap de silencio
                                gap_silence = None
                                if last_f > 0:
                                    gap_ms = int((seg["i"] - last_f) * 1000)
                                    sil_dur = max(50, min(gap_ms, 2000))
                                    gap_silence = AudioSegment.silent(duration=sil_dur)
                                last_f = seg["f"]

                                # Recoger resultado del post-procesamiento anterior (si hay)
                                if pending_postprocess is not None:
                                    try:
                                        pp_result = pending_postprocess.result(timeout=30)
                                        if pending_gap_before is not None:
                                            pistas.append(pending_gap_before)
                                        pistas.append(pp_result)
                                    except Exception as ex:
                                        self._rl(f"  ✗ post-proc: {ex}\n","err")
                                    pending_postprocess = None

                                self._upd(idx+1, total, ruta.name,
                                          f"Generando voz {i+1}/{len(segs)}  [{hab}]")

                                seg_out = tmp/f"s{i:04d}.wav"
                                try:
                                    latents = speaker_latents.get(hab)
                                    if not latents and speaker_latents:
                                        latents = next(iter(speaker_latents.values()))
                                    
                                    if latents:
                                        gpt_cond_latent, speaker_embedding = latents
                                        
                                        speed_factor = cfg_speed
                                        if cfg_adaptive:
                                            est_tts_dur = (len(txt_es) / 15.0)
                                            if est_tts_dur > dur and dur > 0:
                                                speed_factor = min(1.35, (est_tts_dur / dur) * 1.05)
                                            elif est_tts_dur < dur * 0.7 and dur > 0:
                                                speed_factor = max(0.95, (est_tts_dur / dur) * 1.1)

                                        # GPU: Generar voz
                                        out_dict = xtts_model.inference(
                                            text=txt_es,
                                            language="es",
                                            gpt_cond_latent=gpt_cond_latent,
                                            speaker_embedding=speaker_embedding,
                                            temperature=cfg_temp,
                                            length_penalty=1.0,
                                            repetition_penalty=cfg_rep,
                                            top_k=50,
                                            top_p=0.8,
                                            speed=speed_factor,
                                            enable_text_splitting=True,
                                        )
                                        wav_np = out_dict["wav"]
                                        tts.synthesizer.save_wav(wav=wav_np, path=str(seg_out))
                                        
                                        if seg_out.exists():
                                            # CPU: Lanzar post-procesamiento en paralelo
                                            # Mientras GPU pasa al siguiente segmento
                                            pending_postprocess = cpu_pool.submit(
                                                _postprocess_segment, seg_out, cfg_trim, cfg_fade, cfg_fade
                                            )
                                            pending_gap_before = gap_silence
                                        else:
                                            # Si no existe, añadir gap igualmente
                                            if gap_silence: pistas.append(gap_silence)
                                    else:
                                        self._rl(f"  ⚠ Saltando seg {i}: Sin referencia de voz\n","warn")
                                except Exception as ex:
                                    self._rl(f"  ✗ seg {i}: {ex}\n","err")

                            # Recoger el ÚLTIMO segmento pendiente
                            if pending_postprocess is not None:
                                try:
                                    pp_result = pending_postprocess.result(timeout=30)
                                    if pending_gap_before is not None:
                                        pistas.append(pending_gap_before)
                                    pistas.append(pp_result)
                                except Exception as ex:
                                    self._rl(f"  ✗ post-proc final: {ex}\n","err")

                            if pistas:
                                af = pistas[0]
                                for pa in pistas[1:]:
                                    af = af + pa
                                
                                export_params = []
                                if cfg_restore:
                                    export_params = ["-ar", str(orig_rate), "-ac", str(orig_channels)]
                                af.export(str(out), format=ext, bitrate=cfg_bitrate,
                                          parameters=export_params)
                                
                                file_dur = _t.time() - file_t0
                                lng_s = float(len(af)/1000)
                                self._rl(f"  ✓ Guardado: {out.name}  ({lng_s:.1f}s)  [{int(file_dur)}s proceso]\n","ok")
                                ok_n = ok_n + 1
                            else:
                                self._rl("  ✗ No se generó audio.\n","err"); fail.append(ruta.name)

                        # Recoger pre-carga del siguiente archivo
                        if next_preload_future is not None:
                            try:
                                next_ruta = archivos_a_procesar[file_idx + 1][1]
                                preloaded[next_ruta] = next_preload_future.result(timeout=60)
                                self._rl(f"  (Siguiente archivo pre-cargado ✓)\n","muted")
                            except Exception:
                                pass  # Se cargará normalmente

                    except Exception as ex:
                        self._rl(f"  ✗ ERROR: {ex}\n","err"); fail.append(ruta.name)

                    # Limpieza GPU entre archivos
                    if dev == "cuda":
                        torch.cuda.empty_cache()
                    
                    # ETA realista
                    processed_count += 1
                    elapsed = _t.time()-t0
                    avg_per_file = elapsed / processed_count if processed_count else 0
                    remaining = len(archivos_a_procesar) - processed_count
                    eta = avg_per_file * remaining
                    self.after(0, lambda e=elapsed, et=eta: self._lbl_eta.configure(
                        text=f"Transcurrido {int(e//60)}m {int(e%60)}s  |  ETA {int(et//60)}m {int(et%60)}s"))
                    self.after(0, self._refresh_list)

            self._rl(f"\n{'═'*50}\n","head")
            self._rl(f"Completados: {ok_n}/{total}\n","ok")
            if fail: self._rl(f"Fallidos: {', '.join(fail)}\n","err")
            elapsed = _t.time()-t0
            self._rl(f"Tiempo total: {int(elapsed//60)}m {int(elapsed%60)}s\n","muted")

        except ImportError as ex:
            self._rl(f"\n✗ Falta dependencia: {ex}\n  →  Ve a la pestaña Dependencias e instálalas\n","err")
        except Exception as ex:
            import traceback
            self._rl(f"\n✗ Error crítico:\n{traceback.format_exc()}\n","err")
        finally:
            sys.stdout, sys.stderr = old_stdout, old_stderr
            self._running = False
            self.after(0, lambda: self._finish())

    def _finish(self):
        self._btn_go.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        self._lbl_st.configure(text="Proceso finalizado")
        self._pb.configure(value=100)
        # pyre-ignore
        self.after(0, self._refresh_list)

    def _upd(self, cur, tot, name, step):
        pct = int(cur/tot*100) if tot else 0
        def _gu():
            self._lbl_st.configure(text=f"Procesando {cur} de {tot}")
            self._lbl_cur.configure(text=f"  {name}   {step}")
            self._pb.configure(value=pct)
            self._lbl_pct.configure(text=f"{pct}%")
        self.after(0, _gu) # pyre-ignore


if __name__ == "__main__":
    app = App()
    app.mainloop()
