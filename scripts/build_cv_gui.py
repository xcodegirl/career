#!/usr/bin/env python3
"""
Resume Builder GUI — build all resume formats from a JSON source file.
"""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, scrolledtext, ttk

SCRIPTS_DIR = Path(__file__).parent
CONFIG_FILE = Path.home() / '.build_cv_gui.json'


def _find_python():
    """Prefer the repo venv or active venv over the bare sys.executable."""
    # Active virtual environment
    venv = os.environ.get('VIRTUAL_ENV')
    if venv:
        candidate = Path(venv) / 'Scripts' / 'python.exe'
        if candidate.exists():
            return str(candidate)
    # Repo-local .venv
    candidate = SCRIPTS_DIR.parent / '.venv' / 'Scripts' / 'python.exe'
    if candidate.exists():
        return str(candidate)
    return sys.executable


PYTHON = _find_python()

FORMATS = [
    ('Markdown',    'json2md.py',   '.md'),
    ('HTML',        'json2html.py', '.html'),
    ('Plain text',  'json2txt.py',  '.txt'),
    ('PDF',         'json2pdf.py',  '.pdf'),
    ('Word',        'json2docx.py', '.docx'),
]

ACCENT   = '#0a3c5a'
ACCENT_H = '#1a5c8a'
BG       = '#f0f4f8'
LOG_BG   = '#1e1e2e'
LOG_FG   = '#cdd6f4'


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_config(data):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(data, f, indent=2)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Resume Builder')
        self.configure(bg=BG)
        self.minsize(600, 480)
        self._config = load_config()
        self._output_is_default = True
        self._build_ui()
        self._restore_state()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.',          background=BG, font=('Segoe UI', 10))
        style.configure('TFrame',     background=BG)
        style.configure('TLabel',     background=BG)
        style.configure('TLabelframe',background=BG)
        style.configure('TLabelframe.Label', background=BG, foreground=ACCENT,
                        font=('Segoe UI', 10, 'bold'))
        style.configure('TCheckbutton', background=BG)
        style.configure('Build.TButton', font=('Segoe UI', 11, 'bold'),
                        foreground='white', background=ACCENT, borderwidth=0)
        style.map('Build.TButton',
                  background=[('active', ACCENT_H), ('disabled', '#888')])
        style.configure('Sec.TButton', font=('Segoe UI', 10),
                        foreground=ACCENT, background='#dce8f0', borderwidth=0)
        style.map('Sec.TButton',
                  background=[('active', '#c0d8e8'), ('disabled', '#e8e8e8')],
                  foreground=[('disabled', '#aaa')])

        outer = ttk.Frame(self, padding=16)
        outer.pack(fill='both', expand=True)
        outer.columnconfigure(0, weight=1)

        # Title
        ttk.Label(outer, text='📄  Resume Builder',
                  font=('Segoe UI', 16, 'bold'), foreground=ACCENT
                  ).grid(row=0, column=0, sticky='w', pady=(0, 12))

        # Input file row
        ttk.Label(outer, text='Input JSON:').grid(row=1, column=0, sticky='w')
        input_row = ttk.Frame(outer)
        input_row.grid(row=2, column=0, sticky='ew', pady=(2, 8))
        input_row.columnconfigure(0, weight=1)
        self.input_var = tk.StringVar()
        ttk.Entry(input_row, textvariable=self.input_var
                  ).grid(row=0, column=0, sticky='ew', padx=(0, 6))
        ttk.Button(input_row, text='Browse…', command=self._browse_input
                   ).grid(row=0, column=1)

        # Output folder row
        ttk.Label(outer, text='Output folder:').grid(row=3, column=0, sticky='w')
        output_row = ttk.Frame(outer)
        output_row.grid(row=4, column=0, sticky='ew', pady=(2, 8))
        output_row.columnconfigure(0, weight=1)
        self.output_var = tk.StringVar()
        ttk.Entry(output_row, textvariable=self.output_var
                  ).grid(row=0, column=0, sticky='ew', padx=(0, 6))
        ttk.Button(output_row, text='Browse…', command=self._browse_output
                   ).grid(row=0, column=1)

        # Format checkboxes
        fmt_frame = ttk.LabelFrame(outer, text='Formats', padding=(12, 6))
        fmt_frame.grid(row=5, column=0, sticky='ew', pady=(0, 10))
        self.fmt_vars = {}
        for i, (label, script, _) in enumerate(FORMATS):
            var = tk.BooleanVar(value=True)
            self.fmt_vars[script] = var
            ttk.Checkbutton(fmt_frame, text=label, variable=var
                            ).grid(row=0, column=i, padx=(0, 16), sticky='w')

        # Build button
        self.build_btn = ttk.Button(outer, text='▶   Build Resume',
                                    style='Build.TButton', command=self._start_build)
        self.build_btn.grid(row=6, column=0, sticky='ew', ipady=8, pady=(0, 6))

        # Secondary action row
        action_row = ttk.Frame(outer)
        action_row.grid(row=7, column=0, sticky='ew', pady=(0, 10))
        action_row.columnconfigure(0, weight=1)
        self.open_btn = ttk.Button(action_row, text='📂  Open Output Folder',
                                   style='Sec.TButton', command=self._open_output,
                                   state='disabled')
        self.open_btn.grid(row=0, column=0, sticky='ew', ipady=4, padx=(0, 6))
        ttk.Button(action_row, text='Close', style='Sec.TButton',
                   command=self.destroy).grid(row=0, column=1, ipady=4)

        # Log area
        log_frame = ttk.LabelFrame(outer, text='Output', padding=(8, 6))
        log_frame.grid(row=8, column=0, sticky='nsew', pady=(0, 0))
        outer.rowconfigure(8, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log = scrolledtext.ScrolledText(
            log_frame, height=10, font=('Consolas', 9),
            bg=LOG_BG, fg=LOG_FG, insertbackground='white',
            relief='flat', state='disabled',
        )
        self.log.grid(row=0, column=0, sticky='nsew')
        self.log.tag_config('ok',   foreground='#a6e3a1')
        self.log.tag_config('err',  foreground='#f38ba8')
        self.log.tag_config('info', foreground='#89b4fa')
        self.log.tag_config('dim',  foreground='#6c7086')

    # ------------------------------------------------------------------
    # State persistence
    # ------------------------------------------------------------------

    def _restore_state(self):
        last = self._config.get('last_input', '')
        if last:
            self.input_var.set(last)
            self._set_output_default(last)
        else:
            self.output_var.set(str(Path.home()))

    def _set_output_default(self, input_path):
        if self._output_is_default:
            default = str(Path(input_path).parent / 'formatted')
            self.output_var.set(default)

    # ------------------------------------------------------------------
    # Browse callbacks
    # ------------------------------------------------------------------

    def _browse_input(self):
        current = self.input_var.get()
        initial_dir = str(Path(current).parent) if current else str(Path.home())
        path = filedialog.askopenfilename(
            title='Select resume JSON',
            initialdir=initial_dir,
            filetypes=[('JSON files', '*.json'), ('All files', '*.*')],
        )
        if path:
            self.input_var.set(path)
            self._set_output_default(path)

    def _open_output(self):
        path = self.output_var.get().strip()
        if path and Path(path).exists():
            os.startfile(path)

    def _browse_output(self):
        current = self.output_var.get()
        initial_dir = current if current and Path(current).exists() else str(Path.home())
        path = filedialog.askdirectory(title='Select output folder', initialdir=initial_dir)
        if path:
            self.output_var.set(path)
            self._output_is_default = False

    # ------------------------------------------------------------------
    # Build
    # ------------------------------------------------------------------

    def _start_build(self):
        input_path = self.input_var.get().strip()
        output_dir = self.output_var.get().strip()

        if not input_path or not Path(input_path).exists():
            self._log('✗  Input file not found.', 'err')
            return
        if not output_dir:
            self._log('✗  Output folder is required.', 'err')
            return

        selected = [(lbl, sc, ext) for lbl, sc, ext in FORMATS if self.fmt_vars[sc].get()]
        if not selected:
            self._log('✗  Select at least one format.', 'err')
            return

        self._config['last_input'] = input_path
        save_config(self._config)

        self.build_btn.configure(state='disabled')
        self.log.configure(state='normal')
        self.log.delete('1.0', 'end')
        self.log.configure(state='disabled')

        threading.Thread(
            target=self._run_builds,
            args=(input_path, output_dir, selected),
            daemon=True,
        ).start()

    def _run_builds(self, input_path, output_dir, selected):
        os.makedirs(output_dir, exist_ok=True)
        base = Path(input_path).stem
        errors = []

        for label, script, ext in selected:
            out_file = str(Path(output_dir) / f'{base}{ext}')
            self._log(f'  Generating {label}…', 'info')
            try:
                result = subprocess.run(
                    [PYTHON, str(SCRIPTS_DIR / script), input_path, out_file],
                    capture_output=True, text=True,
                )
                if result.returncode == 0:
                    self._log(f'  ✓  {label}  →  {out_file}', 'ok')
                else:
                    self._log(f'  ✗  {label} failed', 'err')
                    for line in (result.stderr or result.stdout).strip().splitlines():
                        self._log(f'     {line}', 'err')
                    errors.append(label)
            except Exception as exc:
                self._log(f'  ✗  {label}: {exc}', 'err')
                errors.append(label)

        self._log('', 'dim')
        if not errors:
            self._log(f'  ✓  All done.  Output → {output_dir}', 'ok')
            self.after(0, lambda: self.open_btn.configure(state='normal'))
        else:
            failed = ', '.join(errors)
            self._log(f'  Finished with errors in: {failed}', 'err')

        self.after(0, lambda: self.build_btn.configure(state='normal'))

    def _log(self, msg, tag=''):
        def _write():
            self.log.configure(state='normal')
            self.log.insert('end', msg + '\n', tag)
            self.log.see('end')
            self.log.configure(state='disabled')
        self.after(0, _write)


if __name__ == '__main__':
    app = App()
    app.mainloop()
