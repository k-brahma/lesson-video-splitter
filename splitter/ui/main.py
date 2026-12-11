"""
Tkinter version of the video/audio splitter GUI with AI features.
Enhanced with SRT viewer and AI chat functionality.
"""

import logging
import os
import shutil
import subprocess
import traceback
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
from pathlib import Path
from typing import List, Dict, Optional, Tuple
import threading
from datetime import datetime

import pandas as pd
from common.ini import config_manager
from splitter.core.data.models import SplitInfo, SplitDataset
from splitter.core.data.schema import (
    COLUMN_COMMENT,
    COLUMN_NAMES as DATA_COLUMN_NAMES,
    COLUMN_CONFIDENCE,
    build_empty_split_row,
)
from splitter.core.data.validators import validate_unique_fields, validate_time_order
from splitter.core.data.csv_handler import load_csv, save_csv
from splitter.core.media.file_processor import process_files
from splitter.app.workflow import SplitterWorkflowService, TranscriptBundle
from splitter.core.ai.provider import (
    build_missing_api_key_message,
    format_ai_sender_label,
    get_ai_provider_display_name,
    get_default_ai_provider,
    get_ai_provider_model,
    has_ai_provider_api_key,
    normalize_ai_provider,
)

logger = logging.getLogger(__name__)

# GUI設定
# 再生列はTreeView表示専用（データCSVには含まない）
PLAY_COLUMN = "▶"
COLUMN_NAMES = [PLAY_COLUMN] + DATA_COLUMN_NAMES
COLUMN_WIDTHS = [30, 40, 150, 200, 90, 220, 90]
DEFAULT_WINDOW_TITLE = "動画/音声ファイル分割ツール (AI対応)"


class SplitterAIApp:
    """Tkinter splitter application with AI features."""
    
    def __init__(self, root: tk.Tk):
        logger.info("Initializing application...")
        self.root = root
        self.root.title(DEFAULT_WINDOW_TITLE)
        self.root.geometry("1600x900")
        
        # Data
        self.data_list: List[Dict[str, str]] = []
        self.current_file: Optional[str] = None
        self.is_modified = False
        self.srt_content: Optional[str] = None
        self.transcript_segments: List[Dict] = []
        self.chat_history: List[Dict[str, str]] = []
        self._re_suggestion_in_progress = False
        self.workflow = SplitterWorkflowService()
        self.ai_provider_var = tk.StringVar(value=self._get_saved_ai_provider())
        
        # Create GUI
        self._create_widgets()
        self._create_menu()
        self._bind_events()
        
        # Load initial data
        self._load_initial_data()
        
        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)
        logger.info("Application initialized successfully.")

    def _update_window_title(self, file_name: Optional[str] = None) -> None:
        """Update the window title to reflect the selected file."""
        title = (file_name or "").strip() or DEFAULT_WINDOW_TITLE
        self.root.title(title)

    def _create_ai_processor(self):
        """Create an AIProcessor seeded with current transcript segments."""
        from splitter.core.ai.processor import AIProcessor

        ai_processor = AIProcessor()
        ai_processor.transcript_segments = self.transcript_segments
        return ai_processor

    def _format_transcript_for_viewer(self, segments: List[Dict]) -> str:
        """Format transcript content using the shared AI processor logic."""
        return self.workflow.format_transcript_for_viewer(segments)

    def _current_transcript_bundle(self) -> Optional[TranscriptBundle]:
        """Return the current transcript state as a workflow bundle."""
        if not self.current_file or not self.transcript_segments:
            return None
        return TranscriptBundle(
            srt_path=str(Path(self.current_file).with_suffix(".srt")),
            srt_content=self.srt_content or "",
            segments=self.transcript_segments,
        )

    def _get_selected_ai_provider(self) -> str:
        """Return the selected AI provider from the UI."""
        return (self.ai_provider_var.get() or get_default_ai_provider()).strip().lower()

    def _selected_ai_provider_label(self) -> str:
        """Return the display label of the selected AI provider."""
        return get_ai_provider_display_name(self._get_selected_ai_provider())

    def _capture_ai_identity(self, provider: Optional[str] = None) -> Dict[str, str]:
        """Capture the provider/model pair used for an AI response."""
        selected_provider = provider or self._get_selected_ai_provider()
        return {
            "provider": selected_provider,
            "model": get_ai_provider_model(selected_provider),
        }

    def _get_chat_sender_label(self, entry: Dict[str, str]) -> str:
        """Return the rendered sender label for a chat entry."""
        sender = entry.get("sender", "system")
        if sender == "user":
            return "あなた"
        if sender == "ai":
            return format_ai_sender_label(entry.get("provider"), entry.get("model"))
        return "システム"

    def _render_chat_entry(self, entry: Dict[str, str]) -> None:
        """Render a chat entry into the display widget."""
        sender = entry.get("sender", "system")
        timestamp = entry.get("timestamp", datetime.now().strftime("%H:%M"))
        message = entry.get("message", "")
        tag = "system"
        if sender in {"user", "ai", "system"}:
            tag = sender

        self.chat_display.insert(
            tk.END,
            f"[{timestamp}] {self._get_chat_sender_label(entry)}: ",
            tag,
        )
        self.chat_display.insert(tk.END, f"{message}\n\n")

    def _ensure_ai_provider_ready(self, require_aws: bool = False) -> bool:
        """Validate environment variables needed for the selected provider."""
        issues = []
        if require_aws and not os.getenv('AWS_ACCESS_KEY_ID'):
            issues.append("- AWS認証情報が設定されていません。")

        provider = self._get_selected_ai_provider()
        if not has_ai_provider_api_key(provider):
            issues.append(f"- {build_missing_api_key_message(provider)}")

        if issues:
            messagebox.showerror("設定エラー", "\n".join(issues))
            return False
        return True
    
    def _create_widgets(self):
        """Create all GUI widgets."""
        # Main container with PanedWindow for resizable layout
        main_paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Left panel (original interface)
        left_frame = ttk.Frame(main_paned)
        main_paned.add(left_frame, weight=2)
        
        # Configure left frame grid
        left_frame.columnconfigure(0, weight=1)
        left_frame.rowconfigure(2, weight=1)
        
        # File selection frame
        self._create_file_selection_frame(left_frame)
        
        # Control buttons frame
        self._create_control_buttons_frame(left_frame)
        
        # Data table frame
        self._create_data_table_frame(left_frame)
        
        # Detail view frame
        self._create_detail_view_frame(left_frame)
        
        # Status bar
        self._create_status_bar(left_frame)
        
        # Right panel (AI features)
        right_frame = ttk.Frame(main_paned)
        main_paned.add(right_frame, weight=1)
        
        # Configure right frame grid
        right_frame.columnconfigure(0, weight=1)
        right_frame.rowconfigure(0, weight=1)
        
        # Create right panel with AI features
        self._create_ai_panel(right_frame)
        
    def _create_file_selection_frame(self, parent):
        """Create file selection widgets."""
        file_frame = ttk.LabelFrame(parent, text="ファイル選択", padding="5")
        file_frame.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=(0, 10))
        file_frame.columnconfigure(1, weight=1)
        
        # Input directory
        ttk.Label(file_frame, text="入力ディレクトリ:").grid(row=0, column=0, sticky=tk.W, padx=(0, 5))
        default_dir = config_manager.get("General", "input_dir", "data")
        if not default_dir or not os.path.exists(default_dir):
            default_dir = os.getcwd()
        self.input_dir_var = tk.StringVar(value=default_dir)
        ttk.Entry(file_frame, textvariable=self.input_dir_var, width=50).grid(row=0, column=1, sticky=(tk.W, tk.E))
        ttk.Button(file_frame, text="参照", command=self._browse_input_dir).grid(row=0, column=2, padx=(5, 0))
        
        # File selection
        ttk.Label(file_frame, text="ファイル:").grid(row=1, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.file_var = tk.StringVar()
        self.file_combo = ttk.Combobox(file_frame, textvariable=self.file_var, state="readonly")
        self.file_combo.grid(row=1, column=1, sticky=(tk.W, tk.E), pady=(5, 0))
        self.file_combo.bind("<<ComboboxSelected>>", self._on_file_selected)
        ttk.Button(file_frame, text="更新", command=self._refresh_file_list).grid(row=1, column=2, padx=(5, 0), pady=(5, 0))

        # Output directory
        ttk.Label(file_frame, text="出力ディレクトリ:").grid(row=2, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.output_dir_var = tk.StringVar(value=self._get_saved_output_dir(default_dir))
        self.output_dir_entry = ttk.Entry(file_frame, textvariable=self.output_dir_var, width=50)
        self.output_dir_entry.grid(row=2, column=1, sticky=(tk.W, tk.E), pady=(5, 0))
        ttk.Button(file_frame, text="参照", command=self._browse_output_dir).grid(row=2, column=2, padx=(5, 0), pady=(5, 0))
        
        # File name prefix
        ttk.Label(file_frame, text="ファイル名プレフィックス:").grid(row=3, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.prefix_var = tk.StringVar()
        prefix_entry = ttk.Entry(file_frame, textvariable=self.prefix_var, width=30)
        prefix_entry.grid(row=3, column=1, sticky=tk.W, pady=(5, 0))
        ttk.Label(file_frame, text="例: 250809_python_data → 250809_python_data_01_intro").grid(
            row=3, column=2, sticky=tk.W, padx=(5, 0), pady=(5, 0)
        )

        ttk.Label(file_frame, text="AI Provider:").grid(row=4, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.ai_provider_combo = ttk.Combobox(
            file_frame,
            textvariable=self.ai_provider_var,
            state="readonly",
            values=("anthropic", "gemini", "openai"),
            width=20,
        )
        self.ai_provider_combo.grid(row=4, column=1, sticky=tk.W, pady=(5, 0))
        self.ai_provider_combo.bind("<<ComboboxSelected>>", self._on_ai_provider_selected)
        ttk.Label(file_frame, text="AI提案・再提案・相談で使う provider").grid(
            row=4, column=2, sticky=tk.W, padx=(5, 0), pady=(5, 0)
        )
        
        # Bind input directory change
        self.input_dir_var.trace("w", self._on_input_dir_changed)
        
    def _create_control_buttons_frame(self, parent):
        """Create control buttons."""
        button_frame = ttk.Frame(parent)
        button_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=(0, 10))
        
        # Left side buttons
        left_frame = ttk.Frame(button_frame)
        left_frame.pack(side=tk.LEFT)
        
        ttk.Button(left_frame, text="行追加", command=self._add_row).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(left_frame, text="行削除", command=self._delete_row).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(left_frame, text="CSV保存", command=self._save_csv).pack(side=tk.LEFT, padx=(0, 5))
        
        # Step buttons
        mp3_button = ttk.Button(left_frame, text="① MP3生成", command=self._convert_to_mp3)
        mp3_button.pack(side=tk.LEFT, padx=(10, 2))
        
        srt_button = ttk.Button(left_frame, text="② SRT生成", command=self._generate_srt)
        srt_button.pack(side=tk.LEFT, padx=(2, 2))
        
        suggest_button = ttk.Button(left_frame, text="③ AI提案", command=self._generate_ai_suggestion)
        suggest_button.pack(side=tk.LEFT, padx=(2, 5))
        
        # All-in-one button (highlighted)
        all_button = ttk.Button(left_frame, text="🚀 一括実行", command=self._execute_all_steps)
        all_button.pack(side=tk.LEFT, padx=(10, 5))
        
        # Right side buttons
        right_frame = ttk.Frame(button_frame)
        right_frame.pack(side=tk.RIGHT)
        
        ttk.Button(right_frame, text="検証", command=self._validate_data).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(right_frame, text="実行", command=self._execute_split).pack(side=tk.LEFT)
        
    def _create_data_table_frame(self, parent):
        """Create data table with scrollbars."""
        # Table frame with scrollbars
        table_frame = ttk.LabelFrame(parent, text="分割データ", padding="5")
        table_frame.grid(row=2, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        
        # Create Treeview (height=15 for 15 rows)
        self.tree = ttk.Treeview(table_frame, columns=COLUMN_NAMES, show="headings", height=15)
        self.tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure columns
        for col, width in zip(COLUMN_NAMES, COLUMN_WIDTHS):
            self.tree.heading(col, text=col)
            anchor = tk.CENTER if col in {PLAY_COLUMN, "ID"} else tk.W
            self.tree.column(col, width=width, minwidth=width, anchor=anchor)
        # ▶列はリサイズ不要
        self.tree.column(PLAY_COLUMN, stretch=False)

        # Scrollbars
        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.tree.configure(yscrollcommand=vsb.set)

        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        hsb.grid(row=1, column=0, sticky=(tk.W, tk.E))
        self.tree.configure(xscrollcommand=hsb.set)

        # Bindings
        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-Button-1>", self._on_double_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
    
    def _create_detail_view_frame(self, parent):
        """Create detail view for selected row."""
        detail_frame = ttk.LabelFrame(parent, text="詳細", padding="5")
        detail_frame.grid(row=3, column=0, sticky=(tk.W, tk.E), pady=(10, 0))
        detail_frame.columnconfigure(1, weight=1)
        detail_frame.columnconfigure(3, weight=1)
        
        # Create entry fields for each column
        self.detail_vars = {}
        
        # Row 1: ID and ファイル名
        row = 0
        ttk.Label(detail_frame, text="ID:").grid(row=row, column=0, sticky=tk.W, padx=(0, 5))
        self.detail_vars["ID"] = tk.StringVar()
        ttk.Entry(detail_frame, textvariable=self.detail_vars["ID"], width=20).grid(row=row, column=1, sticky=(tk.W, tk.E), padx=(0, 20))
        
        ttk.Label(detail_frame, text="ファイル名:").grid(row=row, column=2, sticky=tk.W, padx=(0, 5))
        self.detail_vars["ファイル名"] = tk.StringVar()
        ttk.Entry(detail_frame, textvariable=self.detail_vars["ファイル名"], width=30).grid(row=row, column=3, sticky=(tk.W, tk.E))
        
        # Row 2: タイトル and 終了時刻
        row = 1
        ttk.Label(detail_frame, text="タイトル:").grid(row=row, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.detail_vars["タイトル"] = tk.StringVar()
        ttk.Entry(detail_frame, textvariable=self.detail_vars["タイトル"], width=30).grid(row=row, column=1, sticky=(tk.W, tk.E), pady=(5, 0), padx=(0, 20))
        
        ttk.Label(detail_frame, text="終了時刻:").grid(row=row, column=2, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.detail_vars["終了時刻"] = tk.StringVar()
        ttk.Entry(detail_frame, textvariable=self.detail_vars["終了時刻"], width=20).grid(row=row, column=3, sticky=(tk.W, tk.E), pady=(5, 0))

        # Row 3: コメント
        row = 2
        ttk.Label(detail_frame, text="コメント:").grid(row=row, column=0, sticky=(tk.W, tk.NW), padx=(0, 5), pady=(5, 0))
        
        comment_frame = ttk.Frame(detail_frame)
        comment_frame.grid(row=row, column=1, columnspan=3, sticky=(tk.W, tk.E), pady=(5, 0))
        
        self.comment_text = tk.Text(comment_frame, height=8, width=60, wrap=tk.WORD)
        self.comment_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        comment_scrollbar = ttk.Scrollbar(comment_frame, orient="vertical", command=self.comment_text.yview)
        comment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.comment_text.configure(yscrollcommand=comment_scrollbar.set)

        # Row 4: confidence
        row = 3
        ttk.Label(detail_frame, text="confidence:").grid(row=row, column=0, sticky=tk.W, padx=(0, 5), pady=(5, 0))
        self.detail_vars[COLUMN_CONFIDENCE] = tk.StringVar()
        ttk.Entry(detail_frame, textvariable=self.detail_vars[COLUMN_CONFIDENCE], width=20).grid(
            row=row, column=1, sticky=tk.W, pady=(5, 0)
        )
        
        # Update button
        row = 4
        ttk.Button(detail_frame, text="更新", command=self._update_from_detail).grid(row=row, column=3, sticky=tk.E, pady=(10, 0))
        
    def _create_status_bar(self, parent):
        """Create status bar."""
        self.status_var = tk.StringVar(value="準備完了")
        status_bar = ttk.Label(parent, textvariable=self.status_var, relief=tk.SUNKEN)
        status_bar.grid(row=4, column=0, sticky=(tk.W, tk.E), pady=(10, 0))
    
    def _create_ai_panel(self, parent):
        """Create AI features panel on the right side."""
        # Create vertical paned window for SRT viewer and AI chat
        ai_paned = ttk.PanedWindow(parent, orient=tk.VERTICAL)
        ai_paned.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=1)
        
        # Top: SRT Viewer
        srt_frame = ttk.LabelFrame(ai_paned, text="📝 スクリプトビューアー", padding="5")
        ai_paned.add(srt_frame, weight=1)
        
        # SRT viewer text widget
        self.srt_viewer = scrolledtext.ScrolledText(
            srt_frame, 
            height=15, 
            width=50,
            wrap=tk.WORD,
            font=("Consolas", 10)
        )
        self.srt_viewer.pack(fill=tk.BOTH, expand=True)
        self.srt_viewer.config(state=tk.DISABLED)
        
        # Bottom: AI Chat
        chat_frame = ttk.LabelFrame(ai_paned, text="🤖 AIアシスタント", padding="5")
        ai_paned.add(chat_frame, weight=1)
        
        # Chat display
        self.chat_display = scrolledtext.ScrolledText(
            chat_frame,
            height=15,
            width=50,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("Yu Gothic UI", 10)
        )
        self.chat_display.pack(fill=tk.BOTH, expand=True, pady=(0, 5))
        
        # Configure tags for chat formatting
        self.chat_display.tag_config("user", foreground="#0066cc", font=("Yu Gothic UI", 10, "bold"))
        self.chat_display.tag_config("ai", foreground="#009900", font=("Yu Gothic UI", 10, "bold"))
        self.chat_display.tag_config("system", foreground="#666666", font=("Yu Gothic UI", 10, "italic"))
        
        # Input frame
        input_frame = ttk.Frame(chat_frame)
        input_frame.pack(fill=tk.X)
        
        # Multi-line chat input
        input_text_frame = ttk.Frame(input_frame)
        input_text_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))
        
        self.chat_input = tk.Text(
            input_text_frame,
            height=5,
            width=40,
            wrap=tk.WORD,
            font=("Yu Gothic UI", 10),
            relief=tk.SOLID,
            borderwidth=1
        )
        self.chat_input.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # Scrollbar for input
        input_scrollbar = ttk.Scrollbar(input_text_frame, command=self.chat_input.yview)
        input_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.chat_input.config(yscrollcommand=input_scrollbar.set)
        
        # Bind keyboard shortcuts
        self.chat_input.bind("<Control-Return>", self._send_chat_message)
        self.chat_input.bind("<Shift-Return>", self._request_re_suggestion)
        
        # Chat buttons
        button_frame = ttk.Frame(input_frame)
        button_frame.pack(side=tk.LEFT, fill=tk.Y)
        
        ttk.Button(
            button_frame, 
            text="相談\n(Ctrl+Enter)", 
            command=self._send_chat_message
        ).pack(pady=(0, 5))
        
        self.re_suggestion_button = ttk.Button(
            button_frame, 
            text="再提案\n(Shift+Enter)", 
            command=self._request_re_suggestion
        )
        self.re_suggestion_button.pack()
        
        # Initial message
        self._add_chat_message("system", "AIアシスタントへようこそ！動画ファイルを選択して「AI分割提案」ボタンをクリックすると、自動的にテキスト起こしと分割提案を行います。")
    
    def _create_menu(self):
        """Create menu bar."""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="ファイル", menu=file_menu)
        file_menu.add_command(label="CSV保存", command=self._save_csv)
        file_menu.add_separator()
        file_menu.add_command(label="SRTをエクスポート", command=self._export_srt)
        file_menu.add_separator()
        file_menu.add_command(label="終了", command=self.root.quit)
        
        # Edit menu
        edit_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="編集", menu=edit_menu)
        edit_menu.add_command(label="行追加", command=self._add_row)
        edit_menu.add_command(label="行削除", command=self._delete_row)
        
        # AI menu
        ai_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="AI", menu=ai_menu)
        ai_menu.add_command(label="分割提案を生成", command=self._start_ai_suggestion)
        ai_menu.add_separator()
        ai_menu.add_command(label="チャット履歴を読み込む...", command=self._load_chat_history_from_file_dialog)
        ai_menu.add_command(label="チャット履歴をクリア", command=self._clear_chat_history)
        
        # Tools menu
        tools_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="ツール", menu=tools_menu)
        tools_menu.add_command(label="データ検証", command=self._validate_data)
        tools_menu.add_command(label="実行", command=self._execute_split)
        
    def _bind_events(self):
        """Bind keyboard events."""
        self.root.bind("<Control-s>", lambda e: self._save_csv())
        self.output_dir_entry.bind("<FocusOut>", self._on_output_dir_focus_out)
        
    def _load_initial_data(self):
        """Load initial data and file list."""
        self._refresh_file_list()

    def _get_general_setting(self, key: str, default: str = "") -> str:
        """Return a persisted General setting as a string."""
        value = config_manager.get("General", key, default)
        if value is None:
            return default
        return str(value)

    def _save_general_setting(self, key: str, value: str) -> None:
        """Persist a General setting while keeping UI code terse."""
        try:
            config_manager.set("General", key, value)
        except Exception as exc:
            logger.warning("設定保存に失敗しました (%s): %s", key, exc)

    def _get_saved_ai_provider(self) -> str:
        """Return the persisted provider or the env-backed default."""
        saved_provider = self._get_general_setting("splitter_ai_provider", get_default_ai_provider())
        try:
            return normalize_ai_provider(saved_provider)
        except ValueError:
            return get_default_ai_provider()

    def _get_saved_output_dir(self, default_input_dir: str) -> str:
        """Return the output directory tied to the current input directory."""
        return os.path.join(default_input_dir, "results")

    def _get_saved_chat_history_dir(self) -> str:
        """Return the best initial directory for chat history dialogs."""
        saved_dir = self._get_general_setting("splitter_chat_history_dir", "")
        if saved_dir and os.path.exists(saved_dir):
            return saved_dir
        if self.current_file:
            current_dir = str(Path(self.current_file).parent)
            if os.path.exists(current_dir):
                return current_dir
        input_dir = self.input_dir_var.get()
        if input_dir and os.path.exists(input_dir):
            return input_dir
        return os.getcwd()

    def _remember_chat_history_dir(self, file_path: Path) -> None:
        """Persist the last chat history directory used by the user."""
        self._save_general_setting("splitter_chat_history_dir", str(file_path.parent))
    
    def _get_mp3_path(self):
        """Get MP3 file path for current file."""
        if not self.current_file:
            return None
        return str(Path(self.current_file).with_suffix('.mp3'))
    
    def _get_srt_path(self):
        """Get SRT file path for current file."""
        if not self.current_file:
            return None
        return str(Path(self.current_file).with_suffix('.srt'))
    
    def _get_csv_path(self):
        """Get CSV file path for current file."""
        if not self.current_file:
            return None
        return str(Path(self.current_file).with_suffix('.csv'))
    
    def _on_closing(self):
        """Handle window closing event."""
        logger.info("Application closing sequence started.")
        if self.is_modified:
            if messagebox.askyesno("確認", "未保存の変更があります。保存せずに終了しますか？"):
                logger.warning("User chose to exit without saving changes.")
                self.root.destroy()
            else:
                logger.info("User cancelled application exit.")
        else:
            self.root.destroy()

    # Step 1: MP3 Conversion
    def _convert_to_mp3(self):
        """Convert selected media file to MP3."""
        if not self.current_file:
            messagebox.showwarning("警告", "まずファイルを選択してください。")
            return

        logger.info(f"Starting MP3 conversion for: {self.current_file}")

        if self.current_file.lower().endswith('.mp3'):
            messagebox.showinfo("情報", "既にMP3ファイルです。")
            return
        
        # Confirmation
        if not messagebox.askyesno(
            "MP3生成",
            f"以下のファイルをMP3に変換します:\n{os.path.basename(self.current_file)}\n\n続行しますか？"
        ):
            return
        
        # Start conversion in thread
        self.status_var.set("MP3変換中...")
        self._add_chat_message("system", "MP3変換を開始します...")
        
        thread = threading.Thread(target=self._process_mp3_conversion)
        thread.daemon = True
        thread.start()
    
    def _process_mp3_conversion(self):
        """Process MP3 conversion in background thread."""
        try:
            mp3_path = self.workflow.transcribe_service.convert_to_mp3(
                self.current_file,
                progress_callback=self._report_progress_message,
            )
            
            # Success message
            self._add_chat_message(
                "system",
                f"MP3変換が完了しました！\n生成ファイル: {mp3_path}"
            )
            
            self.root.after(0, lambda: self.status_var.set("MP3変換完了"))
            self.root.after(0, lambda: messagebox.showinfo(
                "成功",
                f"MP3ファイルを生成しました:\n{mp3_path}"
            ))
            
        except Exception as e:
            logger.error(f"MP3変換中にエラー: {e}", exc_info=True)
            self._add_chat_message("system", f"MP3変換エラー: {str(e)}")
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"MP3変換中にエラーが発生しました:\n{str(e)}"))
    
    def _process_mp3_then_srt(self):
        """Process MP3 generation followed by SRT generation."""
        try:
            progress_callback = self._report_progress_message
            mp3_path = self.workflow.transcribe_service.convert_to_mp3(
                self.current_file,
                progress_callback=progress_callback,
            )
            self._add_chat_message("system", "続けてテキスト起こしを開始します...")
            
            # Step 2: Generate SRT
            self.root.after(0, lambda: self.status_var.set("SRT生成中..."))
            
            transcript = self.workflow.generate_srt(
                mp3_path,
                keep_mp3=True,
                progress_callback=progress_callback,
            )
            self.transcript_segments = transcript.segments
            self.srt_content = transcript.srt_content
            
            # Format as Full Transcript
            full_transcript = self._format_transcript_for_viewer(transcript.segments)
            self.root.after(0, self._update_srt_viewer, full_transcript)
            
            self._add_chat_message(
                "system",
                f"SRT生成が完了しました！\n" +
                f"MP3ファイル: {mp3_path}\n" +
                f"SRTファイル: {transcript.srt_path}"
            )
            self.root.after(0, lambda: self.status_var.set("MP3+SRT生成完了"))
            
        except Exception as e:
            logger.error(f"MP3+SRT生成エラー: {e}", exc_info=True)
            self._add_chat_message("system", f"処理中にエラー: {str(e)}")
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"処理中にエラーが発生しました:\n{str(e)}"))
    
    # Step 2: SRT Generation
    def _generate_srt(self):
        """Generate SRT file from MP3/MP4."""
        if not self.current_file:
            messagebox.showwarning("警告", "まずファイルを選択してください。")
            return
        
        logger.info(f"Starting SRT generation for: {self.current_file}")
        
        # Check if MP3 exists for non-MP3 files
        need_mp3_generation = False
        if not self.current_file.lower().endswith('.mp3'):
            mp3_path = self._get_mp3_path()
            if not mp3_path or not os.path.exists(mp3_path):
                if messagebox.askyesno(
                    "MP3ファイルなし",
                    "MP3ファイルが見つかりません。\nMP3を生成してからテキスト起こしを実行しますか？\n\n" +
                    "「はい」: MP3生成 → SRT生成\n" +
                    "「いいえ」: キャンセル"
                ):
                    need_mp3_generation = True
                else:
                    return
        
        # Check environment
        if not os.getenv('AWS_ACCESS_KEY_ID'):
            messagebox.showerror("設定エラー", "AWS認証情報が設定されていません。")
            return
        
        if need_mp3_generation:
            # Generate MP3 first, then SRT
            self.status_var.set("MP3生成中...")
            self._add_chat_message("system", "MP3生成を開始します...")
            thread = threading.Thread(target=self._process_mp3_then_srt)
            thread.daemon = True
            thread.start()
        else:
            # Generate SRT directly
            self.status_var.set("SRT生成中...")
            self._add_chat_message("system", "テキスト起こしを開始します...")
            thread = threading.Thread(target=self._process_srt_generation)
            thread.daemon = True
            thread.start()
    
    def _process_srt_generation(self):
        """Process SRT generation in background."""
        try:
            transcript = self.workflow.generate_srt(
                self.current_file,
                keep_mp3=True,
                progress_callback=self._report_progress_message,
            )
            self.transcript_segments = transcript.segments
            self.srt_content = transcript.srt_content
            
            # Format as Full Transcript
            full_transcript = self._format_transcript_for_viewer(transcript.segments)
            self.root.after(0, self._update_srt_viewer, full_transcript)
            
            self._add_chat_message("system", f"SRT生成完了: {transcript.srt_path}")
            self.root.after(0, lambda: self.status_var.set("SRT生成完了"))
            
        except Exception as e:
            logger.error(f"SRT生成エラー: {e}", exc_info=True)
            self._add_chat_message("system", f"SRT生成エラー: {str(e)}")
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"SRT生成中にエラー:\n{str(e)}"))
    
    # Step 3: AI Suggestion (SRT required)
    def _generate_ai_suggestion(self):
        """Generate AI suggestion from existing SRT."""
        if not self.current_file:
            messagebox.showwarning("警告", "まずファイルを選択してください。")
            return
        
        logger.info(f"Starting AI suggestion for: {self.current_file}")
        
        # Check if SRT exists
        srt_path = self._get_srt_path()
        if not srt_path or not os.path.exists(srt_path):
            messagebox.showwarning(
                "SRTファイルなし",
                "SRTファイルが見つかりません。\nまず「② SRT生成」を実行してください。"
            )
            return
        
        if not self._ensure_ai_provider_ready():
            return
        
        self.status_var.set("AI提案生成中...")
        self._add_chat_message("system", f"AI分割提案を生成中... ({self._selected_ai_provider_label()})")

        ai_identity = self._capture_ai_identity()
        thread = threading.Thread(
            target=self._process_ai_suggestion_from_srt,
            args=(ai_identity["provider"], ai_identity["model"]),
        )
        thread.daemon = True
        thread.start()
    
    def _process_ai_suggestion_from_srt(self, provider: str, model: str):
        """Process AI suggestion from existing SRT."""
        try:
            suggestion = self.workflow.generate_suggestions(
                self.current_file,
                prefix=self.prefix_var.get().strip(),
                provider=provider,
                transcript=self._current_transcript_bundle(),
                progress_callback=self._report_progress_message,
            )
            self.transcript_segments = suggestion.transcript.segments
            self.srt_content = suggestion.transcript.srt_content
            full_transcript = self._format_transcript_for_viewer(self.transcript_segments)
            self.root.after(0, self._update_srt_viewer, full_transcript)
            
            # Load CSV
            self.root.after(0, self._load_csv_file, suggestion.csv_path)

            if suggestion.used_fallback:
                self._add_chat_message(
                    "system",
                    (suggestion.generation_message or "AI提案を生成できなかったため、自動分割案を保存しました。") +
                    "\n内容を確認し、必要なら手修正してください。"
                )
                self.root.after(0, lambda: self.status_var.set("自動分割案を保存"))
            else:
                self._add_chat_message(
                    "ai",
                    "AI分割提案を生成しました。内容を確認してください。",
                    provider=provider,
                    model=model,
                )
                self.root.after(0, lambda: self.status_var.set("AI提案完了"))
            
        except Exception as e:
            logger.error(f"AI提案エラー: {e}", exc_info=True)
            self._add_chat_message("system", f"AI提案エラー: {str(e)}")
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"AI提案中にエラー:\n{str(e)}"))
    
    # All-in-one execution
    def _execute_all_steps(self):
        """Execute all steps (MP3 → SRT → AI suggestion)."""
        if not self.current_file:
            messagebox.showwarning("警告", "まず動画ファイルを選択してください。")
            return
        
        logger.info(f"Starting all-in-one process for: {self.current_file}")
        
        # Check environment
        if not self._ensure_ai_provider_ready(require_aws=True):
            return
        
        if not messagebox.askyesno(
            "一括実行",
            "以下の処理を順番に実行します:\n\n"
            "1. MP3生成（MP4の場合）\n"
            "2. テキスト起こし（SRT生成）\n"
            "3. AI分割提案\n\n"
            "処理には数分かかる場合があります。\n続行しますか？"
        ):
            return
        
        self.status_var.set("一括処理中...")
        self._add_chat_message("system", "一括処理を開始します...")

        ai_identity = self._capture_ai_identity()
        thread = threading.Thread(
            target=self._process_all_steps,
            args=(ai_identity["provider"], ai_identity["model"]),
        )
        thread.daemon = True
        thread.start()
    
    def _process_all_steps(self, provider: str, model: str):
        """Process all steps in sequence."""
        try:
            self._add_chat_message("system", "一括処理の各ステップを順に実行します。進捗はここに表示します。")
            result = self.workflow.run_all_steps(
                self.current_file,
                prefix=self.prefix_var.get().strip(),
                provider=provider,
                progress_callback=self._report_progress_message,
            )
            self.transcript_segments = result.suggestion.transcript.segments
            self.srt_content = result.suggestion.transcript.srt_content
            full_transcript = self._format_transcript_for_viewer(self.transcript_segments)
            self.root.after(0, self._update_srt_viewer, full_transcript)
            
            # Load CSV
            self.root.after(0, self._load_csv_file, result.suggestion.csv_path)
            
            if result.suggestion.used_fallback:
                self._add_chat_message(
                    "system",
                    "一括処理は完了しましたが、AI提案は生成できませんでした。\n"
                    f"{result.suggestion.generation_message or '自動分割案を保存しました。'}\n"
                    f"生成ファイル:\n"
                    f"- MP3: {result.mp3_path or self._get_mp3_path()}\n"
                    f"- SRT: {result.suggestion.transcript.srt_path}\n"
                    f"- CSV: {result.suggestion.csv_path}\n\n"
                    "このCSVは自動分割案です。内容を確認し、必要なら修正してください。"
                )
                self.root.after(0, lambda: self.status_var.set("一括処理完了（自動分割案）"))
            else:
                self._add_chat_message(
                    "ai",
                    "一括処理が完了しました！\n"
                    f"生成ファイル:\n"
                    f"- MP3: {result.mp3_path or self._get_mp3_path()}\n"
                    f"- SRT: {result.suggestion.transcript.srt_path}\n"
                    f"- CSV: {result.suggestion.csv_path}\n\n"
                    "提案内容を確認・編集してから「実行」で分割してください。",
                    provider=provider,
                    model=model,
                )
                self.root.after(0, lambda: self.status_var.set("一括処理完了"))
            
        except Exception as e:
            logger.error(f"一括処理エラー: {e}", exc_info=True)
            self._add_chat_message("system", f"エラー: {str(e)}")
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"一括処理中にエラー:\n{str(e)}"))
    
    # Old AI Feature Methods (deprecated but kept for compatibility)
    def _start_ai_suggestion(self):
        """Start AI suggestion process."""
        if not self.current_file:
            messagebox.showwarning("警告", "まず動画ファイルを選択してください。")
            return
        
        logger.info(f"Starting legacy AI suggestion for: {self.current_file}")
        
        # Check environment variables
        import os
        if not self._ensure_ai_provider_ready(require_aws=True):
            return
        
        # Confirmation dialog
        if not messagebox.askyesno(
            "AI分割提案",
            "AI分割提案を実行します。\n"
            "この処理には数分かかる場合があります。\n\n"
            "1. AWS Transcribeでテキスト起こし\n"
            f"2. {self._selected_ai_provider_label()}で分割ポイントを提案\n"
            "3. CSVファイルを自動生成\n\n"
            "続行しますか？"
        ):
            return
        
        # Start processing in thread
        self.status_var.set("AI処理中...")
        self._add_chat_message("system", "AI分割提案を開始します...")

        ai_identity = self._capture_ai_identity()
        thread = threading.Thread(
            target=self._process_ai_suggestion,
            args=(ai_identity["provider"], ai_identity["model"]),
        )
        thread.daemon = True
        thread.start()
    
    def _process_ai_suggestion(self, provider: str, model: str):
        """Process AI suggestion in background thread."""
        try:
            # Step 1: Transcribe
            self._add_chat_message("system", "ステップ1/3: テキスト起こし中...")
            transcript = self.workflow.generate_srt(
                self.current_file,
                keep_mp3=True,
                progress_callback=self._report_progress_message,
            )
            self.transcript_segments = transcript.segments
            self.srt_content = transcript.srt_content
            
            # Format as Full Transcript (like mp4-to-mp3-web)
            full_transcript = self._format_transcript_for_viewer(transcript.segments)
            self.root.after(0, self._update_srt_viewer, full_transcript)
            
            # Step 2: AI suggestion
            self._add_chat_message("system", "ステップ2/3: AI分割提案を生成中...")
            suggestion = self.workflow.generate_suggestions(
                self.current_file,
                prefix=self.prefix_var.get().strip(),
                provider=provider,
                transcript=transcript,
                progress_callback=self._report_progress_message,
            )
            
            # Step 3: Load CSV
            self._add_chat_message("system", "ステップ3/3: 提案をロード中...")
            
            # Load the generated CSV
            self.root.after(0, self._load_csv_file, suggestion.csv_path)

            if suggestion.used_fallback:
                self._add_chat_message(
                    "system",
                    f"AI提案は生成できませんでした。\n"
                    f"{suggestion.generation_message or '自動分割案を保存しました。'}\n"
                    f"生成されたファイル:\n"
                    f"- SRTファイル: {transcript.srt_path}\n"
                    f"- CSVファイル: {suggestion.csv_path}\n\n"
                    "このCSVは自動分割案です。必要なら修正してから分割を実行してください。"
                )
                self.root.after(0, lambda: self.status_var.set("自動分割案を保存"))
            else:
                self._add_chat_message(
                    "ai",
                    f"AI分割提案が完了しました！\n"
                    f"生成されたファイル:\n"
                    f"- SRTファイル: {transcript.srt_path}\n"
                    f"- CSVファイル: {suggestion.csv_path}\n\n"
                    f"提案内容を確認・編集してから「実行」ボタンで分割を実行してください。",
                    provider=provider,
                    model=model,
                )
                self.root.after(0, lambda: self.status_var.set("AI提案完了"))
            
        except Exception as e:
            logger.error(f"AI分割提案中にエラー: {e}", exc_info=True)
            self._add_chat_message("system", f"エラーが発生しました: {str(e)}")
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"AI分割提案中にエラーが発生しました:\n{str(e)}"))
    
    def _request_re_suggestion(self, event=None):
        """Request re-suggestion from AI with user feedback."""
        if self._re_suggestion_in_progress:
            self.status_var.set("再提案の完了を待ってください。")
            return "break" if event else None

        # Check if SRT exists (more flexible than checking transcript_segments)
        srt_path = self._get_srt_path()
        if srt_path and os.path.exists(srt_path):
            # Load SRT if not loaded
            if not self.transcript_segments:
                transcript = self.workflow.load_existing_srt(self.current_file)
                self.transcript_segments = transcript.segments
                self.srt_content = transcript.srt_content
                full_transcript = self._format_transcript_for_viewer(self.transcript_segments)
                self._update_srt_viewer(full_transcript)
        
        if not self.transcript_segments:
            messagebox.showinfo("情報", "まず「② SRT生成」を実行してください。")
            return
        
        # Get user feedback
        feedback = self.chat_input.get("1.0", tk.END).strip()
        if not feedback:
            self.status_var.set("再提案の要望を入力してください。")
            messagebox.showinfo("情報", "再提案の要望を入力してください。")
            return "break" if event else None
        
        self._add_chat_message("user", feedback)
        self.chat_input.delete("1.0", tk.END)
        
        # Process re-suggestion in thread
        self.status_var.set("再提案を生成中...")
        self._re_suggestion_in_progress = True
        self.re_suggestion_button.config(state=tk.DISABLED)
        ai_identity = self._capture_ai_identity()
        thread = threading.Thread(
            target=self._process_re_suggestion,
            args=(feedback, ai_identity["provider"], ai_identity["model"]),
        )
        thread.daemon = True
        thread.start()
        
        # Prevent default behavior
        return "break" if event else None
    
    def _process_re_suggestion(self, feedback: str, provider: str, model: str):
        """Process re-suggestion with user feedback."""
        try:
            ai_label = format_ai_sender_label(provider, model)
            self._add_chat_message("system", f"再提案を生成中... ({ai_label})")
            context = self.workflow.build_chat_context(self.chat_history)
            suggestion = self.workflow.regenerate_suggestions(
                self.current_file,
                feedback,
                context=context,
                prefix=self.prefix_var.get().strip(),
                provider=provider,
                transcript=self._current_transcript_bundle(),
                progress_callback=self._report_progress_message,
            )
            self.transcript_segments = suggestion.transcript.segments
            self.srt_content = suggestion.transcript.srt_content
            
            # Load the new CSV
            self.root.after(0, self._load_csv_file, str(suggestion.csv_path))

            explanation = self.workflow.build_split_explanation(
                str(suggestion.csv_path),
                feedback,
                transcript=suggestion.transcript,
            )
            
            self._add_chat_message(
                "ai",
                explanation,
                provider=provider,
                model=model,
            )
            self.root.after(0, lambda: self.status_var.set("再提案完了"))
            
            # Save chat history after re-suggestion
            self._save_chat_history()
            
        except Exception as e:
            logger.error(f"再提案中にエラー: {e}", exc_info=True)
            ai_label = format_ai_sender_label(provider, model)
            self._add_chat_message(
                "system",
                f"再提案中にエラーが発生しました。使用AI: {ai_label}\n{str(e)}",
            )
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(
                0,
                lambda e=e, ai_label=ai_label: messagebox.showerror(
                    "エラー",
                    f"再提案エラー ({ai_label}):\n{str(e)}",
                ),
            )
        finally:
            self._re_suggestion_in_progress = False
            self.root.after(
                0,
                lambda: self.re_suggestion_button.config(state=tk.NORMAL),
            )
    
    def _send_chat_message(self, event=None):
        """Send chat message for consultation."""
        message = self.chat_input.get("1.0", tk.END).strip()
        if not message:
            return "break" if event else None
        
        # Add user message
        self._add_chat_message("user", message)
        self.chat_input.delete("1.0", tk.END)
        
        # Save chat history
        self._save_chat_history()
        
        # Process as consultation (not re-suggestion)
        ai_identity = self._capture_ai_identity()
        thread = threading.Thread(
            target=self._process_chat_message,
            args=(message, ai_identity["provider"], ai_identity["model"]),
        )
        thread.daemon = True
        thread.start()
        
        # Prevent default behavior
        return "break" if event else None
    
    def _process_chat_message(self, message: str, provider: str, model: str):
        """Process chat message with AI."""
        try:
            # Check if SRT exists
            srt_path = self._get_srt_path()
            has_srt = srt_path and os.path.exists(srt_path)
            
            if not self.current_file:
                response = "まず動画ファイルを選択してください。"
            elif not has_srt:
                response = "まず「② SRT生成」または「③ AI提案」ボタンでテキスト起こしを実行してください。"
            else:
                # Use AI to answer the question about the video content
                ai_processor = self._create_ai_processor()
                
                # Load segments if needed
                if not self.transcript_segments:
                    from splitter.core.ai.splitter import AISplitter
                    ai_splitter = AISplitter(
                        provider=provider,
                        require_api=False,
                    )
                    self.transcript_segments = ai_splitter.parse_srt_file(srt_path)
                    ai_processor.transcript_segments = self.transcript_segments
                
                csv_path = self._get_csv_path()
                response = ai_processor.process_consultation(
                    message,
                    srt_path,
                    csv_path,
                    conversation_history=self.chat_history,
                    provider=provider,
                )
            
            self._add_chat_message("ai", response, provider=provider, model=model)
            
        except Exception as e:
            logger.error(f"チャット処理中にエラー: {e}", exc_info=True)
            self._add_chat_message("system", f"エラー: {str(e)}")
            self.root.after(0, lambda e=e: messagebox.showerror("チャットエラー", f"エラー:\n{str(e)}"))
    
    def _add_chat_message(
        self,
        sender: str,
        message: str,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ):
        """Add message to chat display."""
        timestamp = datetime.now().strftime("%H:%M")
        entry: Dict[str, str] = {
            "sender": sender,
            "message": message,
            "timestamp": timestamp,
        }
        if sender == "ai":
            if provider:
                entry["provider"] = provider
            if model:
                entry["model"] = model

        def update_chat():
            self.chat_display.config(state=tk.NORMAL)
            self._render_chat_entry(entry)
            
            # Auto scroll to bottom
            self.chat_display.see(tk.END)
            self.chat_display.config(state=tk.DISABLED)
            
            # Save to history and persist the full conversation, including AI replies.
            self.chat_history.append(entry)
            if self.current_file:
                self._save_chat_history()
        
        # Update in main thread
        self.root.after(0, update_chat)

    def _report_progress_message(self, message: str):
        """Report background progress to the chat log and status bar."""
        self._add_chat_message("system", message)
        summary = message.splitlines()[0].strip()
        if len(summary) > 80:
            summary = f"{summary[:77]}..."
        self.root.after(0, lambda text=summary: self.status_var.set(text))
    
    def _update_srt_viewer(self, content: str):
        """Update SRT viewer with content."""
        self.srt_viewer.config(state=tk.NORMAL)
        self.srt_viewer.delete(1.0, tk.END)
        self.srt_viewer.insert(1.0, content)
        self.srt_viewer.config(state=tk.DISABLED)
    
    def _clear_chat_history(self):
        """Clear chat history."""
        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.delete(1.0, tk.END)
        self.chat_display.config(state=tk.DISABLED)
        self.chat_history.clear()
        self._add_chat_message("system", "チャット履歴をクリアしました。")
        # Also clear saved chat history
        self._save_chat_history()
    
    def _save_chat_history(self):
        """Save chat history to JSON file."""
        if not self.current_file:
            return

        try:
            chat_path = self._create_ai_processor().save_chat_history(self.current_file, self.chat_history)
            self._remember_chat_history_dir(Path(chat_path))
            logger.info(f"Chat history saved to: {chat_path}")
        except Exception as e:
            logger.error(f"Failed to save chat history: {e}")
    
    def _load_chat_history_from_file_dialog(self):
        """Load chat history from a JSON file selected via file dialog."""
        file_path = filedialog.askopenfilename(
            title="チャット履歴ファイルを選択",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            defaultextension=".json",
            initialdir=self._get_saved_chat_history_dir(),
        )
        if file_path:
            self._load_chat_history_from_path(Path(file_path))

    def _load_chat_history(self):
        """Load chat history from the default JSON file for the current media."""
        if not self.current_file:
            return

        chat_path = self._create_ai_processor().get_chat_history_path(self.current_file)
        if chat_path.exists():
            self._load_chat_history_from_path(chat_path)
            return

        self.chat_history = []
        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.delete(1.0, tk.END)
        self._render_chat_entry(
            {
                "sender": "system",
                "message": "AIアシスタントへようこそ！動画ファイルを選択して「AI分割提案」ボタンをクリックすると、自動的にテキスト起こしと分割提案を行います。",
                "timestamp": datetime.now().strftime("%H:%M"),
            }
        )
        self.chat_display.config(state=tk.DISABLED)
        self.chat_display.see(tk.END)

    def _load_chat_history_from_path(self, file_path: Path):
        """Load chat history from a given JSON file path."""
        try:
            data = self._create_ai_processor().load_chat_history(str(file_path))
            
            # Allow loading even if file doesn't match current media
            loaded_from_file = data.get('file', 'unknown')
            self.chat_history = data.get('history', [])
            
            # Restore chat display
            self.chat_display.config(state=tk.NORMAL)
            self.chat_display.delete(1.0, tk.END)
            
            for msg in self.chat_history:
                self._render_chat_entry(msg)

            self.chat_display.config(state=tk.DISABLED)
            self.chat_display.see(tk.END)
            
            self.status_var.set(f"チャット履歴をロードしました: {os.path.basename(file_path)}")
            logger.info(f"Chat history loaded from: {file_path}")
            self._remember_chat_history_dir(file_path)
            
        except Exception as e:
            logger.error(f"Failed to load chat history from {file_path}: {e}")
            messagebox.showerror("エラー", f"チャット履歴の読み込みに失敗しました:\n{e}")

    def _export_srt(self):
        """Export SRT file."""
        if not self.srt_content:
            messagebox.showinfo("情報", "エクスポートするSRTデータがありません。")
            return
        
        file_path = filedialog.asksaveasfilename(
            defaultextension=".srt",
            filetypes=[("SRT files", "*.srt"), ("All files", "*.*")]
        )
        
        if file_path:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(self.srt_content)
            messagebox.showinfo("成功", f"SRTファイルをエクスポートしました:\n{file_path}")
    
    # Original methods (simplified versions from tk_splitter.py)
    def _browse_input_dir(self):
        """Browse for input directory."""
        directory = filedialog.askdirectory(
            initialdir=self.input_dir_var.get(),
            title="入力ディレクトリを選択"
        )
        if directory:
            self.input_dir_var.set(directory)
            try:
                config_manager.set("General", "input_dir", directory)
            except Exception as exc:
                logger.warning("入力ディレクトリ設定の保存に失敗しました: %s", exc)
            self._refresh_file_list()

    def _browse_output_dir(self):
        """Browse for output directory."""
        directory = filedialog.askdirectory(
            initialdir=self.output_dir_var.get() or self.input_dir_var.get(),
            title="出力ディレクトリを選択"
        )
        if directory:
            self.output_dir_var.set(directory)
            self._save_general_setting("splitter_output_dir", directory)

    def _on_output_dir_focus_out(self, event=None):
        """Persist manually edited output directories."""
        output_dir = (self.output_dir_var.get() or "").strip()
        if output_dir:
            self._save_general_setting("splitter_output_dir", output_dir)
    
    def _on_input_dir_changed(self, *args):
        """Handle input directory change."""
        input_dir = self.input_dir_var.get()
        if input_dir:
            self.output_dir_var.set(os.path.join(input_dir, "results"))

    def _on_ai_provider_selected(self, event=None):
        """Persist the selected AI provider."""
        self._save_general_setting("splitter_ai_provider", self._get_selected_ai_provider())
    
    def _refresh_file_list(self):
        """Refresh file list in combo box."""
        input_dir = self.input_dir_var.get()
        if not os.path.exists(input_dir):
            return
        
        # Find media files
        media_files = []
        for ext in ["*.mp4", "*.mp3", "*.wav", "*.m4a"]:
            media_files.extend(Path(input_dir).glob(ext))
        media_files = sorted(media_files)

        # Update combo box
        file_names = [f.name for f in media_files]
        self.file_combo["values"] = file_names
        self._save_general_setting("input_dir", input_dir)

        if not file_names:
            self.file_var.set("")
            self._update_window_title()
            return

        preferred_file = self.file_var.get() or self._get_general_setting("splitter_last_selected_file", "")
        if preferred_file in file_names:
            self.file_var.set(preferred_file)
        else:
            self.file_var.set(file_names[0])
        self._on_file_selected()
    
    def _on_file_selected(self, event=None):
        """Handle file selection."""
        file_name = self.file_var.get()
        if not file_name:
            self._update_window_title()
            return

        input_dir = self.input_dir_var.get()
        file_stem = Path(file_name).stem
        self._update_window_title(file_name)

        # Set file name prefix automatically from file stem
        self.prefix_var.set(file_stem)
        logger.info(f"File name prefix set to: {file_stem}")

        # Set current file directly from selection
        self.current_file = os.path.join(input_dir, file_name)
        self._save_general_setting("splitter_last_selected_file", file_name)
        logger.info(f"File selected: {self.current_file}")

        # Load corresponding CSV if exists
        csv_path = os.path.join(input_dir, file_stem + ".csv")
        if os.path.exists(csv_path):
            self._load_csv_file(csv_path)
        else:
            self.data_list.clear()
            self._refresh_table()

        # Load SRT if exists
        srt_path = os.path.join(input_dir, file_stem + ".srt")
        if os.path.exists(srt_path):
            with open(srt_path, 'r', encoding='utf-8') as f:
                self.srt_content = f.read()
                self._update_srt_viewer(self.srt_content)

        # Load chat history if exists
        self._load_chat_history()

        self.status_var.set(f"選択: {file_name}")
    
    def _add_row(self):
        """Add new row to data."""
        new_row = build_empty_split_row()
        self.data_list.append(new_row)
        self._refresh_table()
        self.is_modified = True
    
    def _delete_row(self):
        """Delete selected row."""
        selection = self.tree.selection()
        if not selection:
            return
        
        # Get index
        item = selection[0]
        index = self.tree.index(item)
        
        # Delete from data
        del self.data_list[index]
        self._refresh_table()
        self.is_modified = True
    
    def _load_csv(self):
        """Load CSV file."""
        file_path = filedialog.askopenfilename(
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if file_path:
            self._load_csv_file(file_path)
    
    def _load_csv_file(self, file_path: str):
        """Load CSV file from path."""
        logger.info(f"Loading CSV from: {file_path}")
        try:
            # load_csv returns a list of dictionaries
            self.data_list = load_csv(file_path)
            
            self._refresh_table()
            self.is_modified = False
            self.status_var.set(f"CSVロード完了: {os.path.basename(file_path)}")
            logger.info(f"Successfully loaded {len(self.data_list)} rows from {file_path}")
        except Exception as e:
            logger.error(f"CSV読み込みエラー: {e}")
            
            # Try alternative loading method
            try:
                import pandas as pd
                df = pd.read_csv(file_path, dtype={'ID': str})
                self.data_list = df.to_dict('records')
                self._refresh_table()
                self.is_modified = False
                self.status_var.set(f"CSVロード完了: {os.path.basename(file_path)}")
                logger.info(f"Successfully loaded {len(self.data_list)} rows from {file_path} using pandas fallback.")
            except Exception as e2:
                logger.error(f"代替CSV読み込みもエラー: {e2}")
                messagebox.showerror("エラー", f"CSV読み込みエラー:\n{str(e)}")
    
    def _save_csv(self):
        """Save CSV file."""
        if not self.current_file:
            messagebox.showwarning("警告", "ファイルが選択されていません。")
            return
        
        csv_path = Path(self.current_file).with_suffix('.csv')
        logger.info(f"Saving data for '{self.current_file}' to '{csv_path}'")
        
        try:
            # save_csv expects (data_list, input_file)
            save_csv(self.data_list, self.current_file)
            self.is_modified = False
            self.status_var.set(f"CSV保存完了: {csv_path.name}")
            logger.info(f"Successfully saved {len(self.data_list)} rows to {csv_path}")
            messagebox.showinfo("成功", f"CSVを保存しました:\n{csv_path}")
        except Exception as e:
            logger.error(f"CSV保存エラー: {e}")
            messagebox.showerror("エラー", f"CSV保存エラー:\n{str(e)}")
    
    def _validate_data(self):
        """Validate data."""
        logger.info("Validating data...")
        if not self.data_list:
            messagebox.showinfo("情報", "検証するデータがありません。")
            return
        
        # Check unique fields
        for i in range(len(self.data_list)):
            is_valid, error = validate_unique_fields(self.data_list, i)
            if not is_valid:
                messagebox.showerror("検証エラー", f"行 {i+1}: {error}")
                return
        
        # Check time order
        is_valid, error = validate_time_order(self.data_list)
        if not is_valid:
            messagebox.showerror("検証エラー", error)
            return
        
        logger.info("Data validation successful.")
        messagebox.showinfo("検証成功", "データの検証が成功しました。")
    
    def _execute_split(self):
        """Execute file split."""
        if not self.current_file:
            messagebox.showwarning("警告", "ファイルが選択されていません。")
            return
        
        if not self.data_list:
            messagebox.showwarning("警告", "分割データがありません。")
            return
        
        logger.info(f"Starting split process for '{self.current_file}'")
        
        # Validate first
        self._validate_data()
        
        # Save CSV
        self._save_csv()
        
        # Get parameters
        current_file = self.current_file
        file_stem = Path(current_file).stem
        input_dir = self.input_dir_var.get()
        output_dir = self.output_dir_var.get() or os.path.join(input_dir, "results")
        
        # Execute in thread
        self.status_var.set("分割処理中...")
        thread = threading.Thread(
            target=self._execute_split_thread,
            args=(current_file, file_stem, input_dir, output_dir)
        )
        thread.daemon = True
        thread.start()
    
    def _execute_split_thread(self, current_file: str, file_stem: str, input_dir: str, output_dir: str):
        """Execute split in thread."""
        try:
            process_files(
                file_name_stem=file_stem,
                selected_file_path=current_file,
                input_dir=input_dir,
                output_dir=output_dir,
                max_workers=config_manager.getint("Splitter", "default_workers", 8)
            )
            
            self.root.after(0, lambda: self.status_var.set("分割完了"))
            self.root.after(0, lambda: messagebox.showinfo("成功", f"ファイル分割が完了しました。\n出力: {output_dir}"))
            
        except Exception as e:
            logger.error(f"分割エラー: {e}", exc_info=True)
            self.root.after(0, lambda: self.status_var.set("エラー"))
            self.root.after(0, lambda e=e: messagebox.showerror("エラー", f"分割エラー:\n{str(e)}"))
    
    def _refresh_table(self):
        """Refresh table display."""
        # Clear table
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # Add data
        for row in self.data_list:
            values = ["▶"] + [row.get(col, "") for col in DATA_COLUMN_NAMES]
            self.tree.insert("", tk.END, values=values)
    
    def _on_tree_click(self, event):
        """Handle single click — play media if ▶ column was clicked."""
        region = self.tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        column = self.tree.identify_column(event.x)
        # column is "#1", "#2", ... — ▶ is #1
        if column != "#1":
            return
        item = self.tree.identify_row(event.y)
        if not item:
            return
        index = self.tree.index(item)
        self._play_media_at_position(index)

    def _play_media_at_position(self, index: int):
        """Play the original media file from the start position of the given row."""
        if not self.current_file:
            messagebox.showwarning("警告", "ファイルが選択されていません。")
            return
        if not os.path.exists(self.current_file):
            messagebox.showerror("エラー", f"ファイルが見つかりません:\n{self.current_file}")
            return

        # Calculate start time: previous row's end time (or 0 for first row)
        start_seconds = 0.0
        if index > 0 and index <= len(self.data_list):
            prev_end = self.data_list[index - 1].get("終了時刻", "")
            start_seconds = self._hhmmss_to_seconds(prev_end)

        # Resolve ffplay executable (similar to ffmpeg resolution)
        is_wsl = os.path.exists("/proc/sys/fs/binfmt_misc/WSLInterop")
        if is_wsl:
            ffplay_cmd = shutil.which("ffplay.exe")
            if not ffplay_cmd:
                # Try common path
                common = "/mnt/c/ffmpeg/bin/ffplay.exe"
                ffplay_cmd = common if os.path.exists(common) else None
        else:
            ffplay_cmd = shutil.which("ffplay")

        if not ffplay_cmd:
            messagebox.showerror("エラー", "ffplay が見つかりません。ffmpeg をインストールしてください。")
            return

        # Build file path for ffplay
        file_path = self.current_file
        if is_wsl and ffplay_cmd.endswith(".exe"):
            try:
                file_path = subprocess.check_output(
                    ["wslpath", "-w", file_path], text=True
                ).strip()
            except Exception:
                pass

        cmd = [ffplay_cmd, "-ss", str(start_seconds), "-autoexit", file_path]
        logger.info(f"Playing media: {' '.join(cmd)}")
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.status_var.set(f"再生中: {os.path.basename(self.current_file)} ({self._seconds_to_hhmmss(start_seconds)}〜)")
        except Exception as e:
            logger.error(f"Failed to play media: {e}")
            messagebox.showerror("エラー", f"再生に失敗しました:\n{e}")

    @staticmethod
    def _hhmmss_to_seconds(time_str: str) -> float:
        """Convert HH:MM:SS to seconds."""
        try:
            parts = time_str.split(":")
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
        except (ValueError, AttributeError):
            pass
        return 0.0

    @staticmethod
    def _seconds_to_hhmmss(seconds: float) -> str:
        """Convert seconds to HH:MM:SS."""
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def _on_double_click(self, event):
        """Handle double click on table (skip if ▶ column)."""
        column = self.tree.identify_column(event.x)
        if column == "#1":
            return  # ▶ column — already handled by single click
        selection = self.tree.selection()
        if selection:
            self._edit_selected_row()

    def _on_tree_select(self, event):
        """Handle tree selection."""
        selection = self.tree.selection()
        if selection:
            item = selection[0]
            index = self.tree.index(item)
            if 0 <= index < len(self.data_list):
                row_data = self.data_list[index]
                self._update_detail_view(row_data)
    
    def _edit_selected_row(self):
        """Edit selected row."""
        selection = self.tree.selection()
        if not selection:
            return
        
        item = selection[0]
        index = self.tree.index(item)
        
        if 0 <= index < len(self.data_list):
            row_data = self.data_list[index]
            self._update_detail_view(row_data)
    
    def _update_detail_view(self, row_data: Dict[str, str]):
        """Update detail view with row data."""
        for col in DATA_COLUMN_NAMES:
            if col == COLUMN_COMMENT:
                self.comment_text.delete(1.0, tk.END)
                self.comment_text.insert(1.0, row_data.get(col, ""))
            else:
                self.detail_vars[col].set(row_data.get(col, ""))
    
    def _update_from_detail(self):
        """Update data from detail view."""
        selection = self.tree.selection()
        if not selection:
            messagebox.showwarning("警告", "更新する行を選択してください。")
            return
        
        item = selection[0]
        index = self.tree.index(item)
        
        if 0 <= index < len(self.data_list):
            # Update data
            for col in DATA_COLUMN_NAMES:
                if col == COLUMN_COMMENT:
                    self.data_list[index][col] = self.comment_text.get(1.0, tk.END).strip()
                else:
                    self.data_list[index][col] = self.detail_vars[col].get()
            
            # Refresh table
            self._refresh_table()
            self.is_modified = True
            self.status_var.set("データを更新しました")


def main():
    """Main entry point."""
    try:
        root = tk.Tk()
        app = SplitterAIApp(root)
        root.mainloop()
    except Exception:
        logger.critical("Application crashed with an unhandled exception.", exc_info=True)
        traceback.print_exc()
        messagebox.showerror("Fatal Error", f"A fatal error occurred. See log for details.")


if __name__ == "__main__":
    main()
