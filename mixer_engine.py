"""Backing track & drum clip timeline engine with independent shift, trim, live mix, and MP3 export."""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from config import DEFAULT_CHANNELS, DEFAULT_SAMPLE_RATE

try:
    import soundfile as sf

    SOUNDFILE_AVAILABLE = True
except Exception:  # pragma: no cover
    sf = None  # type: ignore[assignment]
    SOUNDFILE_AVAILABLE = False

try:
    import sounddevice as sd

    SOUNDDEVICE_AVAILABLE = True
except Exception:  # pragma: no cover
    sd = None  # type: ignore[assignment]
    SOUNDDEVICE_AVAILABLE = False


MIN_CLIP_DURATION_SEC = 0.05


@dataclass
class AudioTrack:
    path: Path
    data: np.ndarray  # shape: (frames, 2), dtype: float32
    sample_rate: int
    original_sample_rate: int
    peaks: np.ndarray  # shape: (bins,), dtype: float32 in [0, 1]
    offset_sec: float = 0.0  # where the trimmed clip starts on the timeline (seconds)
    trim_start_sec: float = 0.0  # cut from raw start (seconds)
    trim_end_sec: float = 0.0  # end position inside raw audio (seconds)

    def __post_init__(self) -> None:
        if self.trim_end_sec <= 0.0:
            self.trim_end_sec = self.duration

    @property
    def frames(self) -> int:
        return int(self.data.shape[0])

    @property
    def duration(self) -> float:
        if self.sample_rate <= 0:
            return 0.0
        return self.frames / float(self.sample_rate)

    @property
    def active_duration(self) -> float:
        return max(0.0, self.trim_end_sec - self.trim_start_sec)

    @property
    def timeline_start(self) -> float:
        return self.offset_sec

    @property
    def timeline_end(self) -> float:
        return self.offset_sec + self.active_duration


def format_time(seconds: float) -> str:
    sec = max(0.0, float(seconds))
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{mins:02d}:{rem:04.1f}"


def format_time_ms(seconds: float) -> str:
    sign = "-" if seconds < -0.0005 else ""
    sec = abs(float(seconds))
    mins = int(sec // 60)
    rem = sec - mins * 60
    return f"{sign}{mins:02d}:{rem:05.2f}"


def gain_to_db_str(gain: float) -> str:
    if gain <= 0.001:
        return "-∞ dB"
    db = 20.0 * math.log10(gain)
    sign = "+" if db > 0.05 else ""
    return f"{sign}{db:.1f} dB"


def _to_stereo_f32(arr: np.ndarray) -> np.ndarray:
    out = np.asarray(arr, dtype=np.float32)
    if out.ndim == 1:
        out = out[:, np.newaxis]
    if out.shape[1] == 1:
        out = np.repeat(out, 2, axis=1)
    elif out.shape[1] > 2:
        out = out[:, :2]
    return np.ascontiguousarray(out, dtype=np.float32)


def _resample_stereo(data: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    if src_sr == dst_sr or data.shape[0] == 0:
        return data
    n_src = data.shape[0]
    n_dst = max(1, int(round(n_src * (float(dst_sr) / float(src_sr)))))
    x_src = np.linspace(0.0, 1.0, num=n_src, endpoint=False, dtype=np.float64)
    x_dst = np.linspace(0.0, 1.0, num=n_dst, endpoint=False, dtype=np.float64)
    left = np.interp(x_dst, x_src, data[:, 0]).astype(np.float32)
    right = np.interp(x_dst, x_src, data[:, 1]).astype(np.float32)
    return np.column_stack((left, right)).astype(np.float32)


def compute_waveform_peaks(data: np.ndarray, num_bins: int = 2400) -> np.ndarray:
    if data.size == 0 or num_bins <= 0:
        return np.zeros(max(1, num_bins), dtype=np.float32)
    mono = np.max(np.abs(data), axis=1)
    n = mono.shape[0]
    if n <= num_bins:
        peaks = np.zeros(num_bins, dtype=np.float32)
        peaks[:n] = mono
        max_val = float(np.max(peaks))
        if max_val > 1e-6:
            peaks = peaks / max_val
        return peaks
    edges = np.linspace(0, n, num_bins + 1, dtype=np.int64)
    peaks = np.zeros(num_bins, dtype=np.float32)
    for i in range(num_bins):
        s, e = int(edges[i]), int(edges[i + 1])
        if e > s:
            peaks[i] = float(np.max(mono[s:e]))
    max_val = float(np.max(peaks))
    if max_val > 1e-6:
        peaks = peaks / max_val
    return peaks


def apply_soft_limiter(audio: np.ndarray, ceiling: float = 0.944) -> np.ndarray:
    """Prevents digital clipping while preserving punch on drum transients."""
    if audio.size == 0:
        return audio
    peak = float(np.max(np.abs(audio)))
    if peak <= ceiling:
        return audio
    k = 1.6
    limited = np.tanh(audio * (k / max(peak, ceiling))) / math.tanh(k)
    return (limited * ceiling).astype(np.float32)


def _generate_click_sample(sample_rate: int, freq: float, duration_ms: float = 42.0, amp: float = 0.55) -> np.ndarray:
    n = max(1, int(round(sample_rate * duration_ms / 1000.0)))
    t = np.arange(n, dtype=np.float32) / float(sample_rate)
    env = np.exp(-t * 95.0)
    wave = np.sin(2.0 * math.pi * freq * t) * env * amp
    return np.column_stack((wave, wave)).astype(np.float32)


def _write_audio_file(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower()
    if ext == ".mp3":
        try:
            sf.write(
                str(path),
                audio,
                sample_rate,
                bitrate_mode="VARIABLE",
                compression_level=0.05,
            )
        except Exception:
            try:
                sf.write(str(path), audio, sample_rate, format="MP3")
            except Exception:
                sf.write(str(path), audio, sample_rate)
    elif ext in (".wav", ".flac"):
        sf.write(str(path), audio, sample_rate, subtype="PCM_24")
    else:
        sf.write(str(path), audio, sample_rate)


def _mix_clip_into_buffer(
    buf: np.ndarray,
    track: Optional[AudioTrack],
    gain: float,
    cur_frame: int,
    n_avail: int,
    sample_rate: int,
) -> None:
    """Adds a shifted and trimmed clip window into buf[0:n_avail] sample-accurately."""
    if track is None or gain <= 0.0 or n_avail <= 0:
        return
    data = track.data
    raw_len = data.shape[0]
    src_lo = max(0, min(raw_len, int(round(track.trim_start_sec * sample_rate))))
    src_hi = max(src_lo, min(raw_len, int(round(track.trim_end_sec * sample_rate))))
    clip_len = src_hi - src_lo
    if clip_len <= 0:
        return

    dst_pos = int(round(track.offset_sec * sample_rate))
    dst_end = dst_pos + clip_len
    ov_start = max(cur_frame, max(0, dst_pos))
    ov_stop = min(cur_frame + n_avail, dst_end)
    if ov_stop <= ov_start:
        return

    out_lo = ov_start - cur_frame
    out_hi = ov_stop - cur_frame
    raw_start = src_lo + (ov_start - dst_pos)
    raw_stop = src_lo + (ov_stop - dst_pos)
    if raw_stop > raw_start:
        buf[out_lo:out_hi] += data[raw_start:raw_stop] * gain


class AudioMixerEngine:
    """Manages drumless backing track + pure drum clip timeline, sync, and MP3 export."""

    def __init__(self, sample_rate: int = DEFAULT_SAMPLE_RATE) -> None:
        self.sample_rate = sample_rate
        self.backing_track: Optional[AudioTrack] = None
        self.drum_track: Optional[AudioTrack] = None

        self._lock = threading.Lock()
        self._backing_gain = 0.90
        self._drums_gain = 1.00
        self._backing_mute = False
        self._drums_mute = False
        self._limiter_enabled = True

        self._stream = None
        self._playing = False
        self._play_mode = "mix"  # "backing" | "drums" | "mix"
        self._cursor = 0
        self._end_frame = 0
        self._finished_flag = False

        self._out_peak_l = 0.0
        self._out_peak_r = 0.0

    def load_backing_track(self, path: Path) -> AudioTrack:
        track = self._load_track(path)
        with self._lock:
            self.backing_track = track
        return track

    def load_drum_track(self, path: Path) -> AudioTrack:
        track = self._load_track(path)
        with self._lock:
            self.drum_track = track
        return track

    def get_track(self, which: str) -> Optional[AudioTrack]:
        return self.backing_track if which == "backing" else self.drum_track

    def clear_backing_track(self) -> None:
        self.stop_playback()
        with self._lock:
            self.backing_track = None

    def clear_drum_track(self) -> None:
        self.stop_playback()
        with self._lock:
            self.drum_track = None

    def _load_track(self, path: Path) -> AudioTrack:
        if not SOUNDFILE_AVAILABLE:
            raise RuntimeError("soundfile kütüphanesi yüklü değil.")
        raw, orig_sr = sf.read(str(path), dtype="float32", always_2d=True)
        stereo = _to_stereo_f32(raw)
        if orig_sr != self.sample_rate:
            stereo = _resample_stereo(stereo, int(orig_sr), self.sample_rate)
        peaks = compute_waveform_peaks(stereo, num_bins=2400)
        dur = stereo.shape[0] / float(self.sample_rate)
        return AudioTrack(
            path=path,
            data=stereo,
            sample_rate=self.sample_rate,
            original_sample_rate=int(orig_sr),
            peaks=peaks,
            offset_sec=0.0,
            trim_start_sec=0.0,
            trim_end_sec=dur,
        )

    def set_mix_params(
        self,
        *,
        backing_gain: Optional[float] = None,
        drums_gain: Optional[float] = None,
        backing_mute: Optional[bool] = None,
        drums_mute: Optional[bool] = None,
        limiter_enabled: Optional[bool] = None,
    ) -> None:
        with self._lock:
            if backing_gain is not None:
                self._backing_gain = max(0.0, min(2.0, float(backing_gain)))
            if drums_gain is not None:
                self._drums_gain = max(0.0, min(2.0, float(drums_gain)))
            if backing_mute is not None:
                self._backing_mute = bool(backing_mute)
            if drums_mute is not None:
                self._drums_mute = bool(drums_mute)
            if limiter_enabled is not None:
                self._limiter_enabled = bool(limiter_enabled)

    def set_track_edits(
        self,
        which: str,
        *,
        offset_sec: Optional[float] = None,
        trim_start_sec: Optional[float] = None,
        trim_end_sec: Optional[float] = None,
    ) -> None:
        with self._lock:
            track = self.backing_track if which == "backing" else self.drum_track
            if track is None:
                return
            dur = track.duration
            t_start = track.trim_start_sec if trim_start_sec is None else float(trim_start_sec)
            t_end = track.trim_end_sec if trim_end_sec is None else float(trim_end_sec)

            t_start = max(0.0, min(max(0.0, dur - MIN_CLIP_DURATION_SEC), t_start))
            t_end = max(min(dur, t_start + MIN_CLIP_DURATION_SEC), min(dur, t_end))
            track.trim_start_sec = t_start
            track.trim_end_sec = t_end

            if offset_sec is not None:
                active = max(MIN_CLIP_DURATION_SEC, t_end - t_start)
                # Keep at least 50 ms visible after t=0.0 so a clip never disappears off the left edge
                track.offset_sec = max(-active + MIN_CLIP_DURATION_SEC, min(600.0, float(offset_sec)))

            if self._playing:
                self._end_frame = max(self._cursor + 1, self._total_frames_locked(self._play_mode))

    def reset_track_edits(self, which: str) -> None:
        with self._lock:
            track = self.backing_track if which == "backing" else self.drum_track
            if track is None:
                return
            track.offset_sec = 0.0
            track.trim_start_sec = 0.0
            track.trim_end_sec = track.duration
            if self._playing:
                self._end_frame = max(self._cursor + 1, self._total_frames_locked(self._play_mode))

    def nudge_track(self, which: str, delta_ms: float) -> None:
        with self._lock:
            track = self.backing_track if which == "backing" else self.drum_track
            if track is None:
                return
            new_off = track.offset_sec + (delta_ms / 1000.0)
            active = max(MIN_CLIP_DURATION_SEC, track.active_duration)
            track.offset_sec = max(-active + MIN_CLIP_DURATION_SEC, min(600.0, new_off))
            if self._playing:
                self._end_frame = max(self._cursor + 1, self._total_frames_locked(self._play_mode))

    def trim_track_edge_at(self, which: str, edge: str, timeline_sec: float) -> bool:
        """Trims clip start ('start') or end ('end') to the given timeline position."""
        with self._lock:
            track = self.backing_track if which == "backing" else self.drum_track
            if track is None:
                return False
            dur = track.duration
            raw_pos = track.trim_start_sec + (timeline_sec - track.offset_sec)
            if edge == "start":
                new_start = max(0.0, min(track.trim_end_sec - MIN_CLIP_DURATION_SEC, raw_pos))
                delta = new_start - track.trim_start_sec
                if abs(delta) < 1e-4:
                    return False
                track.trim_start_sec = new_start
                track.offset_sec += delta
                return True
            else:
                new_end = max(track.trim_start_sec + MIN_CLIP_DURATION_SEC, min(dur, raw_pos))
                if abs(new_end - track.trim_end_sec) < 1e-4:
                    return False
                track.trim_end_sec = new_end
                return True

    def total_duration(self, mode: str = "mix") -> float:
        with self._lock:
            return self._total_frames_locked(mode) / float(self.sample_rate)

    def _total_frames_locked(self, mode: str) -> int:
        sr = self.sample_rate
        b_end = 0
        if self.backing_track is not None:
            b_end = max(0, int(round(self.backing_track.timeline_end * sr)))
        d_end = 0
        if self.drum_track is not None:
            d_end = max(0, int(round(self.drum_track.timeline_end * sr)))
        if mode == "backing":
            return b_end
        if mode == "drums":
            return d_end
        return max(b_end, d_end)

    @property
    def is_playing(self) -> bool:
        with self._lock:
            return self._playing

    @property
    def playback_position(self) -> float:
        with self._lock:
            return self._cursor / float(self.sample_rate)

    def seek(self, sec: float) -> None:
        with self._lock:
            total = max(0, self._end_frame if self._playing else self._total_frames_locked(self._play_mode))
            frame = int(round(max(0.0, sec) * self.sample_rate))
            self._cursor = max(0, min(total, frame))

    def consume_finished_flag(self) -> bool:
        with self._lock:
            if self._finished_flag:
                self._finished_flag = False
                return True
            return False

    def get_output_levels(self) -> tuple[float, float]:
        with self._lock:
            pl, pr = self._out_peak_l, self._out_peak_r
            self._out_peak_l *= 0.80
            self._out_peak_r *= 0.80
            return pl, pr

    def play_count_in(self, beats: int, bpm: int, cancel_event: threading.Event, on_beat=None) -> bool:
        if beats <= 0 or not SOUNDDEVICE_AVAILABLE:
            return True
        interval = 60.0 / max(40, min(300, int(bpm)))
        hi = _generate_click_sample(self.sample_rate, 1320.0, 44.0, 0.55)
        lo = _generate_click_sample(self.sample_rate, 880.0, 38.0, 0.40)

        for i in range(beats):
            if cancel_event.is_set():
                return False
            if on_beat is not None:
                on_beat(beats - i)
            click = hi if (i % 4 == 0) else lo
            try:
                sd.play(click, samplerate=self.sample_rate, blocking=False)
            except Exception:
                pass
            end_t = time.perf_counter() + interval
            while time.perf_counter() < end_t:
                if cancel_event.is_set():
                    try:
                        sd.stop()
                    except Exception:
                        pass
                    return False
                time.sleep(0.015)
        return True

    def start_playback(self, mode: str = "mix", start_sec: float = 0.0) -> tuple[bool, str]:
        self.stop_playback()
        if not SOUNDDEVICE_AVAILABLE:
            return False, "sounddevice kütüphanesi eksik."

        with self._lock:
            total = self._total_frames_locked(mode)
            if total <= 0:
                return False, "Oynatılacak ses dosyası yok."
            start_frame = int(round(max(0.0, start_sec) * self.sample_rate))
            if start_frame >= total:
                start_frame = 0
            self._play_mode = mode
            self._cursor = start_frame
            self._end_frame = total
            self._finished_flag = False
            self._playing = True

        def callback(outdata, frames, _time_info, _status) -> None:
            buf = np.zeros((frames, DEFAULT_CHANNELS), dtype=np.float32)
            with self._lock:
                if not self._playing:
                    outdata[:] = buf
                    return
                cursor = self._cursor
                end_frame = self._end_frame
                mode_local = self._play_mode
                b_gain = 0.0 if self._backing_mute else self._backing_gain
                d_gain = 0.0 if self._drums_mute else self._drums_gain
                limiter = self._limiter_enabled

                n_avail = min(frames, max(0, end_frame - cursor))
                if n_avail > 0:
                    if mode_local in ("backing", "mix"):
                        _mix_clip_into_buffer(buf, self.backing_track, b_gain, cursor, n_avail, self.sample_rate)
                    if mode_local in ("drums", "mix"):
                        _mix_clip_into_buffer(buf, self.drum_track, d_gain, cursor, n_avail, self.sample_rate)

                    if limiter:
                        peak = float(np.max(np.abs(buf)))
                        if peak > 0.944:
                            buf = apply_soft_limiter(buf, 0.944)

                    self._out_peak_l = max(self._out_peak_l, float(np.max(np.abs(buf[:, 0]))))
                    self._out_peak_r = max(self._out_peak_r, float(np.max(np.abs(buf[:, 1]))))
                    self._cursor = cursor + n_avail

                if self._cursor >= end_frame:
                    self._playing = False
                    self._finished_flag = True

            outdata[:] = buf

        try:
            self._stream = sd.OutputStream(
                samplerate=self.sample_rate,
                channels=DEFAULT_CHANNELS,
                dtype="float32",
                blocksize=1024,
                callback=callback,
            )
            self._stream.start()
            return True, "Oynatılıyor..."
        except Exception as exc:
            with self._lock:
                self._playing = False
            self._stream = None
            return False, f"Ses çıkışı açılamadı: {exc}"

    def stop_playback(self) -> None:
        stream = self._stream
        self._stream = None
        with self._lock:
            self._playing = False
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def render_mix(self) -> np.ndarray:
        with self._lock:
            if self.backing_track is None and self.drum_track is None:
                raise ValueError("Birleştirilecek ses dosyası yok.")
            b_gain = 0.0 if self._backing_mute else self._backing_gain
            d_gain = 0.0 if self._drums_mute else self._drums_gain
            limiter = self._limiter_enabled
            total_len = self._total_frames_locked("mix")
            if total_len <= 0:
                raise ValueError("Geçerli ses uzunluğu yok.")
            mix = np.zeros((total_len, DEFAULT_CHANNELS), dtype=np.float32)
            _mix_clip_into_buffer(mix, self.backing_track, b_gain, 0, total_len, self.sample_rate)
            _mix_clip_into_buffer(mix, self.drum_track, d_gain, 0, total_len, self.sample_rate)

        if limiter:
            mix = apply_soft_limiter(mix, 0.944)
        else:
            mix = np.clip(mix, -1.0, 1.0)
        return mix

    def export_mix(self, output_path: Path) -> tuple[bool, str]:
        if not SOUNDFILE_AVAILABLE:
            return False, "soundfile kütüphanesi yüklü değil."
        try:
            mix = self.render_mix()
            _write_audio_file(output_path, mix, self.sample_rate)
            return True, f"Birleşik miks kaydedildi: {output_path.name}"
        except Exception as exc:
            return False, f"Birleştirme hatası: {exc}"

    def export_drums_only(self, output_path: Path) -> tuple[bool, str]:
        if not SOUNDFILE_AVAILABLE:
            return False, "soundfile kütüphanesi yüklü değil."
        with self._lock:
            drums = self.drum_track
            if drums is None:
                return False, "Kaydedilecek saf davul kaydı yok."
            src_lo = max(0, min(drums.frames, int(round(drums.trim_start_sec * self.sample_rate))))
            src_hi = max(src_lo, min(drums.frames, int(round(drums.trim_end_sec * self.sample_rate))))
            if src_hi <= src_lo:
                return False, "Kırpılmış davul bölgesi boş."
            out = drums.data[src_lo:src_hi].copy() * self._drums_gain
            limiter = self._limiter_enabled
        try:
            out = apply_soft_limiter(out, 0.944) if limiter else np.clip(out, -1.0, 1.0)
            _write_audio_file(output_path, out, self.sample_rate)
            return True, f"Saf davul kaydedildi: {output_path.name}"
        except Exception as exc:
            return False, f"Dışa aktarma hatası: {exc}"
