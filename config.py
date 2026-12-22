"""Alesis Nitro Max MIDI mapping, audio defaults, and UI theme constants."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys

APP_TITLE = "Nitro Max Kayıt Stüdyosu"
APP_SUBTITLE = "Alesis Nitro Max (USB-B MIDI) • BFD Player Saf Davul Kaydedici"
DEFAULT_SAMPLE_RATE = 48000
DEFAULT_CHANNELS = 2
DEFAULT_BPM = 120
DEFAULT_LATENCY_OFFSET_MS = -25

# PyInstaller --onefile (.exe) modunda kayıtları .exe dosyasının yanına kaydeder
if getattr(sys, "frozen", False):
    APP_BASE_DIR = Path(sys.executable).resolve().parent
else:
    APP_BASE_DIR = Path(__file__).resolve().parent

RECORDINGS_DIR = APP_BASE_DIR / "Kayitlar"

# Alesis Nitro Max Factory Default MIDI Note Map (Module User Guide Appendix)
NITRO_MAX_NOTE_MAP: dict[int, tuple[str, str]] = {
    36: ("kick", "Kick"),
    38: ("snare", "Snare"),
    40: ("snare", "Snare Rim"),
    48: ("tom1", "Tom 1"),
    50: ("tom1", "Tom 1 Rim"),
    45: ("tom2", "Tom 2"),
    47: ("tom2", "Tom 2 Rim"),
    43: ("tom3", "Tom 3"),
    41: ("tom3", "Tom 3 Rim"),
    42: ("hihat", "HH Kapalı"),
    23: ("hihat", "HH Yarı Açık"),
    46: ("hihat", "HH Açık"),
    44: ("hh_pedal", "HH Pedal"),
    21: ("hihat", "HH Splash"),
    49: ("crash1", "Crash 1"),
    57: ("crash2", "Crash 2"),
    51: ("ride", "Ride"),
    # Optional common GM aliases if user remaps notes in the Nitro Max module
    35: ("kick", "Kick (Alt)"),
    37: ("snare", "Cross Stick"),
    53: ("ride", "Ride Bell"),
    55: ("crash1", "Splash"),
    59: ("ride", "Ride Edge"),
}

NITRO_MIDI_KEYWORDS = ("nitro", "alesis", "max", "e-drum", "drum")
BFD_PROCESS_KEYWORDS = ("bfd player", "bfdplayer", "bfd")


@dataclass(frozen=True)
class PadSpec:
    pad_id: str
    label: str
    # Normalized coordinates (0..1) inside the drum kit canvas
    cx: float
    cy: float
    rx: float
    ry: float
    kind: str  # "drum" | "cymbal" | "pedal"
    accent: str


PAD_LAYOUT: tuple[PadSpec, ...] = (
    PadSpec("crash1", "Crash 1", 0.24, 0.20, 0.125, 0.088, "cymbal", "#fbbf24"),
    PadSpec("crash2", "Crash 2", 0.72, 0.19, 0.115, 0.082, "cymbal", "#fbbf24"),
    PadSpec("ride", "Ride", 0.84, 0.40, 0.125, 0.088, "cymbal", "#f59e0b"),
    PadSpec("hihat", "Hi-Hat", 0.14, 0.42, 0.105, 0.075, "cymbal", "#38bdf8"),
    PadSpec("tom1", "Tom 1", 0.40, 0.34, 0.082, 0.068, "drum", "#22d3ee"),
    PadSpec("tom2", "Tom 2", 0.59, 0.34, 0.082, 0.068, "drum", "#22d3ee"),
    PadSpec("tom3", "Tom 3", 0.73, 0.60, 0.092, 0.076, "drum", "#22d3ee"),
    PadSpec("snare", "Snare", 0.33, 0.59, 0.104, 0.084, "drum", "#f43f5e"),
    PadSpec("kick", "Kick", 0.51, 0.79, 0.095, 0.078, "drum", "#a855f7"),
    PadSpec("hh_pedal", "HH Pedal", 0.14, 0.77, 0.055, 0.088, "pedal", "#38bdf8"),
)

# Modern minimal dark DAW theme colors
THEME = {
    "bg": "#0e1116",
    "surface": "#151922",
    "surface_alt": "#1d222e",
    "border": "#272e3d",
    "text": "#eef1f7",
    "muted": "#8a95aa",
    "cyan": "#22d3ee",
    "blue": "#3b82f6",
    "blue_dim": "#1b2840",
    "amber": "#f59e0b",
    "amber_dim": "#332613",
    "red": "#ef4444",
    "red_hover": "#dc2626",
    "green": "#10b981",
    "green_hover": "#059669",
    "purple": "#a855f7",
    "meter_bg": "#0b0d12",
}
