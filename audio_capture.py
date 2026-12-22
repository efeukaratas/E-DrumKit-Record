"""Pure drum audio capture engine (Per-process BFD Player loopback, Audio Input, System Loopback)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from config import BFD_PROCESS_KEYWORDS, DEFAULT_CHANNELS, DEFAULT_SAMPLE_RATE

try:
    import soundfile as sf

    SOUNDFILE_AVAILABLE = True
    SOUNDFILE_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover
    sf = None  # type: ignore[assignment]
    SOUNDFILE_AVAILABLE = False
    SOUNDFILE_IMPORT_ERROR = str(exc)

try:
    import sounddevice as sd

    SOUNDDEVICE_AVAILABLE = True
    SOUNDDEVICE_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover
    sd = None  # type: ignore[assignment]
    SOUNDDEVICE_AVAILABLE = False
    SOUNDDEVICE_IMPORT_ERROR = str(exc)

try:
    import capture_system_or_process_audio as cspa

    CSPA_AVAILABLE = True
    CSPA_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover
    cspa = None  # type: ignore[assignment]
    CSPA_AVAILABLE = False
    CSPA_IMPORT_ERROR = str(exc)


def find_running_bfd_processes() -> list[tuple[int, str]]:
    """Finds running BFD Player processes on Windows via Win32 Toolhelp32 (no PATH needed)."""
    if sys.platform != "win32":
        return []
    found: list[tuple[int, str]] = []
    TH32CS_SNAPPROCESS = 0x00000002

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    try:
        kernel32 = ctypes.windll.kernel32
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == ctypes.c_void_p(-1).value:
            return []
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
            while ok:
                exe = str(entry.szExeFile)
                low = exe.lower()
                if any(k in low for k in BFD_PROCESS_KEYWORDS):
                    found.append((int(entry.th32ProcessID), exe))
                ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snap)
    except Exception:
        return []
    return found


def focus_or_launch_bfd_player() -> tuple[bool, str]:
    """Brings the running BFD Player window to the front, or attempts to launch it."""
    if sys.platform != "win32":
        return False, "Yalnızca Windows'ta desteklenir."

    bfd_procs = find_running_bfd_processes()
    target_pids = {pid for pid, _ in bfd_procs}

    if target_pids:
        user32 = ctypes.windll.user32
        found_hwnd: list[int] = []

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if int(pid.value) in target_pids:
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    found_hwnd.append(int(hwnd))
                    return False
            return True

        try:
            user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
            if found_hwnd:
                hwnd = found_hwnd[0]
                SW_RESTORE = 9
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetForegroundWindow(hwnd)
                return True, "BFD Player öne getirildi. Kit/preset seçimini BFD Player'ın üst menüsünden yapabilirsiniz."
        except Exception:
            pass

    # Try launching from common installation paths
    candidates = [
        Path(r"C:\Program Files\BFD Drums\BFD Player\BFD Player.exe"),
        Path(r"C:\Program Files\inMusic\BFD Player\BFD Player.exe"),
        Path(r"C:\Program Files (x86)\BFD Drums\BFD Player\BFD Player.exe"),
    ]
    for exe in candidates:
        if exe.exists():
            try:
                import subprocess

                subprocess.Popen([str(exe)])
                return True, f"BFD Player başlatılıyor: {exe.name}"
            except Exception as exc:
                return False, f"BFD Player başlatılamadı: {exc}"

    if target_pids:
        return True, "BFD Player arka planda çalışıyor; görev çubuğundan açıp kit seçebilirsiniz."
    return False, "BFD Player bulunamadı. Lütfen BFD Player'ı manuel olarak açın."


@dataclass(frozen=True)
class CaptureSource:
    source_id: str
    label: str
    mode: str  # "process" | "input" | "system"
    pid: Optional[int] = None
    app_name: Optional[str] = None
    device_index: Optional[int] = None
    channels: int = DEFAULT_CHANNELS
    is_bfd: bool = False
    active_audio: bool = False


def _ensure_stereo_f32(samples: np.ndarray) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, np.newaxis]
    if arr.shape[1] == 1:
        arr = np.repeat(arr, 2, axis=1)
    elif arr.shape[1] > 2:
        arr = arr[:, :2]
    return arr


class AudioCaptureEngine:
    """Captures pure drum audio directly to a 24-bit WAV file with real-time metering."""

    def __init__(self, sample_rate: int = DEFAULT_SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._recording = False
        self._output_path: Optional[Path] = None
        self._frames_written = 0
        self._actual_sample_rate = sample_rate
        self._last_error = ""
        self._start_time = 0.0
        # Live VU metering (0.0 .. 1.0+)
        self._peak_l = 0.0
        self._peak_r = 0.0
        self._rms_l = 0.0
        self._rms_r = 0.0
        self._clipped = False

    @staticmethod
    def dependency_status() -> dict[str, tuple[bool, str]]:
        return {
            "soundfile": (SOUNDFILE_AVAILABLE, SOUNDFILE_IMPORT_ERROR),
            "sounddevice": (SOUNDDEVICE_AVAILABLE, SOUNDDEVICE_IMPORT_ERROR),
            "cspa": (CSPA_AVAILABLE, CSPA_IMPORT_ERROR),
        }

    @staticmethod
    def list_sources() -> list[CaptureSource]:
        sources: list[CaptureSource] = []

        # 1. Per-process isolated sources (best option: BFD Player only, zero backing track bleed)
        if CSPA_AVAILABLE:
            try:
                discovery = cspa.discover()
                apps = list(getattr(discovery, "applications", []))
                bfd_sources: list[CaptureSource] = []
                other_sources: list[CaptureSource] = []
                for app in apps:
                    name = str(getattr(app, "name", "") or "Uygulama")
                    pid = getattr(app, "pid", None)
                    active = bool(getattr(app, "active_audio", False))
                    low = name.lower()
                    is_bfd = any(k in low for k in BFD_PROCESS_KEYWORDS)
                    # Skip our own Python UI process so we don't accidentally capture the backing track
                    if "python" in low and not is_bfd:
                        continue
                    badge = "● " if active else ""
                    suffix = f" [PID {pid}]" if pid is not None else ""
                    src = CaptureSource(
                        source_id=f"proc:{pid}:{name}",
                        label=f"{badge}[İzole] {name}{suffix}" + (" ★ Önerilen" if is_bfd else ""),
                        mode="process",
                        pid=int(pid) if pid is not None else None,
                        app_name=name,
                        is_bfd=is_bfd,
                        active_audio=active,
                    )
                    if is_bfd:
                        bfd_sources.append(src)
                    else:
                        other_sources.append(src)

                bfd_sources.sort(key=lambda s: (not s.active_audio, s.label.lower()))
                other_sources.sort(key=lambda s: (not s.active_audio, s.label.lower()))
                sources.extend(bfd_sources)
                sources.extend(other_sources)
            except Exception:
                pass

        # 2. Direct audio input devices (Line-In, Audio Interface loopback, VB-Cable for ASIO)
        if SOUNDDEVICE_AVAILABLE:
            try:
                devices = sd.query_devices()
                for idx, dev in enumerate(devices):
                    max_in = int(dev.get("max_input_channels", 0))
                    if max_in <= 0:
                        continue
                    dev_name = str(dev.get("name", f"Giriş {idx}"))
                    host_name = ""
                    try:
                        host_idx = int(dev.get("hostapi", -1))
                        if host_idx >= 0:
                            host_info = sd.query_hostapis(host_idx)
                            host_name = str(host_info.get("name", ""))
                    except Exception:
                        pass
                    # Keep the list clean by prioritizing WASAPI / MME / Windows DirectSound
                    short_host = host_name.replace("Windows ", "")
                    label = f"[Giriş] {dev_name}" + (f" ({short_host})" if short_host else "")
                    sources.append(
                        CaptureSource(
                            source_id=f"in:{idx}",
                            label=label,
                            mode="input",
                            device_index=idx,
                            channels=min(2, max_in),
                        )
                    )
            except Exception:
                pass

        # 3. System-wide output loopback fallback
        if CSPA_AVAILABLE:
            sources.append(
                CaptureSource(
                    source_id="system:default",
                    label="[Sistem Loopback] Varsayılan Çıkış (Tüm Sistem Sesi)",
                    mode="system",
                )
            )

        return sources

    @staticmethod
    def pick_preferred_source(sources: list[CaptureSource]) -> Optional[CaptureSource]:
        if not sources:
            return None
        for src in sources:
            if src.is_bfd and src.active_audio:
                return src
        for src in sources:
            if src.is_bfd:
                return src
        for src in sources:
            if src.mode == "input" and any(
                k in src.label.lower() for k in ("cable", "loopback", "stereo mix", "line")
            ):
                return src
        return sources[0]

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    @property
    def elapsed_seconds(self) -> float:
        with self._lock:
            if not self._recording:
                return 0.0
            return max(0.0, time.perf_counter() - self._start_time)

    def get_levels(self) -> tuple[float, float, float, float, bool]:
        """Returns (peak_l, peak_r, rms_l, rms_r, clipped) and smoothly decays peaks."""
        with self._lock:
            pl, pr, rl, rr, clip = (
                self._peak_l,
                self._peak_r,
                self._rms_l,
                self._rms_r,
                self._clipped,
            )
            self._peak_l *= 0.80
            self._peak_r *= 0.80
            self._rms_l *= 0.75
            self._rms_r *= 0.75
            return pl, pr, rl, rr, clip

    def _update_levels(self, stereo: np.ndarray) -> None:
        if stereo.size == 0:
            return
        left = stereo[:, 0]
        right = stereo[:, 1]
        pl = float(np.max(np.abs(left)))
        pr = float(np.max(np.abs(right)))
        rl = float(np.sqrt(np.mean(left * left)))
        rr = float(np.sqrt(np.mean(right * right)))
        clip = pl >= 0.995 or pr >= 0.995
        with self._lock:
            self._peak_l = max(self._peak_l, pl)
            self._peak_r = max(self._peak_r, pr)
            self._rms_l = max(self._rms_l, rl)
            self._rms_r = max(self._rms_r, rr)
            if clip:
                self._clipped = True

    def start_recording(self, source: CaptureSource, output_path: Path) -> tuple[bool, str]:
        if self.is_recording:
            return False, "Zaten kayıt alınıyor."
        if not SOUNDFILE_AVAILABLE:
            return False, f"soundfile eksik: {SOUNDFILE_IMPORT_ERROR}"

        if source.mode in ("process", "system") and not CSPA_AVAILABLE:
            return (
                False,
                "İzole uygulama/loopback kaydı için 'capture-system-or-process-audio' paketi gerekli.",
            )
        if source.mode == "input" and not SOUNDDEVICE_AVAILABLE:
            return False, f"sounddevice eksik: {SOUNDDEVICE_IMPORT_ERROR}"

        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._stop_event.clear()

        with self._lock:
            self._recording = True
            self._output_path = output_path
            self._frames_written = 0
            self._actual_sample_rate = self.sample_rate
            self._last_error = ""
            self._peak_l = 0.0
            self._peak_r = 0.0
            self._rms_l = 0.0
            self._rms_r = 0.0
            self._clipped = False
            self._start_time = time.perf_counter()

        target = self._run_cspa_capture if source.mode in ("process", "system") else self._run_input_capture
        self._thread = threading.Thread(
            target=target,
            args=(source, output_path),
            daemon=True,
            name="NitroMaxAudioCapture",
        )
        self._thread.start()
        return True, f"Kayıt başladı: {source.label}"

    def start_monitor(self, source: CaptureSource) -> tuple[bool, str]:
        """Monitors audio levels from a source without writing any file to disk."""
        if self.is_recording:
            return False, "Kayıt/dinleme zaten aktif."
        if source.mode in ("process", "system") and not CSPA_AVAILABLE:
            return False, "capture-system-or-process-audio paketi eksik."
        if source.mode == "input" and not SOUNDDEVICE_AVAILABLE:
            return False, "sounddevice paketi eksik."

        self._stop_event.clear()
        with self._lock:
            self._recording = True
            self._output_path = None
            self._frames_written = 0
            self._actual_sample_rate = self.sample_rate
            self._last_error = ""
            self._peak_l = 0.0
            self._peak_r = 0.0
            self._rms_l = 0.0
            self._rms_r = 0.0
            self._clipped = False
            self._start_time = time.perf_counter()

        target = self._run_cspa_capture if source.mode in ("process", "system") else self._run_input_capture
        self._thread = threading.Thread(
            target=target,
            args=(source, None),
            daemon=True,
            name="NitroMaxAudioMonitor",
        )
        self._thread.start()
        return True, f"Test dinleme başladı: {source.label}"

    def stop_recording(self) -> tuple[Optional[Path], int, int, str]:
        """Stops capture and returns (output_path, frames_written, sample_rate, error_msg)."""
        if not self.is_recording and self._thread is None:
            return None, 0, self.sample_rate, ""
        self._stop_event.set()
        thread = self._thread
        self._thread = None
        if thread is not None:
            thread.join(timeout=4.0)
        with self._lock:
            self._recording = False
            path = self._output_path
            frames = self._frames_written
            sr = self._actual_sample_rate
            err = self._last_error
        return path, frames, sr, err

    def _resolve_cspa_target(self, source: CaptureSource):
        if source.mode == "system":
            return cspa.default_output()

        discovery = cspa.discover()
        apps = list(getattr(discovery, "applications", []))
        # Exact PID match first
        if source.pid is not None:
            for app in apps:
                if getattr(app, "pid", None) == source.pid:
                    return app
        # Name match fallback (in case BFD Player restarted)
        if source.app_name:
            low_target = source.app_name.lower()
            for app in apps:
                if str(getattr(app, "name", "")).lower() == low_target:
                    return app
            for app in apps:
                name_low = str(getattr(app, "name", "")).lower()
                if any(k in name_low for k in BFD_PROCESS_KEYWORDS) and source.is_bfd:
                    return app
        raise RuntimeError(
            f"Hedef uygulama bulunamadı: {source.app_name or 'BFD Player'}. "
            "BFD Player'ın açık ve WASAPI Shared modunda olduğundan emin olun."
        )

    def _run_cspa_capture(self, source: CaptureSource, output_path: Optional[Path]) -> None:
        wav = None
        try:
            target = self._resolve_cspa_target(source)
            converter = cspa.OutputConverter(
                rate=self.sample_rate,
                channels=DEFAULT_CHANNELS,
                sample_format=cspa.SampleType.F32,
            )
            if output_path is not None:
                wav = sf.SoundFile(
                    str(output_path),
                    mode="w",
                    samplerate=self.sample_rate,
                    channels=DEFAULT_CHANNELS,
                    subtype="PCM_24",
                )
            with self._lock:
                self._actual_sample_rate = self.sample_rate

            with cspa.capture(
                [target],
                output_converter=converter,
                silence_on_idle=True,
            ) as stream:
                while not self._stop_event.is_set():
                    outcome = stream.read(frames=960, timeout_ms=100)
                    blocks = getattr(outcome, "blocks", None) or []
                    for block in blocks:
                        raw = block.to_numpy()
                        stereo = _ensure_stereo_f32(raw).copy()
                        if stereo.shape[0] == 0:
                            continue
                        if wav is not None:
                            wav.write(stereo)
                        self._update_levels(stereo)
                        with self._lock:
                            self._frames_written += int(stereo.shape[0])
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
        finally:
            if wav is not None:
                try:
                    wav.flush()
                    wav.close()
                except Exception:
                    pass
            with self._lock:
                self._recording = False

    def _run_input_capture(self, source: CaptureSource, output_path: Optional[Path]) -> None:
        wav = None
        stream_sr = self.sample_rate
        try:
            channels = max(1, min(2, int(source.channels)))
            try:
                sd.check_input_settings(
                    device=source.device_index,
                    channels=channels,
                    samplerate=stream_sr,
                    dtype="float32",
                )
            except Exception:
                info = sd.query_devices(source.device_index)
                stream_sr = int(round(float(info.get("default_samplerate", self.sample_rate))))

            if output_path is not None:
                wav = sf.SoundFile(
                    str(output_path),
                    mode="w",
                    samplerate=stream_sr,
                    channels=DEFAULT_CHANNELS,
                    subtype="PCM_24",
                )
            with self._lock:
                self._actual_sample_rate = stream_sr

            write_q: queue.Queue[np.ndarray] = queue.Queue()

            def callback(indata, frames, _time_info, _status) -> None:
                if self._stop_event.is_set():
                    return
                stereo = _ensure_stereo_f32(indata).copy()
                write_q.put_nowait(stereo)

            with sd.InputStream(
                device=source.device_index,
                samplerate=stream_sr,
                channels=channels,
                dtype="float32",
                blocksize=512,
                callback=callback,
            ):
                while not self._stop_event.is_set():
                    try:
                        chunk = write_q.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    if wav is not None:
                        wav.write(chunk)
                    self._update_levels(chunk)
                    with self._lock:
                        self._frames_written += int(chunk.shape[0])

            # Flush any remaining buffered frames
            while True:
                try:
                    chunk = write_q.get_nowait()
                except queue.Empty:
                    break
                if wav is not None:
                    wav.write(chunk)
                self._update_levels(chunk)
                with self._lock:
                    self._frames_written += int(chunk.shape[0])
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
        finally:
            if wav is not None:
                try:
                    wav.flush()
                    wav.close()
                except Exception:
                    pass
            with self._lock:
                self._recording = False
