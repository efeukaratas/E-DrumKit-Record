"""USB-B MIDI listener and recorder tailored for the Alesis Nitro Max."""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from config import NITRO_MAX_NOTE_MAP, NITRO_MIDI_KEYWORDS

try:
    import mido

    MIDO_AVAILABLE = True
    MIDO_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - runtime dependency check
    mido = None  # type: ignore[assignment]
    MIDO_AVAILABLE = False
    MIDO_IMPORT_ERROR = str(exc)


@dataclass(frozen=True)
class DrumHitEvent:
    pad_id: str
    label: str
    note: int
    velocity: int
    timestamp: float


class MidiEngine:
    """Listens to the Alesis Nitro Max USB MIDI port and optionally records a .mid file."""

    TICKS_PER_BEAT = 480

    def __init__(self) -> None:
        self.hit_queue: queue.Queue[DrumHitEvent] = queue.Queue(maxsize=512)
        self._port = None
        self._port_name: Optional[str] = None
        self._lock = threading.Lock()
        self._recording = False
        self._record_t0 = 0.0
        self._record_bpm = 120
        self._recorded_events: list[tuple[float, object]] = []
        self._total_hits = 0

    @staticmethod
    def is_available() -> bool:
        return MIDO_AVAILABLE

    @staticmethod
    def list_input_ports() -> list[str]:
        if not MIDO_AVAILABLE:
            return []
        try:
            return list(mido.get_input_names())
        except Exception:
            return []

    @classmethod
    def find_nitro_max_port(cls, ports: Optional[list[str]] = None) -> Optional[str]:
        if ports is None:
            ports = cls.list_input_ports()
        for name in ports:
            low = name.lower()
            if any(k in low for k in NITRO_MIDI_KEYWORDS):
                return name
        return ports[0] if ports else None

    @property
    def connected_port(self) -> Optional[str]:
        return self._port_name

    @property
    def total_hits(self) -> int:
        with self._lock:
            return self._total_hits

    def connect(self, port_name: str) -> tuple[bool, str]:
        self.disconnect()
        if not MIDO_AVAILABLE:
            return False, f"MIDI kütüphanesi eksik (mido/python-rtmidi): {MIDO_IMPORT_ERROR}"
        if not port_name:
            return False, "MIDI portu seçilmedi."
        try:
            self._port = mido.open_input(port_name, callback=self._on_midi_message)
            self._port_name = port_name
            return True, f"MIDI bağlandı: {port_name}"
        except Exception as exc:
            self._port = None
            self._port_name = None
            return False, f"MIDI açılamadı ({port_name}): {exc}"

    def disconnect(self) -> None:
        port = self._port
        self._port = None
        self._port_name = None
        if port is not None:
            try:
                port.close()
            except Exception:
                pass

    def start_recording(self, start_time: Optional[float] = None, bpm: int = 120) -> None:
        with self._lock:
            self._record_t0 = start_time if start_time is not None else time.perf_counter()
            self._record_bpm = max(40, min(300, int(bpm)))
            self._recorded_events.clear()
            self._total_hits = 0
            self._recording = True

    def stop_recording(self, output_path: Optional[Path] = None) -> Optional[Path]:
        with self._lock:
            if not self._recording:
                return None
            self._recording = False
            events = list(self._recorded_events)
            bpm = self._record_bpm
            self._recorded_events.clear()

        if output_path is None or not events or not MIDO_AVAILABLE:
            return None

        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            mid = mido.MidiFile(type=0, ticks_per_beat=self.TICKS_PER_BEAT)
            track = mido.MidiTrack()
            mid.tracks.append(track)

            tempo = mido.bpm2tempo(bpm)
            track.append(mido.MetaMessage("track_name", name="Alesis Nitro Max", time=0))
            track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))

            last_sec = 0.0
            for t_rel, msg in events:
                t_clamped = max(last_sec, t_rel)
                dt = t_clamped - last_sec
                delta_ticks = int(round(mido.second2tick(dt, self.TICKS_PER_BEAT, tempo)))
                track.append(msg.copy(time=max(0, delta_ticks)))
                last_sec = t_clamped

            track.append(mido.MetaMessage("end_of_track", time=0))
            mid.save(str(output_path))
            return output_path
        except Exception:
            return None

    def _on_midi_message(self, msg: object) -> None:
        now = time.perf_counter()
        msg_type = getattr(msg, "type", "")

        if msg_type in ("note_on", "note_off", "control_change"):
            with self._lock:
                if self._recording and now >= self._record_t0:
                    self._recorded_events.append((now - self._record_t0, msg.copy()))
                    if msg_type == "note_on" and getattr(msg, "velocity", 0) > 0:
                        self._total_hits += 1

        if msg_type == "note_on":
            vel = int(getattr(msg, "velocity", 0))
            if vel > 0:
                note = int(getattr(msg, "note", -1))
                pad_id, label = NITRO_MAX_NOTE_MAP.get(note, ("unknown", f"Not {note}"))
                event = DrumHitEvent(
                    pad_id=pad_id,
                    label=label,
                    note=note,
                    velocity=vel,
                    timestamp=now,
                )
                try:
                    self.hit_queue.put_nowait(event)
                except queue.Full:
                    pass
