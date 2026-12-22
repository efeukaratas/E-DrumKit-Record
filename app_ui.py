"""Sleek, minimal DAW-style Tkinter interface for Alesis Nitro Max + BFD Player."""

from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from audio_capture import (
    CSPA_AVAILABLE,
    SOUNDDEVICE_AVAILABLE,
    SOUNDFILE_AVAILABLE,
    AudioCaptureEngine,
    CaptureSource,
    find_running_bfd_processes,
    focus_or_launch_bfd_player,
)
from config import (
    APP_TITLE,
    DEFAULT_BPM,
    DEFAULT_SAMPLE_RATE,
    RECORDINGS_DIR,
    THEME,
)
from midi_engine import MIDO_AVAILABLE, MidiEngine
from mixer_engine import AudioMixerEngine, AudioTrack, format_time, format_time_ms, gain_to_db_str

RULER_H = 24
LANE_H = 112
HANDLE_PX = 10
ZOOM_STEPS = (1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0)


class NitroMaxApp:
    """Minimal dark DAW-style recorder, timeline editor, and MP3 mixer."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1160x660")
        self.root.minsize(980, 580)
        self.root.configure(bg=THEME["bg"])

        RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)

        self.midi = MidiEngine()
        self.capture = AudioCaptureEngine(sample_rate=DEFAULT_SAMPLE_RATE)
        self.mixer = AudioMixerEngine(sample_rate=DEFAULT_SAMPLE_RATE)

        self.sources: list[CaptureSource] = []
        self.source_by_label: dict[str, CaptureSource] = {}
        self.midi_ports: list[str] = []
        self._running_bfd: list[tuple[int, str]] = []
        self._midi_none_label = "(Kapalı — BFD Player için)"

        self._is_counting_in = False
        self._is_recording = False
        self._is_monitoring = False
        self._loading_busy = False
        self._cancel_count_in = threading.Event()

        self._current_session_dir: Optional[Path] = None
        self._current_drum_wav_path: Optional[Path] = None
        self._current_midi_path: Optional[Path] = None
        self._last_play_mode = "mix"

        # Timeline editing state
        self._selected_track = "drums"  # "backing" | "drums"
        self._zoom = 1.0
        self._scroll_frac = 0.0
        self._playhead_sec = 0.0
        self._drag_mode: Optional[str] = None  # "move" | "trim_start" | "trim_end" | "seek"
        self._drag_track: Optional[str] = None
        self._drag_start_x = 0.0
        self._drag_orig_offset = 0.0
        self._drag_orig_tstart = 0.0
        self._drag_orig_tend = 0.0
        self._drag_vis_dur = 10.0
        self._timeline_dirty = True

        # Tk Variables
        self.source_var = tk.StringVar(value="")
        self.midi_var = tk.StringVar(value=self._midi_none_label)
        self.status_var = tk.StringVar(value="Hazır")
        self.tip_var = tk.StringVar(value="")

        self.backing_name_var = tk.StringVar(value="Parça yüklenmedi")
        self.drum_name_var = tk.StringVar(value="Kayıt yok")

        self.backing_vol_var = tk.DoubleVar(value=90.0)
        self.drums_vol_var = tk.DoubleVar(value=100.0)
        self.backing_db_var = tk.StringVar(value="-0.9 dB")
        self.drums_db_var = tk.StringVar(value="0.0 dB")
        self.backing_mute_var = tk.BooleanVar(value=False)
        self.drums_mute_var = tk.BooleanVar(value=False)

        self.selected_label_var = tk.StringVar(value="Davul")
        self.offset_readout_var = tk.StringVar(value="0 ms")
        self.trim_readout_var = tk.StringVar(value="")
        self.zoom_readout_var = tk.StringVar(value="1×")
        self.hit_badge_var = tk.StringVar(value="")

        self.clock_var = tk.StringVar(value="00:00.0 / 00:00.0")
        self.count_in_var = tk.StringVar(value="4")
        self.bpm_var = tk.IntVar(value=DEFAULT_BPM)
        self.play_backing_on_rec_var = tk.BooleanVar(value=True)
        self.record_midi_var = tk.BooleanVar(value=False)
        self.limiter_var = tk.BooleanVar(value=True)

        self._setup_styles()
        self._build_ui()
        self._sync_mixer_params()
        self._update_edit_strip()
        self.refresh_devices(auto_select=True)
        self._check_dependencies_banner()

        self.root.bind("<space>", self._on_space_key)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._tick_ui()

    # ------------------------------------------------------------------ Styling
    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(".", background=THEME["bg"], foreground=THEME["text"], font=("Segoe UI", 9))
        style.configure(
            "TCombobox",
            fieldbackground=THEME["surface_alt"],
            background=THEME["surface_alt"],
            foreground=THEME["text"],
            bordercolor=THEME["border"],
            lightcolor=THEME["border"],
            darkcolor=THEME["border"],
            arrowcolor=THEME["text"],
            padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", THEME["surface_alt"])],
            selectbackground=[("readonly", THEME["surface_alt"])],
            selectforeground=[("readonly", THEME["text"])],
        )
        style.configure(
            "TSpinbox",
            fieldbackground=THEME["surface_alt"],
            background=THEME["surface_alt"],
            foreground=THEME["text"],
            bordercolor=THEME["border"],
            arrowcolor=THEME["text"],
            padding=2,
        )
        style.configure(
            "Vol.Horizontal.TScale",
            background=THEME["surface"],
            troughcolor=THEME["meter_bg"],
            bordercolor=THEME["border"],
            lightcolor=THEME["cyan"],
            darkcolor=THEME["cyan"],
        )
        style.configure(
            "Dark.Horizontal.TScrollbar",
            background=THEME["surface_alt"],
            troughcolor=THEME["meter_bg"],
            bordercolor=THEME["border"],
            arrowcolor=THEME["muted"],
        )

    def _btn(
        self,
        parent,
        text: str,
        command,
        *,
        bg: Optional[str] = None,
        fg: Optional[str] = None,
        padx: int = 10,
        pady: int = 4,
        size: int = 8,
        bold: bool = False,
        hover: Optional[str] = None,
    ) -> tk.Button:
        b_bg = bg or THEME["surface_alt"]
        b_fg = fg or THEME["text"]
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=b_bg,
            fg=b_fg,
            activebackground=hover or THEME["border"],
            activeforeground=b_fg,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            font=("Segoe UI", size, "bold" if bold else "normal"),
        )

    # ------------------------------------------------------------------ Layout
    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=THEME["bg"], padx=16, pady=12)
        outer.pack(fill=tk.BOTH, expand=True)

        self._build_topbar(outer)
        self._build_timeline_card(outer)
        self._build_edit_strip(outer)
        self._build_bottom_bar(outer)

    def _build_topbar(self, parent: tk.Frame) -> None:
        bar = tk.Frame(parent, bg=THEME["bg"])
        bar.pack(fill=tk.X, pady=(0, 10))

        # Left brand + status pill
        brand = tk.Frame(bar, bg=THEME["bg"])
        brand.pack(side=tk.LEFT)
        tk.Label(
            brand,
            text="NITRO MAX",
            bg=THEME["bg"],
            fg=THEME["text"],
            font=("Segoe UI", 13, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            brand,
            text="STÜDYO",
            bg=THEME["bg"],
            fg=THEME["cyan"],
            font=("Segoe UI", 13, "bold"),
        ).pack(side=tk.LEFT, padx=(4, 12))

        self.status_badge = tk.Label(
            brand,
            textvariable=self.status_var,
            bg=THEME["surface"],
            fg=THEME["cyan"],
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=4,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.status_badge.pack(side=tk.LEFT)

        # Right device controls
        ctrls = tk.Frame(bar, bg=THEME["bg"])
        ctrls.pack(side=tk.RIGHT)

        self.audio_dot = tk.Label(ctrls, text="●", bg=THEME["bg"], fg=THEME["muted"], font=("Segoe UI", 10))
        self.audio_dot.pack(side=tk.LEFT, padx=(0, 3))
        tk.Label(ctrls, text="Ses:", bg=THEME["bg"], fg=THEME["muted"], font=("Segoe UI", 8, "bold")).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        self.source_combo = ttk.Combobox(ctrls, textvariable=self.source_var, state="readonly", width=33)
        self.source_combo.pack(side=tk.LEFT, padx=(0, 6))
        self.source_combo.bind("<<ComboboxSelected>>", self._on_source_selected)

        self._btn(ctrls, "↻", lambda: self.refresh_devices(auto_select=True), padx=8, pady=4, size=10, bold=True).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        self.test_btn = self._btn(
            ctrls, "Test", self._toggle_monitor, fg=THEME["cyan"], padx=10, pady=5, size=8, bold=True
        )
        self.test_btn.pack(side=tk.LEFT, padx=(0, 8))

        self._btn(
            ctrls,
            "BFD Player",
            self._open_bfd_player,
            bg=THEME["surface"],
            fg=THEME["amber"],
            padx=10,
            pady=5,
            size=8,
            bold=True,
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.midi_dot = tk.Label(ctrls, text="●", bg=THEME["bg"], fg=THEME["muted"], font=("Segoe UI", 10))
        self.midi_dot.pack(side=tk.LEFT, padx=(0, 3))
        tk.Label(ctrls, text="MIDI:", bg=THEME["bg"], fg=THEME["muted"], font=("Segoe UI", 8, "bold")).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        self.midi_combo = ttk.Combobox(ctrls, textvariable=self.midi_var, state="readonly", width=21)
        self.midi_combo.pack(side=tk.LEFT)
        self.midi_combo.bind("<<ComboboxSelected>>", self._on_midi_selected)

    def _build_timeline_card(self, parent: tk.Frame) -> None:
        card = tk.Frame(
            parent,
            bg=THEME["surface"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        card.pack(fill=tk.BOTH, expand=True)

        body = tk.Frame(card, bg=THEME["surface"])
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(0, minsize=220)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        # Left track headers column
        headers = tk.Frame(body, bg=THEME["surface"], width=220)
        headers.grid(row=0, column=0, sticky="nsew")
        headers.grid_propagate(False)

        # Ruler spacer
        tk.Frame(
            headers,
            bg=THEME["bg"],
            height=RULER_H,
            highlightthickness=0,
        ).pack(fill=tk.X)
        tk.Frame(headers, bg=THEME["border"], height=1).pack(fill=tk.X)

        self.backing_hdr = self._build_track_header(
            headers,
            which="backing",
            title="ŞARKI",
            subtitle="Davulsuz Parça",
            accent=THEME["blue"],
            name_var=self.backing_name_var,
            vol_var=self.backing_vol_var,
            db_var=self.backing_db_var,
            mute_var=self.backing_mute_var,
            load_cmd=self._choose_backing_track,
            clear_cmd=self._clear_backing_track,
            load_text="Yükle",
        )
        tk.Frame(headers, bg=THEME["border"], height=1).pack(fill=tk.X)
        self.drum_hdr = self._build_track_header(
            headers,
            which="drums",
            title="DAVUL",
            subtitle="Saf Davul Kaydı",
            accent=THEME["amber"],
            name_var=self.drum_name_var,
            vol_var=self.drums_vol_var,
            db_var=self.drums_db_var,
            mute_var=self.drums_mute_var,
            load_cmd=self._choose_drum_track,
            clear_cmd=self._clear_drum_track,
            load_text="Yükle",
        )

        # Subtle vertical divider
        tk.Frame(body, bg=THEME["border"], width=1).grid(row=0, column=0, sticky="nse")

        # Right interactive timeline canvas + horizontal scrollbar
        tl_wrap = tk.Frame(body, bg=THEME["meter_bg"])
        tl_wrap.grid(row=0, column=1, sticky="nsew")
        tl_wrap.rowconfigure(0, weight=1)
        tl_wrap.columnconfigure(0, weight=1)

        self.tl_canvas = tk.Canvas(
            tl_wrap,
            bg=THEME["meter_bg"],
            highlightthickness=0,
            bd=0,
            height=RULER_H + LANE_H * 2 + 24,
        )
        self.tl_canvas.grid(row=0, column=0, sticky="nsew")
        self.tl_canvas.bind("<Configure>", lambda _e: self._mark_timeline_dirty())
        self.tl_canvas.bind("<Button-1>", self._on_tl_press)
        self.tl_canvas.bind("<B1-Motion>", self._on_tl_drag)
        self.tl_canvas.bind("<ButtonRelease-1>", self._on_tl_release)
        self.tl_canvas.bind("<Motion>", self._on_tl_hover)
        self.tl_canvas.bind("<MouseWheel>", self._on_tl_wheel)

        self.h_scroll = ttk.Scrollbar(
            tl_wrap,
            orient=tk.HORIZONTAL,
            command=self._on_scrollbar,
            style="Dark.Horizontal.TScrollbar",
        )
        self.h_scroll.grid(row=1, column=0, sticky="ew")

        # Thin contextual status strip at bottom of card
        tip_bar = tk.Frame(card, bg=THEME["bg"], padx=12, pady=5)
        tip_bar.pack(fill=tk.X)
        tk.Label(
            tip_bar,
            textvariable=self.tip_var,
            bg=THEME["bg"],
            fg=THEME["muted"],
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        tk.Label(
            tip_bar,
            textvariable=self.hit_badge_var,
            bg=THEME["bg"],
            fg=THEME["cyan"],
            font=("Consolas", 8),
            anchor="e",
        ).pack(side=tk.RIGHT)

    def _build_track_header(
        self,
        parent: tk.Frame,
        *,
        which: str,
        title: str,
        subtitle: str,
        accent: str,
        name_var: tk.StringVar,
        vol_var: tk.DoubleVar,
        db_var: tk.StringVar,
        mute_var: tk.BooleanVar,
        load_cmd,
        clear_cmd,
        load_text: str,
    ) -> tk.Frame:
        box = tk.Frame(parent, bg=THEME["surface"], padx=12, pady=10, highlightthickness=2, highlightbackground=THEME["surface"])
        box.pack(fill=tk.BOTH, expand=True)
        box.bind("<Button-1>", lambda _e, w=which: self._select_track(w))

        top = tk.Frame(box, bg=THEME["surface"])
        top.pack(fill=tk.X)
        top.bind("<Button-1>", lambda _e, w=which: self._select_track(w))

        dot = tk.Label(top, text="●", bg=THEME["surface"], fg=accent, font=("Segoe UI", 10))
        dot.pack(side=tk.LEFT, padx=(0, 5))
        lbl = tk.Label(top, text=title, bg=THEME["surface"], fg=THEME["text"], font=("Segoe UI", 9, "bold"))
        lbl.pack(side=tk.LEFT)
        lbl.bind("<Button-1>", lambda _e, w=which: self._select_track(w))

        self._btn(top, "✕", clear_cmd, bg=THEME["surface"], fg=THEME["muted"], padx=5, pady=1, size=8).pack(
            side=tk.RIGHT, padx=(3, 0)
        )
        self._btn(
            top,
            load_text,
            load_cmd,
            bg=accent,
            fg="#0b0e13" if which == "drums" else "#ffffff",
            padx=8,
            pady=2,
            size=8,
            bold=True,
            hover=THEME["border"],
        ).pack(side=tk.RIGHT)

        name_lbl = tk.Label(
            box,
            textvariable=name_var,
            bg=THEME["surface"],
            fg=THEME["muted"],
            font=("Segoe UI", 8),
            anchor="w",
        )
        name_lbl.pack(fill=tk.X, pady=(6, 8))
        name_lbl.bind("<Button-1>", lambda _e, w=which: self._select_track(w))

        vol_row = tk.Frame(box, bg=THEME["surface"])
        vol_row.pack(fill=tk.X)
        tk.Label(vol_row, text="Ses", bg=THEME["surface"], fg=THEME["muted"], font=("Segoe UI", 7)).pack(side=tk.LEFT)
        tk.Checkbutton(
            vol_row,
            text="Sessiz",
            variable=mute_var,
            command=self._sync_mixer_params,
            bg=THEME["surface"],
            fg=THEME["muted"],
            selectcolor=THEME["meter_bg"],
            activebackground=THEME["surface"],
            activeforeground=THEME["text"],
            font=("Segoe UI", 7),
        ).pack(side=tk.RIGHT)
        tk.Label(vol_row, textvariable=db_var, bg=THEME["surface"], fg=THEME["text"], font=("Consolas", 7)).pack(
            side=tk.RIGHT, padx=(0, 6)
        )

        ttk.Scale(
            box,
            from_=0,
            to=150,
            variable=vol_var,
            command=lambda _v: self._sync_mixer_params(),
            style="Vol.Horizontal.TScale",
        ).pack(fill=tk.X, pady=(2, 0))

        sub_lbl = tk.Label(box, text=subtitle, bg=THEME["surface"], fg="#4f596d", font=("Segoe UI", 7), anchor="w")
        sub_lbl.pack(fill=tk.X, pady=(4, 0))
        return box

    def _build_edit_strip(self, parent: tk.Frame) -> None:
        strip = tk.Frame(
            parent,
            bg=THEME["surface"],
            padx=12,
            pady=8,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        strip.pack(fill=tk.X, pady=(8, 10))

        # Active track pill
        self.sel_pill = tk.Label(
            strip,
            textvariable=self.selected_label_var,
            bg=THEME["amber_dim"],
            fg=THEME["amber"],
            font=("Segoe UI", 8, "bold"),
            padx=10,
            pady=3,
        )
        self.sel_pill.pack(side=tk.LEFT, padx=(0, 12))

        # Shift / Nudge controls
        tk.Label(strip, text="Kaydır:", bg=THEME["surface"], fg=THEME["muted"], font=("Segoe UI", 8, "bold")).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self._btn(strip, "−100", lambda: self._nudge_selected(-100), padx=7, pady=3, size=8).pack(side=tk.LEFT, padx=1)
        self._btn(strip, "−10", lambda: self._nudge_selected(-10), padx=7, pady=3, size=8).pack(side=tk.LEFT, padx=1)
        tk.Label(
            strip,
            textvariable=self.offset_readout_var,
            bg=THEME["meter_bg"],
            fg=THEME["cyan"],
            font=("Consolas", 8, "bold"),
            width=10,
            pady=3,
        ).pack(side=tk.LEFT, padx=4)
        self._btn(strip, "+10", lambda: self._nudge_selected(10), padx=7, pady=3, size=8).pack(side=tk.LEFT, padx=1)
        self._btn(strip, "+100", lambda: self._nudge_selected(100), padx=7, pady=3, size=8).pack(side=tk.LEFT, padx=1)

        tk.Frame(strip, bg=THEME["border"], width=1, height=20).pack(side=tk.LEFT, padx=12)

        # Trim controls
        tk.Label(strip, text="Kırp:", bg=THEME["surface"], fg=THEME["muted"], font=("Segoe UI", 8, "bold")).pack(
            side=tk.LEFT, padx=(0, 6)
        )
        self._btn(strip, "Başı Kırp", lambda: self._trim_selected_at_playhead("start"), padx=9, pady=3, size=8).pack(
            side=tk.LEFT, padx=2
        )
        self._btn(strip, "Sonu Kırp", lambda: self._trim_selected_at_playhead("end"), padx=9, pady=3, size=8).pack(
            side=tk.LEFT, padx=2
        )
        self._btn(strip, "Sıfırla", self._reset_selected_edits, fg=THEME["muted"], padx=8, pady=3, size=8).pack(
            side=tk.LEFT, padx=2
        )
        tk.Label(
            strip,
            textvariable=self.trim_readout_var,
            bg=THEME["surface"],
            fg=THEME["muted"],
            font=("Consolas", 7),
        ).pack(side=tk.LEFT, padx=(8, 0))

        # Zoom controls on right
        z_box = tk.Frame(strip, bg=THEME["surface"])
        z_box.pack(side=tk.RIGHT)
        tk.Label(
            z_box,
            text="Sürükle: kaydır • Kenar: kırp",
            bg=THEME["surface"],
            fg="#5c667a",
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(0, 12))
        tk.Label(z_box, text="Zoom:", bg=THEME["surface"], fg=THEME["muted"], font=("Segoe UI", 8)).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        self._btn(z_box, "−", lambda: self._step_zoom(-1), padx=7, pady=2, size=9, bold=True).pack(side=tk.LEFT)
        tk.Label(
            z_box,
            textvariable=self.zoom_readout_var,
            bg=THEME["meter_bg"],
            fg=THEME["text"],
            font=("Consolas", 8, "bold"),
            width=4,
            pady=3,
        ).pack(side=tk.LEFT, padx=3)
        self._btn(z_box, "+", lambda: self._step_zoom(1), padx=7, pady=2, size=9, bold=True).pack(side=tk.LEFT)

    def _build_bottom_bar(self, parent: tk.Frame) -> None:
        bar = tk.Frame(
            parent,
            bg=THEME["surface"],
            padx=14,
            pady=11,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        bar.pack(fill=tk.X)

        # Left: Transport + clock + mini VU
        left = tk.Frame(bar, bg=THEME["surface"])
        left.pack(side=tk.LEFT)

        self.rec_btn = self._btn(
            left,
            "●  KAYIT",
            self._toggle_recording,
            bg=THEME["red"],
            fg="#ffffff",
            hover=THEME["red_hover"],
            padx=16,
            pady=8,
            size=9,
            bold=True,
        )
        self.rec_btn.pack(side=tk.LEFT, padx=(0, 6))

        self.play_mix_btn = self._btn(
            left,
            "▶  Miks",
            lambda: self._toggle_playback("mix"),
            padx=12,
            pady=8,
            size=9,
            bold=True,
        )
        self.play_mix_btn.pack(side=tk.LEFT, padx=(0, 5))

        self.play_drums_btn = self._btn(
            left,
            "▶  Davul",
            lambda: self._toggle_playback("drums"),
            fg=THEME["amber"],
            padx=11,
            pady=8,
            size=9,
            bold=True,
        )
        self.play_drums_btn.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(
            left,
            textvariable=self.clock_var,
            bg=THEME["meter_bg"],
            fg=THEME["cyan"],
            font=("Consolas", 11, "bold"),
            padx=10,
            pady=6,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        ).pack(side=tk.LEFT, padx=(0, 10))

        self.meter_canvas = tk.Canvas(
            left,
            bg=THEME["meter_bg"],
            width=96,
            height=22,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.meter_canvas.pack(side=tk.LEFT, padx=(0, 4))
        self.clip_dot = tk.Label(left, text="CLIP", bg=THEME["surface_alt"], fg=THEME["muted"], font=("Segoe UI", 6, "bold"), padx=4, pady=2)
        self.clip_dot.pack(side=tk.LEFT, padx=(0, 12))

        # Center: Compact record options
        opts = tk.Frame(bar, bg=THEME["surface"])
        opts.pack(side=tk.LEFT)
        tk.Label(opts, text="Sayım:", bg=THEME["surface"], fg=THEME["muted"], font=("Segoe UI", 8)).pack(side=tk.LEFT)
        ttk.Combobox(opts, textvariable=self.count_in_var, values=("0", "4", "8"), state="readonly", width=3).pack(
            side=tk.LEFT, padx=(3, 8)
        )
        tk.Label(opts, text="BPM:", bg=THEME["surface"], fg=THEME["muted"], font=("Segoe UI", 8)).pack(side=tk.LEFT)
        ttk.Spinbox(opts, from_=40, to=260, textvariable=self.bpm_var, width=4).pack(side=tk.LEFT, padx=(3, 8))
        tk.Checkbutton(
            opts,
            text="Parçayı çal",
            variable=self.play_backing_on_rec_var,
            bg=THEME["surface"],
            fg=THEME["text"],
            selectcolor=THEME["meter_bg"],
            activebackground=THEME["surface"],
            activeforeground=THEME["text"],
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(0, 4))
        tk.Checkbutton(
            opts,
            text="Limiter",
            variable=self.limiter_var,
            command=self._sync_mixer_params,
            bg=THEME["surface"],
            fg=THEME["text"],
            selectcolor=THEME["meter_bg"],
            activebackground=THEME["surface"],
            activeforeground=THEME["text"],
            font=("Segoe UI", 8),
        ).pack(side=tk.LEFT)

        # Right: MP3 Export CTAs
        right = tk.Frame(bar, bg=THEME["surface"])
        right.pack(side=tk.RIGHT)

        self._btn(
            right,
            "Klasör",
            self._open_recordings_folder,
            fg=THEME["muted"],
            padx=9,
            pady=8,
            size=8,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        self._btn(
            right,
            "Birleştir & MP3 Kaydet",
            self._export_mix_dialog,
            bg=THEME["green"],
            fg="#07130e",
            hover=THEME["green_hover"],
            padx=15,
            pady=8,
            size=9,
            bold=True,
        ).pack(side=tk.RIGHT, padx=(6, 0))

        self._btn(
            right,
            "Saf Davul MP3",
            self._export_drums_dialog,
            fg=THEME["amber"],
            padx=11,
            pady=8,
            size=8,
            bold=True,
        ).pack(side=tk.RIGHT)

    # ------------------------------------------------------------------ Devices
    def _check_dependencies_banner(self) -> None:
        missing = []
        if not SOUNDFILE_AVAILABLE:
            missing.append("soundfile")
        if not SOUNDDEVICE_AVAILABLE:
            missing.append("sounddevice")
        if not MIDO_AVAILABLE:
            missing.append("mido/python-rtmidi")
        if not CSPA_AVAILABLE:
            missing.append("capture-system-or-process-audio")
        if missing:
            self._set_status("Eksik Paket", THEME["amber"])
            self.tip_var.set("⚠ Eksik paket: " + ", ".join(missing))

    def refresh_devices(self, auto_select: bool = False) -> None:
        self._running_bfd = find_running_bfd_processes()

        prev_id = None
        if self.source_var.get() in self.source_by_label:
            prev_id = self.source_by_label[self.source_var.get()].source_id

        self.sources = AudioCaptureEngine.list_sources()
        self.source_by_label = {s.label: s for s in self.sources}
        labels = [s.label for s in self.sources]
        self.source_combo["values"] = labels if labels else ["(Ses kaynağı bulunamadı)"]

        if self.sources:
            chosen = None
            if not auto_select and prev_id:
                chosen = next((s for s in self.sources if s.source_id == prev_id), None)
            if chosen is None:
                chosen = AudioCaptureEngine.pick_preferred_source(self.sources)
            if chosen is not None:
                self.source_var.set(chosen.label)
            self._update_source_tip()
        else:
            self.source_var.set("(Ses kaynağı bulunamadı)")
            self.audio_dot.configure(fg=THEME["red"])
            self.tip_var.set("⚠ Ses kaynağı bulunamadı. BFD Player'ı açıp '↻' butonuna basın.")

        self.midi_ports = MidiEngine.list_input_ports()
        combo_values = [self._midi_none_label] + self.midi_ports
        self.midi_combo["values"] = combo_values
        prev_midi = self.midi_var.get()
        target_midi = prev_midi if (not auto_select and prev_midi in combo_values) else self._midi_none_label
        self.midi_var.set(target_midi)
        self._apply_midi_selection(target_midi)

    def _apply_midi_selection(self, port: str) -> None:
        if port == self._midi_none_label or not port:
            self.midi.disconnect()
            self.record_midi_var.set(False)
            self.midi_dot.configure(fg=THEME["green"] if self._running_bfd else THEME["muted"])
            self.hit_badge_var.set("")
            return
        if port in self.midi_ports:
            ok, _msg = self.midi.connect(port)
            self.midi_dot.configure(fg=THEME["green"] if ok else THEME["red"])
            self.record_midi_var.set(ok)
            if not ok:
                self.tip_var.set("⚠ MIDI meşgul — BFD Player açıkken MIDI 'Kapalı' kalmalıdır (veya loopMIDI kullanın).")

    def _on_midi_selected(self, _event=None) -> None:
        self._apply_midi_selection(self.midi_var.get())

    def _on_source_selected(self, _event=None) -> None:
        if self._is_monitoring:
            self._stop_monitor()
        self._update_source_tip()

    def _selected_source(self) -> Optional[CaptureSource]:
        return self.source_by_label.get(self.source_var.get())

    def _open_bfd_player(self) -> None:
        ok, msg = focus_or_launch_bfd_player()
        self.tip_var.set(("✓ " if ok else "ℹ ") + msg)

    def _update_source_tip(self) -> None:
        src = self._selected_source()
        has_bfd_session = any(s.is_bfd for s in self.sources)
        if src is not None and src.mode == "process" and src.is_bfd:
            self.audio_dot.configure(fg=THEME["green"] if src.active_audio else THEME["amber"])
            self.tip_var.set("✓ BFD Player izole hazır — davulsuz parça saf davula karışmaz. Kit seçmek için 'BFD Player' butonuna tıklayın.")
        elif self._running_bfd and not has_bfd_session:
            pids = ", ".join(str(p) for p, _ in self._running_bfd)
            self.audio_dot.configure(fg=THEME["amber"])
            self.tip_var.set(
                f"⚠ BFD Player açık (PID {pids}) ama ses listesinde yok: Audio ayarı 'Windows Audio (Shared)' olmalı."
            )
        elif not self._running_bfd and not has_bfd_session:
            self.audio_dot.configure(fg=THEME["amber"])
            self.tip_var.set("ℹ BFD Player'ı açın (Windows Audio Shared), bir davula vurun ve '↻' butonuna basın.")
        elif src is not None and src.mode == "system":
            self.audio_dot.configure(fg=THEME["amber"])
            self.tip_var.set("⚠ Sistem loopback seçili — kayıtta şarkı çalarsanız davula karışır.")
        elif src is not None:
            self.audio_dot.configure(fg=THEME["cyan"])
            self.tip_var.set(f"ℹ Kaynak: {src.app_name or src.label}")

    def _toggle_monitor(self) -> None:
        if self._is_recording or self._is_counting_in:
            return
        if self._is_monitoring:
            self._stop_monitor()
            return
        src = self._selected_source()
        if src is None:
            messagebox.showwarning("Ses Kaynağı Yok", "Önce bir ses kaynağı seçin.")
            return
        ok, msg = self.capture.start_monitor(src)
        if not ok:
            messagebox.showerror("Test Hatası", msg)
            return
        self._is_monitoring = True
        self.test_btn.configure(text="■ Durdur", bg=THEME["cyan"], fg="#0b1318")
        self._set_status("Test Dinleniyor", THEME["cyan"])

    def _stop_monitor(self) -> None:
        if not self._is_monitoring:
            return
        self._is_monitoring = False
        self.capture.stop_recording()
        self.test_btn.configure(text="Test", bg=THEME["surface_alt"], fg=THEME["cyan"])
        if not self._is_recording:
            self._set_status("Hazır", THEME["cyan"])

    # ------------------------------------------------------------------ Tracks
    def _select_track(self, which: str) -> None:
        self._selected_track = which
        self.backing_hdr.configure(
            highlightbackground=THEME["blue"] if which == "backing" else THEME["surface"]
        )
        self.drum_hdr.configure(
            highlightbackground=THEME["amber"] if which == "drums" else THEME["surface"]
        )
        self._update_edit_strip()
        self._mark_timeline_dirty()

    def _choose_backing_track(self) -> None:
        if self._loading_busy or self._is_recording:
            return
        p = filedialog.askopenfilename(
            title="Davulsuz Şarkı Seç",
            filetypes=[("Ses Dosyaları", "*.mp3 *.wav *.flac *.ogg *.aiff"), ("Tüm Dosyalar", "*.*")],
        )
        if p:
            self._load_audio_async(Path(p), is_backing=True)

    def _choose_drum_track(self) -> None:
        if self._loading_busy or self._is_recording:
            return
        p = filedialog.askopenfilename(
            title="Saf Davul Kaydı Seç",
            filetypes=[("Ses Dosyaları", "*.wav *.mp3 *.flac *.ogg"), ("Tüm Dosyalar", "*.*")],
        )
        if p:
            self._load_audio_async(Path(p), is_backing=False)

    def _load_audio_async(self, path: Path, is_backing: bool) -> None:
        self._loading_busy = True
        self._set_status("Yükleniyor...", THEME["cyan"])

        def worker() -> None:
            try:
                track = self.mixer.load_backing_track(path) if is_backing else self.mixer.load_drum_track(path)
                err = ""
            except Exception as exc:
                track = None
                err = str(exc)

            def finish() -> None:
                self._loading_busy = False
                if err or track is None:
                    self._set_status("Hata", THEME["red"])
                    messagebox.showerror("Dosya Yüklenemedi", f"{path.name}\n\n{err}")
                    return
                short = path.name if len(path.name) <= 24 else path.name[:21] + "..."
                info = f"{short}  ({format_time(track.duration)})"
                if is_backing:
                    self.backing_name_var.set(info)
                    self._select_track("backing")
                else:
                    self.drum_name_var.set(info)
                    self._current_drum_wav_path = path
                    self._select_track("drums")
                self._set_status("Hazır", THEME["green"])
                self._mark_timeline_dirty()

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _clear_backing_track(self) -> None:
        if self._is_recording:
            return
        self.mixer.clear_backing_track()
        self.backing_name_var.set("Parça yüklenmedi")
        self._update_edit_strip()
        self._mark_timeline_dirty()

    def _clear_drum_track(self) -> None:
        if self._is_recording:
            return
        self.mixer.clear_drum_track()
        self._current_drum_wav_path = None
        self.drum_name_var.set("Kayıt yok")
        self._update_edit_strip()
        self._mark_timeline_dirty()

    # ------------------------------------------------------------------ Editing (Shift / Trim / Zoom)
    def _nudge_selected(self, delta_ms: float) -> None:
        self.mixer.nudge_track(self._selected_track, delta_ms)
        self._update_edit_strip()
        self._mark_timeline_dirty()

    def _trim_selected_at_playhead(self, edge: str) -> None:
        changed = self.mixer.trim_track_edge_at(self._selected_track, edge, self._playhead_sec)
        if not changed:
            self.tip_var.set("ℹ Önce dalga formu üzerinde kırpmak istediğiniz noktaya tıklayarak imleci konumlandırın.")
        self._update_edit_strip()
        self._mark_timeline_dirty()

    def _reset_selected_edits(self) -> None:
        self.mixer.reset_track_edits(self._selected_track)
        self._update_edit_strip()
        self._mark_timeline_dirty()

    def _update_edit_strip(self) -> None:
        is_b = self._selected_track == "backing"
        self.selected_label_var.set("Seçili: Şarkı" if is_b else "Seçili: Davul")
        self.sel_pill.configure(
            bg=THEME["blue_dim"] if is_b else THEME["amber_dim"],
            fg=THEME["blue"] if is_b else THEME["amber"],
        )
        tr = self.mixer.get_track(self._selected_track)
        if tr is None:
            self.offset_readout_var.set("0 ms")
            self.trim_readout_var.set("")
            return
        ms = int(round(tr.offset_sec * 1000.0))
        sign = "+" if ms > 0 else ""
        self.offset_readout_var.set(f"{sign}{ms} ms")
        self.trim_readout_var.set(
            f"[{format_time_ms(tr.trim_start_sec)} – {format_time_ms(tr.trim_end_sec)}]"
        )

    def _timeline_span(self) -> float:
        dur = self.mixer.total_duration("mix")
        return max(10.0, dur * 1.06)

    def _visible_window(self) -> tuple[float, float, float]:
        span = self._timeline_span()
        vis = span / self._zoom
        max_start = max(0.0, span - vis)
        start = max(0.0, min(max_start, self._scroll_frac * span))
        self._scroll_frac = start / span if span > 0 else 0.0
        return span, start, vis

    def _sec_to_x(self, sec: float, w: float) -> float:
        _span, start, vis = self._visible_window()
        return ((sec - start) / max(0.001, vis)) * w

    def _x_to_sec(self, x: float, w: float) -> float:
        _span, start, vis = self._visible_window()
        return start + (x / max(1.0, w)) * vis

    def _step_zoom(self, direction: int) -> None:
        idx = min(range(len(ZOOM_STEPS)), key=lambda i: abs(ZOOM_STEPS[i] - self._zoom))
        new_idx = max(0, min(len(ZOOM_STEPS) - 1, idx + direction))
        self._set_zoom(ZOOM_STEPS[new_idx], anchor_sec=self._playhead_sec)

    def _set_zoom(self, new_zoom: float, anchor_sec: Optional[float] = None) -> None:
        span, old_start, old_vis = self._visible_window()
        if anchor_sec is None:
            anchor_sec = old_start + old_vis * 0.5
        rel = (anchor_sec - old_start) / max(0.001, old_vis)
        rel = max(0.0, min(1.0, rel))
        self._zoom = max(1.0, min(16.0, float(new_zoom)))
        new_vis = span / self._zoom
        new_start = max(0.0, min(max(0.0, span - new_vis), anchor_sec - rel * new_vis))
        self._scroll_frac = new_start / span if span > 0 else 0.0
        z_txt = f"{int(self._zoom)}×" if abs(self._zoom - round(self._zoom)) < 0.05 else f"{self._zoom:.1f}×"
        self.zoom_readout_var.set(z_txt)
        self._mark_timeline_dirty()

    def _on_tl_wheel(self, event: tk.Event) -> None:
        w = max(1, self.tl_canvas.winfo_width())
        anchor = self._x_to_sec(event.x, w)
        factor = 1.25 if event.delta > 0 else 0.8
        self._set_zoom(self._zoom * factor, anchor_sec=anchor)

    def _on_scrollbar(self, *args) -> None:
        span, start, vis = self._visible_window()
        if args[0] == "moveto":
            self._scroll_frac = max(0.0, min(max(0.0, 1.0 - vis / span), float(args[1])))
        elif args[0] == "scroll":
            step = (vis / span) * (0.12 if args[2] == "units" else 0.75)
            delta = step * int(args[1])
            self._scroll_frac = max(0.0, min(max(0.0, 1.0 - vis / span), self._scroll_frac + delta))
        self._mark_timeline_dirty()

    def _lane_geom(self) -> tuple[float, float, float]:
        h = max(RULER_H + 120, self.tl_canvas.winfo_height())
        usable = h - RULER_H
        lane_h = usable / 2.0
        return RULER_H, lane_h, RULER_H + lane_h

    def _hit_test(self, x: float, y: float) -> tuple[str, Optional[str]]:
        if y < RULER_H:
            return "seek", None
        w = max(1, self.tl_canvas.winfo_width())
        _top, _lh, split_y = self._lane_geom()
        which = "backing" if y < split_y else "drums"
        tr = self.mixer.get_track(which)
        if tr is None:
            return "seek", which
        x0 = self._sec_to_x(tr.timeline_start, w)
        x1 = self._sec_to_x(tr.timeline_end, w)
        if abs(x - x0) <= HANDLE_PX:
            return "trim_start", which
        if abs(x - x1) <= HANDLE_PX:
            return "trim_end", which
        if x0 <= x <= x1:
            return "move", which
        return "seek", which

    def _on_tl_hover(self, event: tk.Event) -> None:
        mode, _which = self._hit_test(event.x, event.y)
        if mode in ("trim_start", "trim_end"):
            self.tl_canvas.configure(cursor="sb_h_double_arrow")
        elif mode == "move":
            self.tl_canvas.configure(cursor="fleur")
        else:
            self.tl_canvas.configure(cursor="arrow")

    def _on_tl_press(self, event: tk.Event) -> None:
        if self._is_recording:
            return
        w = max(1, self.tl_canvas.winfo_width())
        mode, which = self._hit_test(event.x, event.y)
        if which is not None:
            self._select_track(which)

        _span, _start, vis = self._visible_window()
        self._drag_mode = mode
        self._drag_track = which
        self._drag_start_x = float(event.x)
        self._drag_vis_dur = vis

        if mode == "seek":
            sec = max(0.0, self._x_to_sec(event.x, w))
            self._playhead_sec = sec
            if self.mixer.is_playing:
                self.mixer.seek(sec)
            self._update_playhead_line()
        elif which is not None:
            tr = self.mixer.get_track(which)
            if tr is not None:
                self._drag_orig_offset = tr.offset_sec
                self._drag_orig_tstart = tr.trim_start_sec
                self._drag_orig_tend = tr.trim_end_sec

    def _on_tl_drag(self, event: tk.Event) -> None:
        if self._is_recording or not self._drag_mode:
            return
        w = max(1, self.tl_canvas.winfo_width())
        if self._drag_mode == "seek":
            sec = max(0.0, self._x_to_sec(event.x, w))
            self._playhead_sec = sec
            if self.mixer.is_playing:
                self.mixer.seek(sec)
            self._update_playhead_line()
            return

        which = self._drag_track
        if not which:
            return
        tr = self.mixer.get_track(which)
        if tr is None:
            return
        dt = ((float(event.x) - self._drag_start_x) / w) * self._drag_vis_dur

        if self._drag_mode == "move":
            self.mixer.set_track_edits(which, offset_sec=self._drag_orig_offset + dt)
        elif self._drag_mode == "trim_start":
            new_start = max(0.0, min(self._drag_orig_tend - 0.05, self._drag_orig_tstart + dt))
            actual_dt = new_start - self._drag_orig_tstart
            self.mixer.set_track_edits(
                which,
                trim_start_sec=new_start,
                offset_sec=self._drag_orig_offset + actual_dt,
            )
        elif self._drag_mode == "trim_end":
            new_end = max(self._drag_orig_tstart + 0.05, min(tr.duration, self._drag_orig_tend + dt))
            self.mixer.set_track_edits(which, trim_end_sec=new_end)

        self._update_edit_strip()
        self._mark_timeline_dirty()

    def _on_tl_release(self, _event: tk.Event) -> None:
        self._drag_mode = None
        self._drag_track = None

    # ------------------------------------------------------------------ Recording
    def _toggle_recording(self) -> None:
        if self._is_counting_in:
            self._cancel_count_in.set()
            self._is_counting_in = False
            self._restore_idle_rec_btn()
            return
        if self._is_recording:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self) -> None:
        if self._loading_busy:
            return
        if self._is_monitoring:
            self._stop_monitor()
        src = self._selected_source()
        if src is None:
            messagebox.showwarning("Ses Kaynağı Yok", "Önce bir ses kaynağı (BFD Player) seçin.")
            return
        if src.mode == "system" and self.play_backing_on_rec_var.get() and self.mixer.backing_track is not None:
            if not messagebox.askyesno(
                "Loopback Uyarısı",
                "Sistem Loopback seçiliyken şarkı çalarsanız şarkı da davula karışır.\nYine de devam edilsin mi?",
            ):
                return

        self.mixer.stop_playback()
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        session_dir = RECORDINGS_DIR / stamp
        session_dir.mkdir(parents=True, exist_ok=True)
        drum_wav_path = session_dir / "saf_davul.wav"
        midi_path = session_dir / "performans.mid" if self.record_midi_var.get() else None
        self._current_session_dir = session_dir
        self._current_drum_wav_path = drum_wav_path
        self._current_midi_path = midi_path

        try:
            count_beats = int(self.count_in_var.get())
        except Exception:
            count_beats = 0
        try:
            bpm = max(40, min(260, int(self.bpm_var.get())))
        except Exception:
            bpm = DEFAULT_BPM

        play_backing = self.play_backing_on_rec_var.get() and self.mixer.backing_track is not None
        self._cancel_count_in.clear()
        self.rec_btn.configure(text="■  DURDUR", bg=THEME["surface_alt"])

        def launch_worker() -> None:
            if count_beats > 0:
                self._is_counting_in = True
                ok_ci = self.mixer.play_count_in(
                    count_beats,
                    bpm,
                    self._cancel_count_in,
                    on_beat=lambda r: self.root.after(0, lambda rem=r: self._set_status(f"Sayım: {rem}", THEME["amber"])),
                )
                self._is_counting_in = False
                if not ok_ci:
                    self.root.after(0, self._restore_idle_rec_btn)
                    return

            t0 = time.perf_counter()
            ok, msg = self.capture.start_recording(src, drum_wav_path)
            if not ok:
                self.root.after(0, lambda m=msg: self._on_record_start_failed(m))
                return
            if midi_path is not None and self.midi.connected_port is not None:
                self.midi.start_recording(start_time=t0, bpm=bpm)
            if play_backing:
                self.mixer.start_playback(mode="backing", start_sec=0.0)

            def on_started() -> None:
                self._is_recording = True
                self._set_status("● KAYITTA", THEME["red"])
                self.rec_btn.configure(text="■  DURDUR", bg=THEME["red_hover"])
                self.play_mix_btn.configure(state=tk.DISABLED)
                self.play_drums_btn.configure(state=tk.DISABLED)

            self.root.after(0, on_started)

        threading.Thread(target=launch_worker, daemon=True).start()

    def _restore_idle_rec_btn(self) -> None:
        self.rec_btn.configure(text="●  KAYIT", bg=THEME["red"])
        self.play_mix_btn.configure(state=tk.NORMAL)
        self.play_drums_btn.configure(state=tk.NORMAL)
        self._set_status("Hazır", THEME["cyan"])

    def _on_record_start_failed(self, msg: str) -> None:
        self._is_recording = False
        self._restore_idle_rec_btn()
        self._set_status("Kayıt Hatası", THEME["red"])
        messagebox.showerror("Kayıt Başlatılamadı", msg)

    def _stop_recording(self) -> None:
        self._is_recording = False
        self._set_status("Kaydediliyor...", THEME["amber"])
        self.mixer.stop_playback()
        midi_out = self._current_midi_path

        def stop_worker() -> None:
            saved_wav, frames, _sr, err = self.capture.stop_recording()
            saved_mid = self.midi.stop_recording(midi_out)
            loaded = None
            load_err = ""
            if saved_wav is not None and saved_wav.exists() and frames > 0:
                try:
                    loaded = self.mixer.load_drum_track(saved_wav)
                except Exception as exc:
                    load_err = str(exc)

            def finish() -> None:
                self._restore_idle_rec_btn()
                if err:
                    self._set_status("Hata", THEME["red"])
                    messagebox.showerror("Yakalama Hatası", err)
                    return
                if loaded is not None and saved_wav is not None:
                    tag = " + MIDI" if saved_mid is not None else ""
                    self.drum_name_var.set(f"{saved_wav.parent.name} ({format_time(loaded.duration)}{tag})")
                    self._select_track("drums")
                    self._set_status("Kayıt Hazır", THEME["green"])
                    self._mark_timeline_dirty()
                else:
                    self._set_status("Boş Kayıt", THEME["amber"])
                    messagebox.showwarning(
                        "Ses Kaydedilemedi",
                        load_err or "Seçilen kaynaktan ses alınamadı. BFD Player'ın çaldığından emin olun.",
                    )

            self.root.after(0, finish)

        threading.Thread(target=stop_worker, daemon=True).start()

    # ------------------------------------------------------------------ Playback & Mix
    def _sync_mixer_params(self) -> None:
        b_gain = float(self.backing_vol_var.get()) / 100.0
        d_gain = float(self.drums_vol_var.get()) / 100.0
        self.backing_db_var.set("SESSİZ" if self.backing_mute_var.get() else gain_to_db_str(b_gain))
        self.drums_db_var.set("SESSİZ" if self.drums_mute_var.get() else gain_to_db_str(d_gain))
        self.mixer.set_mix_params(
            backing_gain=b_gain,
            drums_gain=d_gain,
            backing_mute=self.backing_mute_var.get(),
            drums_mute=self.drums_mute_var.get(),
            limiter_enabled=self.limiter_var.get(),
        )

    def _on_space_key(self, event: tk.Event) -> None:
        if isinstance(event.widget, (tk.Entry, ttk.Entry, ttk.Spinbox, ttk.Combobox)):
            return
        if not self._is_recording:
            self._toggle_playback(self._last_play_mode)

    def _toggle_playback(self, mode: str) -> None:
        if self._is_recording:
            return
        if self.mixer.is_playing and self._last_play_mode == mode:
            self.mixer.stop_playback()
            self._update_play_buttons()
            self._set_status("Hazır", THEME["cyan"])
            return
        self._last_play_mode = mode
        start = self._playhead_sec
        total = self.mixer.total_duration(mode)
        if total <= 0:
            messagebox.showinfo("Oynatma", "Oynatılacak ses dosyası yok.")
            return
        if start >= total - 0.05:
            start = 0.0
        ok, msg = self.mixer.start_playback(mode=mode, start_sec=start)
        if not ok:
            messagebox.showinfo("Oynatma", msg)
            return
        self._set_status("Çalınıyor..." if mode == "mix" else "Saf Davul...", THEME["cyan"])
        self._update_play_buttons()

    def _update_play_buttons(self) -> None:
        if self.mixer.is_playing and not self._is_recording:
            self.play_mix_btn.configure(text="■  Durdur" if self._last_play_mode == "mix" else "▶  Miks")
            self.play_drums_btn.configure(text="■  Durdur" if self._last_play_mode == "drums" else "▶  Davul")
        else:
            self.play_mix_btn.configure(text="▶  Miks")
            self.play_drums_btn.configure(text="▶  Davul")

    # ------------------------------------------------------------------ MP3 Export (Default!)
    def _export_drums_dialog(self) -> None:
        if self.mixer.drum_track is None:
            messagebox.showinfo("Saf Davul Yok", "Önce bir davul kaydı alın veya dosya yükleyin.")
            return
        initial_dir = str(self._current_session_dir or RECORDINGS_DIR)
        out_str = filedialog.asksaveasfilename(
            title="Saf Davul Kaydını MP3 Olarak Kaydet",
            initialdir=initial_dir,
            initialfile="saf_davul.mp3",
            defaultextension=".mp3",
            filetypes=[
                ("MP3 (Yüksek Kalite)", "*.mp3"),
                ("WAV (24-bit Kayıpsız)", "*.wav"),
                ("FLAC (Kayıpsız)", "*.flac"),
            ],
        )
        if out_str:
            self._run_export_async(Path(out_str), mix_mode=False)

    def _export_mix_dialog(self) -> None:
        if self.mixer.backing_track is None and self.mixer.drum_track is None:
            messagebox.showinfo("Ses Yok", "Birleştirmek için önce şarkı ve davul yükleyin.")
            return
        default_name = "birlesik_miksim.mp3"
        if self.mixer.backing_track is not None:
            default_name = f"{self.mixer.backing_track.path.stem}_davullu.mp3"
        initial_dir = str(self._current_session_dir or RECORDINGS_DIR)
        out_str = filedialog.asksaveasfilename(
            title="Birleşik Miksi MP3 Olarak Kaydet",
            initialdir=initial_dir,
            initialfile=default_name,
            defaultextension=".mp3",
            filetypes=[
                ("MP3 (Yüksek Kalite)", "*.mp3"),
                ("WAV (24-bit Kayıpsız)", "*.wav"),
                ("FLAC (Kayıpsız)", "*.flac"),
            ],
        )
        if out_str:
            self._run_export_async(Path(out_str), mix_mode=True)

    def _run_export_async(self, output_path: Path, mix_mode: bool) -> None:
        self._set_status("MP3 kaydediliyor...", THEME["amber"])

        def worker() -> None:
            ok, msg = self.mixer.export_mix(output_path) if mix_mode else self.mixer.export_drums_only(output_path)

            def finish() -> None:
                if ok:
                    self._set_status("Kaydedildi", THEME["green"])
                    messagebox.showinfo("Tamamlandı", f"{msg}\n\n{output_path}")
                else:
                    self._set_status("Hata", THEME["red"])
                    messagebox.showerror("Dışa Aktarma Hatası", msg)

            self.root.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _open_recordings_folder(self) -> None:
        folder = (
            self._current_session_dir
            if (self._current_session_dir and self._current_session_dir.exists())
            else RECORDINGS_DIR
        )
        folder.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except Exception as exc:
            messagebox.showinfo("Kayıt Klasörü", f"{folder}\n\n({exc})")

    # ------------------------------------------------------------------ Timeline Rendering
    def _mark_timeline_dirty(self) -> None:
        self._timeline_dirty = True

    def _draw_timeline(self) -> None:
        self._timeline_dirty = False
        c = self.tl_canvas
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 30 or h < 80:
            return

        c.delete("all")
        span, view_start, vis = self._visible_window()
        self.h_scroll.set(view_start / span, (view_start + vis) / span)

        top_y, lane_h, split_y = self._lane_geom()

        # Ruler background & ticks
        c.create_rectangle(0, 0, w, RULER_H, fill=THEME["bg"], outline="")
        c.create_line(0, RULER_H, w, RULER_H, fill=THEME["border"], width=1)

        step = self._choose_ruler_step(vis)
        t = (int(view_start // step)) * step
        while t <= view_start + vis + step:
            if t >= 0:
                x = self._sec_to_x(t, w)
                if 0 <= x <= w:
                    c.create_line(x, RULER_H - 7, x, RULER_H, fill="#4c566b", width=1)
                    c.create_line(x, RULER_H, x, h, fill="#151923", width=1)
                    label = format_time(t) if step >= 1.0 else format_time_ms(t)
                    c.create_text(x + 4, RULER_H / 2, text=label, fill=THEME["muted"], font=("Consolas", 7), anchor="w")
            t += step

        # Lane divider
        c.create_line(0, split_y, w, split_y, fill=THEME["border"], width=1)

        # Draw Backing & Drum clips
        self._draw_clip(
            c,
            track=self.mixer.backing_track,
            which="backing",
            y0=top_y + 10,
            y1=split_y - 10,
            w=w,
            accent=THEME["blue"],
            fill_bg=THEME["blue_dim"],
            empty_text="Davulsuz şarkı yüklemek için soldaki 'Yükle' butonuna tıklayın",
        )
        self._draw_clip(
            c,
            track=self.mixer.drum_track,
            which="drums",
            y0=split_y + 10,
            y1=h - 10,
            w=w,
            accent=THEME["amber"],
            fill_bg=THEME["amber_dim"],
            empty_text="Kayıt alın veya mevcut saf davul dosyanızı yükleyin",
        )

        # Origin line (t = 0.0)
        x0_origin = self._sec_to_x(0.0, w)
        if 0 <= x0_origin <= w:
            c.create_line(x0_origin, RULER_H, x0_origin, h, fill="#3f4a61", width=1, dash=(3, 3))

        # Playhead
        px = self._sec_to_x(self._playhead_sec, w)
        c.create_line(px, 0, px, h, fill=THEME["cyan"], width=2, tags="playhead")
        c.create_polygon(px - 5, 0, px + 5, 0, px, 8, fill=THEME["cyan"], outline="", tags="playhead_cap")

    def _draw_clip(
        self,
        c: tk.Canvas,
        *,
        track: Optional[AudioTrack],
        which: str,
        y0: float,
        y1: float,
        w: float,
        accent: str,
        fill_bg: str,
        empty_text: str,
    ) -> None:
        mid_y = (y0 + y1) / 2.0
        if track is None:
            c.create_text(w / 2.0, mid_y, text=empty_text, fill="#3c4557", font=("Segoe UI", 9))
            return

        x0 = self._sec_to_x(track.timeline_start, w)
        x1 = self._sec_to_x(track.timeline_end, w)
        if x1 < 0 or x0 > w:
            return

        vx0 = max(-2.0, x0)
        vx1 = min(w + 2.0, x1)
        is_sel = self._selected_track == which

        # Clip body
        c.create_rectangle(
            vx0,
            y0,
            vx1,
            y1,
            fill=fill_bg,
            outline="#ffffff" if is_sel else accent,
            width=2 if is_sel else 1,
        )
        # Subtle top header bar
        c.create_rectangle(vx0, y0, vx1, y0 + 16, fill=accent, outline="")
        title_txt = track.path.name
        if len(title_txt) > 36:
            title_txt = title_txt[:33] + "..."
        if vx1 - vx0 > 40:
            c.create_text(
                max(8.0, vx0 + 8),
                y0 + 8,
                text=title_txt,
                fill="#0b0e13" if which == "drums" else "#ffffff",
                font=("Segoe UI", 7, "bold"),
                anchor="w",
            )

        # Crisp waveform sampled only inside visible clip range
        peaks = track.peaks
        n_bins = len(peaks)
        raw_dur = max(0.001, track.duration)
        amp_h = max(8.0, (y1 - (y0 + 16)) * 0.44)
        wave_mid = (y0 + 16 + y1) / 2.0
        px_start = max(0, int(vx0))
        px_end = min(int(w), int(vx1))
        step_px = 2
        for px in range(px_start, px_end, step_px):
            t_timeline = self._x_to_sec(px, w)
            t_raw = track.trim_start_sec + (t_timeline - track.offset_sec)
            if t_raw < track.trim_start_sec or t_raw > track.trim_end_sec:
                continue
            b_idx = int((t_raw / raw_dur) * n_bins)
            b_idx = max(0, min(n_bins - 1, b_idx))
            p = float(peaks[b_idx])
            bar = max(1.0, p * amp_h)
            c.create_line(px, wave_mid - bar, px, wave_mid + bar, fill=accent, width=1)

        # Bright left & right edge trim handles
        if 0 <= x0 <= w:
            c.create_rectangle(x0 - 2, y0, x0 + 4, y1, fill="#f8fafc" if is_sel else accent, outline="")
        if 0 <= x1 <= w:
            c.create_rectangle(x1 - 4, y0, x1 + 2, y1, fill="#f8fafc" if is_sel else accent, outline="")

    def _update_playhead_line(self) -> None:
        w = max(1, self.tl_canvas.winfo_width())
        h = max(1, self.tl_canvas.winfo_height())
        px = self._sec_to_x(self._playhead_sec, w)
        self.tl_canvas.coords("playhead", px, 0, px, h)
        self.tl_canvas.coords("playhead_cap", px - 5, 0, px + 5, 0, px, 8)

    @staticmethod
    def _choose_ruler_step(visible_sec: float) -> float:
        for s in (0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 60.0):
            if visible_sec / s <= 12:
                return s
        return 60.0

    def _draw_vu_meter(self, left: float, right: float, clipped: bool) -> None:
        c = self.meter_canvas
        w = max(20, c.winfo_width())
        h = max(12, c.winfo_height())
        c.delete("all")
        bar_h = (h - 6) / 2.0
        for row, lvl in enumerate((left, right)):
            y0 = 2 + row * (bar_h + 2)
            y1 = y0 + bar_h
            val = max(0.0, min(1.0, lvl))
            fill_w = val * w
            color = THEME["green"] if val < 0.72 else (THEME["amber"] if val < 0.92 else THEME["red"])
            c.create_rectangle(0, y0, w, y1, fill="#161a22", outline="")
            if fill_w > 1:
                c.create_rectangle(0, y0, fill_w, y1, fill=color, outline="")
        self.clip_dot.configure(
            bg=THEME["red"] if clipped else THEME["surface_alt"],
            fg="#ffffff" if clipped else THEME["muted"],
        )

    # ------------------------------------------------------------------ Periodic Tick
    def _tick_ui(self) -> None:
        # Optional MIDI hit badge (only when user manually connects MIDI)
        while True:
            try:
                ev = self.midi.hit_queue.get_nowait()
            except Exception:
                break
            self.hit_badge_var.set(f"{ev.label} ({ev.velocity})")

        if self._timeline_dirty:
            self._draw_timeline()

        if self._is_recording:
            pl, pr, _rl, _rr, clip = self.capture.get_levels()
            self._draw_vu_meter(pl, pr, clip)
            elapsed = self.capture.elapsed_seconds
            total = self.mixer.backing_track.active_duration if self.mixer.backing_track else 0.0
            self.clock_var.set(f"{format_time(elapsed)} / {format_time(total)}")
            err = self.capture.last_error
            if err and not self.capture.is_recording:
                self._stop_recording()
        elif self._is_monitoring:
            pl, pr, _rl, _rr, clip = self.capture.get_levels()
            self._draw_vu_meter(pl, pr, clip)
            err = self.capture.last_error
            if err and not self.capture.is_recording:
                self._stop_monitor()
                messagebox.showerror("Test Hatası", err)
        elif self.mixer.is_playing:
            pl, pr = self.mixer.get_output_levels()
            self._draw_vu_meter(pl, pr, pl >= 0.995 or pr >= 0.995)
            pos = self.mixer.playback_position
            self._playhead_sec = pos
            total = self.mixer.total_duration(self._last_play_mode)
            self.clock_var.set(f"{format_time(pos)} / {format_time(total)}")
            self._update_playhead_line()
        else:
            if self.mixer.consume_finished_flag():
                self._update_play_buttons()
                self._set_status("Hazır", THEME["cyan"])
            pl, pr = self.mixer.get_output_levels()
            self._draw_vu_meter(pl, pr, False)
            total = self.mixer.total_duration("mix")
            self.clock_var.set(f"{format_time(self._playhead_sec)} / {format_time(total)}")

        self.root.after(33, self._tick_ui)

    def _set_status(self, text: str, color: str) -> None:
        self.status_var.set(text)
        self.status_badge.configure(fg=color)

    def _on_close(self) -> None:
        self._cancel_count_in.set()
        if self._is_monitoring:
            self._stop_monitor()
        if self._is_recording:
            try:
                self.capture.stop_recording()
                self.midi.stop_recording(None)
            except Exception:
                pass
        self.mixer.stop_playback()
        self.midi.disconnect()
        self.root.destroy()
