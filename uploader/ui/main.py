"""
Improved TKinter version of the uploader GUI application.
Uses the core modules for business logic with enhanced UI/UX.
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import os
import webbrowser
from pathlib import Path
from datetime import datetime
import logging
import threading
from typing import Optional, List, Callable

from common.ini import config_manager

# Import core modules
from uploader.core.data.manager import DataManager, COLUMN_NAMES
from uploader.core.validation.file_validator import FileValidator
from uploader.core.api.course import CourseAPI
from uploader.core.data.models import UploadDataInfo, FileValidationResult
from uploader.app.workflow import UploaderWorkflowService

logger = logging.getLogger(__name__)

# Upload session page of the course site (set UPLOAD_SESSION_URL in .env)
UPLOAD_SESSION_URL = os.getenv("UPLOAD_SESSION_URL", "")
TREE_COLUMN_NAMES = ["status"] + [column for column in COLUMN_NAMES if column != "status"]


class ProgressDialog:
    """Progress dialog for long-running operations."""

    def __init__(self, parent, title: str, message: str, maximum: int = 100):
        self.dialog = tk.Toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry("500x450")
        self.dialog.transient(parent)
        self.dialog.grab_set()

        # Center the dialog
        self.dialog.update_idletasks()
        x = (self.dialog.winfo_screenwidth() // 2) - (250)
        y = (self.dialog.winfo_screenheight() // 2) - (225)
        self.dialog.geometry(f"+{x}+{y}")

        # Create content
        frame = ttk.Frame(self.dialog, padding="20")
        frame.pack(fill=tk.BOTH, expand=True)

        self.message_label = ttk.Label(frame, text=message)
        self.message_label.pack(pady=(0, 10))

        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(
            frame,
            variable=self.progress_var,
            maximum=maximum,
            length=450
        )
        self.progress_bar.pack(fill=tk.X, pady=(0, 10))

        # Scrollable log area to show all items
        self.log_text = scrolledtext.ScrolledText(
            frame, height=16, width=55, state=tk.DISABLED,
            font=("Consolas", 9)
        )
        self.log_text.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        self.cancel_button = ttk.Button(frame, text="Cancel", command=self.cancel)
        self.cancel_button.pack()

        self._cancel_event = threading.Event()
        self._destroyed = False

        # Intercept window close button (X) as cancel
        self.dialog.protocol("WM_DELETE_WINDOW", self.cancel)

    @property
    def cancelled(self):
        return self._cancel_event.is_set()

    def update(self, value: float, message: str = ""):
        """Update progress."""
        if self._destroyed:
            return
        self.progress_var.set(value)
        if message:
            self.log_text.config(state=tk.NORMAL)
            self.log_text.insert(tk.END, message + "\n")
            self.log_text.see(tk.END)
            self.log_text.config(state=tk.DISABLED)
        self.dialog.update()

    def cancel(self):
        """Request cancellation. Dialog stays open until threads finish."""
        self._cancel_event.set()
        self.cancel_button.config(state=tk.DISABLED)
        self.message_label.config(text="Cancelling... waiting for running uploads to finish")

    def close(self):
        """Close dialog."""
        if not self._destroyed:
            self._destroyed = True
            self.dialog.destroy()


class ImprovedUploaderApp:
    """Improved TKinter application for video uploader."""
    
    # Column display configuration
    COLUMN_CONFIG = {
        'status': {'width': 70, 'label': 'Status'},
        'updated': {'width': 120, 'label': 'Updated'},
        'course': {'width': 100, 'label': 'Course'},
        'title': {'width': 200, 'label': 'Title'},
        'list_comment': {'width': 150, 'label': 'List Comment'},
        'free_comment': {'width': 150, 'label': 'Free Comment'},
        'detail_comment': {'width': 150, 'label': 'Detail Comment'},
        'admin_memo': {'width': 150, 'label': 'Admin Memo'},
        'is_free': {'width': 60, 'label': 'Free'},
        'view_order': {'width': 80, 'label': 'Order'},
        'is_active': {'width': 60, 'label': 'Active'},
        'reviewed': {'width': 60, 'label': 'Review'},
        'movie': {'width': 200, 'label': 'Movie'},
        'thumbnail': {'width': 200, 'label': 'Thumbnail'},
        'result_detail': {'width': 200, 'label': 'Result'},
    }
    
    def __init__(self, root):
        """Initialize the application."""
        self.root = root
        self.root.title("動画アップローダー - Improved")
        self.root.geometry("1400x950")
        
        # Set application icon if available
        try:
            self.root.iconbitmap('icon.ico')
        except:
            pass
        
        # Initialize data manager
        self.csv_path = "uploader/upload_data/upload_info.csv"
        os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
        logger.info(f"Loading data from: {self.csv_path}")
        self.data_manager = DataManager(self.csv_path)
        logger.info(f"Loaded {len(self.data_manager)} records")
        
        # Current selection
        self.current_row = None

        # Upload state guard
        self._uploading = False
        self.workflow = UploaderWorkflowService()
        
        # Settings from environment
        self.domain = os.getenv("UPLOAD_URL", "")
        self.session_id = os.getenv("SESSION_ID", "")
        self.session_value = os.getenv("SESSION_VALUE", "")
        self.default_course = os.getenv("DEFAULT_COURSE", "")
        
        # Load max concurrent uploads from environment variable if set
        # Check for DEFAULT_WORKERS first, then MAX_CONCURRENT_UPLOADS
        self.default_max_concurrent = 3  # Default value
        env_max_concurrent = os.getenv("DEFAULT_WORKERS") or os.getenv("MAX_CONCURRENT_UPLOADS")
        if env_max_concurrent:
            try:
                max_concurrent = int(env_max_concurrent)
                # Reasonable limits - allow up to 32 concurrent uploads
                if max_concurrent > 32:
                    max_concurrent = 32
                    logger.info(f"DEFAULT_WORKERS/MAX_CONCURRENT_UPLOADS capped at 32 for uploads (was {env_max_concurrent})")
                elif max_concurrent < 1:
                    max_concurrent = 1
                
                self.default_max_concurrent = max_concurrent
                logger.info(f"Loaded concurrent uploads from environment: {max_concurrent}")
            except ValueError:
                logger.warning(f"Invalid DEFAULT_WORKERS/MAX_CONCURRENT_UPLOADS value in environment: {env_max_concurrent}")
        
        # Load upload timeout from environment
        self.upload_timeout = 60  # Default 60 seconds
        env_upload_timeout = os.getenv("UPLOAD_TIMEOUT")
        if env_upload_timeout:
            try:
                self.upload_timeout = int(env_upload_timeout)
                logger.info(f"Loaded upload timeout from environment: {self.upload_timeout} seconds")
            except ValueError:
                logger.warning(f"Invalid UPLOAD_TIMEOUT value in environment: {env_upload_timeout}")
        
        # Setup styles
        self.setup_styles()
        
        # Create GUI
        self.setup_ui()
        
        # Setup keyboard shortcuts
        self.setup_shortcuts()
        
        # Load initial data
        self.refresh_table()
        
    def setup_styles(self):
        """Setup custom styles for ttk widgets."""
        style = ttk.Style()
        style.theme_use('clam')
        
        # Configure colors
        style.configure('Treeview', 
                       background='white',
                       foreground='black',
                       rowheight=25,
                       fieldbackground='white')
        style.map('Treeview', background=[('selected', '#0078d4')])
        
        # Configure heading style
        style.configure('Treeview.Heading',
                       background='#f0f0f0',
                       foreground='black',
                       relief='flat')
        style.map('Treeview.Heading',
                 background=[('active', '#e0e0e0')])
        
        # Success/Error labels
        style.configure('Success.TLabel', foreground='green')
        style.configure('Error.TLabel', foreground='red')
        
    def setup_ui(self):
        """Setup the main UI components."""
        # Create menu bar
        self.create_menu_bar()
        
        # Create main container with padding
        main_frame = ttk.Frame(self.root, padding="5")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure grid weights
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.columnconfigure(0, weight=1)
        
        # Create notebook for tabbed interface
        self.notebook = ttk.Notebook(main_frame)
        self.notebook.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        main_frame.rowconfigure(0, weight=1)
        
        # Create tabs
        self.data_tab = ttk.Frame(self.notebook)
        self.settings_tab = ttk.Frame(self.notebook)
        
        self.notebook.add(self.data_tab, text="Data Management")
        self.notebook.add(self.settings_tab, text="Settings")
        
        # Setup data tab
        self.setup_data_tab()
        
        # Setup settings tab
        self.setup_settings_tab()
        
        # Select Settings tab by default
        self.notebook.select(self.settings_tab)
        
        # Status bar
        self.create_status_bar(main_frame)
        
    def create_menu_bar(self):
        """Create application menu bar."""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        # File menu
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="New", command=self.add_row, accelerator="Ctrl+N")
        file_menu.add_command(label="Open CSV...", command=self.import_csv, accelerator="Ctrl+O")
        file_menu.add_command(label="Save", command=self.save_csv, accelerator="Ctrl+S")
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.root.quit, accelerator="Ctrl+Q")
        
        # Edit menu
        edit_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Edit", menu=edit_menu)
        edit_menu.add_command(label="Duplicate Row", command=self.duplicate_row, accelerator="Ctrl+D")
        edit_menu.add_command(label="Delete Row", command=self.delete_row)
        edit_menu.add_separator()
        edit_menu.add_command(label="Clear All", command=self.clear_all)
        
        # Tools menu
        tools_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Tools", menu=tools_menu)
        tools_menu.add_command(label="Check Files", command=self.check_files, accelerator="F5")
        tools_menu.add_command(label="Sort by View Order", command=self.sort_by_view_order)
        tools_menu.add_separator()
        tools_menu.add_command(label="Upload", command=self.upload_data, accelerator="Ctrl+U")
        tools_menu.add_command(label="Retry Failed", command=self.retry_failed, accelerator="Ctrl+R")
        
        # Help menu
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Help", menu=help_menu)
        help_menu.add_command(label="About", command=self.show_about)
        
    def setup_data_tab(self):
        """Setup the data management tab."""
        # Configure grid
        self.data_tab.columnconfigure(0, weight=1)
        self.data_tab.rowconfigure(1, weight=2)  # Table gets more space
        self.data_tab.rowconfigure(3, weight=1)  # Edit area gets less space
        
        # Toolbar
        self.create_toolbar(self.data_tab)
        
        # Table frame
        self.create_table_frame(self.data_tab)
        
        # Splitter
        ttk.Separator(self.data_tab, orient='horizontal').grid(
            row=2, column=0, sticky=(tk.W, tk.E), pady=5
        )
        
        # Edit frame
        self.create_edit_frame(self.data_tab)
        
    def create_toolbar(self, parent):
        """Create toolbar with action buttons."""
        toolbar = ttk.Frame(parent)
        toolbar.grid(row=0, column=0, sticky=(tk.W, tk.E), pady=(0, 5))
        
        # Button configurations
        buttons = [
            ("➕ Add", self.add_row, "Add new row"),
            ("📋 Duplicate", self.duplicate_row, "Duplicate selected row"),
            ("🗑️ Delete", self.delete_row, "Delete selected row"),
            ("💾 Save", self.save_csv, "Save to CSV"),
            ("📂 Import", self.import_csv, "Import CSV files"),
            ("🔍 Check", self.check_files, "Check files for issues"),
            ("📤 Upload", self.upload_data, "Upload data to server"),
            ("🔄 Retry", self.retry_failed, "Retry failed uploads"),
        ]
        
        for i, (text, command, tooltip) in enumerate(buttons):
            btn = ttk.Button(toolbar, text=text, command=command, width=12)
            btn.grid(row=0, column=i, padx=2)
            # Add tooltip
            self.create_tooltip(btn, tooltip)
            
    def create_table_frame(self, parent):
        """Create the table frame with improved layout."""
        # Container frame
        container = ttk.LabelFrame(parent, text="📊 Data List", padding="5")
        container.grid(row=1, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), pady=(0, 5))
        container.columnconfigure(0, weight=1)
        container.rowconfigure(0, weight=1)
        
        # Create Treeview with scrollbars
        tree_frame = ttk.Frame(container)
        tree_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        tree_frame.columnconfigure(0, weight=1)
        tree_frame.rowconfigure(0, weight=1)
        
        # Create Treeview
        self.tree = ttk.Treeview(
            tree_frame, 
            columns=TREE_COLUMN_NAMES,
            show="tree headings",
            selectmode="browse",
            height=5
        )
        self.tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Configure columns
        self.tree.column("#0", width=50, stretch=False)
        self.tree.heading("#0", text="#")
        
        for col in TREE_COLUMN_NAMES:
            config = self.COLUMN_CONFIG.get(col, {})
            width = config.get('width', 100)
            label = config.get('label', col)
            
            self.tree.column(col, width=width, minwidth=50)
            self.tree.heading(col, text=label, command=lambda c=col: self.sort_by_column(c))
        
        # Scrollbars
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        vsb.grid(row=0, column=1, sticky=(tk.N, tk.S))
        self.tree.configure(yscrollcommand=vsb.set)
        
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        hsb.grid(row=1, column=0, sticky=(tk.W, tk.E))
        self.tree.configure(xscrollcommand=hsb.set)
        
        # Bind events
        self.tree.bind("<<TreeviewSelect>>", self.on_table_select)
        self.tree.bind("<Double-Button-1>", lambda e: self.edit_cell())
        
        # Add search box
        search_frame = ttk.Frame(container)
        search_frame.grid(row=1, column=0, sticky=(tk.W, tk.E), pady=(5, 0))
        
        ttk.Label(search_frame, text="🔍 Search:").pack(side=tk.LEFT, padx=(0, 5))
        self.search_var = tk.StringVar()
        self.search_var.trace('w', lambda *args: self.filter_table())
        search_entry = ttk.Entry(search_frame, textvariable=self.search_var, width=30)
        search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
    def create_edit_frame(self, parent):
        """Create the edit frame with left-right layout."""
        # Container
        container = ttk.LabelFrame(parent, text="✏️ Edit Details", padding="5")
        container.grid(row=3, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=1)
        container.rowconfigure(0, weight=1)
        
        # Left side - Basic info and Files
        left_frame = ttk.Frame(container)
        left_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), padx=(0, 5))
        left_frame.columnconfigure(0, weight=1)
        left_frame.rowconfigure(0, weight=1)
        
        # Right side - Comments and Status  
        right_frame = ttk.Frame(container)
        right_frame.grid(row=0, column=1, sticky=(tk.W, tk.E, tk.N, tk.S), padx=(5, 0))
        right_frame.columnconfigure(0, weight=1)
        right_frame.rowconfigure(0, weight=1)
        
        # Create sections
        # Left side - three tiers
        basic_frame = ttk.LabelFrame(left_frame, text="Basic Information", padding="5")
        basic_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 5))
        self.create_basic_fields(basic_frame)
        
        files_frame = ttk.LabelFrame(left_frame, text="Files", padding="5")
        files_frame.pack(fill=tk.BOTH, expand=True, pady=(5, 5))
        self.create_file_fields(files_frame)
        
        status_frame = ttk.LabelFrame(left_frame, text="Status", padding="5")
        status_frame.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        self.create_status_fields(status_frame)
        
        # Right side - comments only
        comments_frame = ttk.LabelFrame(right_frame, text="Comments", padding="5")
        comments_frame.pack(fill=tk.BOTH, expand=True)
        self.create_comment_fields(comments_frame)
        
        # Action buttons
        button_frame = ttk.Frame(container)
        button_frame.grid(row=1, column=0, columnspan=2, pady=(10, 0))
        
        ttk.Button(button_frame, text="💾 Update Row", command=self.update_row,
                  style='Accent.TButton').pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🔄 Reset", command=self.reset_form).pack(side=tk.LEFT)
        
    def create_basic_fields(self, parent):
        """Create basic info fields."""
        parent.columnconfigure(1, weight=1)
        
        self.entry_widgets = {}
        self.checkbox_widgets = {}
        
        # Title
        row = 0
        ttk.Label(parent, text="Title:").grid(row=row, column=0, sticky=tk.W, padx=5, pady=5)
        self.entry_widgets['title'] = tk.StringVar()
        ttk.Entry(parent, textvariable=self.entry_widgets['title']).grid(
            row=row, column=1, sticky=(tk.W, tk.E), padx=5, pady=5
        )
        
        # Course
        row += 1
        ttk.Label(parent, text="Course:").grid(row=row, column=0, sticky=tk.W, padx=5, pady=5)
        self.entry_widgets['course'] = tk.StringVar()
        course_entry = ttk.Entry(parent, textvariable=self.entry_widgets['course'])
        course_entry.grid(row=row, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)
        
        # View Order
        row += 1
        ttk.Label(parent, text="View Order:").grid(row=row, column=0, sticky=tk.W, padx=5, pady=5)
        self.entry_widgets['view_order'] = tk.StringVar()
        ttk.Entry(parent, textvariable=self.entry_widgets['view_order']).grid(
            row=row, column=1, sticky=(tk.W, tk.E), padx=5, pady=5
        )
        
        # Checkboxes
        row += 1
        checkbox_frame = ttk.Frame(parent)
        checkbox_frame.grid(row=row, column=0, columnspan=2, pady=10)
        
        for field in ['is_free', 'is_active', 'reviewed']:
            var = tk.BooleanVar()
            ttk.Checkbutton(checkbox_frame, text=field.replace('_', ' ').title(), 
                           variable=var).pack(side=tk.LEFT, padx=10)
            self.checkbox_widgets[field] = var
            
    def create_comment_fields(self, parent):
        """Create comment fields."""
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        parent.rowconfigure(3, weight=1)
        parent.rowconfigure(5, weight=1)
        parent.rowconfigure(7, weight=1)
        
        self.text_widgets = {}
        
        comments = [
            ('list_comment', 'List Comment', 3),
            ('free_comment', 'Free Comment', 9),
            ('detail_comment', 'Detail Comment', 9),
            ('admin_memo', 'Admin Memo', 3)
        ]
        
        row = 0
        for field, label, height in comments:
            ttk.Label(parent, text=f"{label}:").grid(row=row, column=0, sticky=tk.W, padx=5, pady=(5, 0))
            row += 1
            
            text_widget = scrolledtext.ScrolledText(parent, height=height, wrap=tk.WORD)
            text_widget.grid(row=row, column=0, sticky=(tk.W, tk.E, tk.N, tk.S), padx=5, pady=(0, 10))
            self.text_widgets[field] = text_widget
            row += 1
            
    def create_file_fields(self, parent):
        """Create file selection fields."""
        parent.columnconfigure(1, weight=1)
        
        file_fields = [
            ('movie', 'Movie File', (("Video Files", "*.mp4"), ("All Files", "*.*"))),
            ('thumbnail', 'Thumbnail', (("Image Files", "*.png;*.jpg;*.jpeg"), ("All Files", "*.*")))
        ]
        
        row = 0
        for field, label, filetypes in file_fields:
            ttk.Label(parent, text=f"{label}:").grid(row=row, column=0, sticky=tk.W, padx=5, pady=5)
            
            var = tk.StringVar()
            entry = ttk.Entry(parent, textvariable=var)
            entry.grid(row=row, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)
            
            ttk.Button(parent, text="Browse...", 
                      command=lambda f=field, ft=filetypes: self.browse_file(f, ft)).grid(
                row=row, column=2, padx=5, pady=5
            )
            
            self.entry_widgets[field] = var
            
            # File info label
            row += 1
            info_var = tk.StringVar()
            ttk.Label(parent, textvariable=info_var, style='Info.TLabel').grid(
                row=row, column=1, sticky=tk.W, padx=5
            )
            self.entry_widgets[f'{field}_info'] = info_var
            row += 1
            
    def create_status_fields(self, parent):
        """Create status fields."""
        parent.columnconfigure(1, weight=1)
        
        row = 0
        for field in ['status', 'result_detail', 'updated']:
            ttk.Label(parent, text=f"{field.replace('_', ' ').title()}:").grid(
                row=row, column=0, sticky=tk.W, padx=5, pady=5
            )
            
            var = tk.StringVar()
            entry = ttk.Entry(parent, textvariable=var, state='readonly')
            entry.grid(row=row, column=1, sticky=(tk.W, tk.E), padx=5, pady=5)
            
            self.entry_widgets[field] = var
            row += 1
            
    def setup_settings_tab(self):
        """Setup the settings tab."""
        # Create scrollable frame
        canvas = tk.Canvas(self.settings_tab)
        scrollbar = ttk.Scrollbar(self.settings_tab, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas)
        
        scrollable_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Settings sections
        self.create_connection_settings(scrollable_frame)
        self.create_course_settings(scrollable_frame)
        self.create_upload_settings(scrollable_frame)
        self.create_shortcuts_info(scrollable_frame)
        
    def create_connection_settings(self, parent):
        """Create connection settings section."""
        frame = ttk.LabelFrame(parent, text="🔌 Connection Settings", padding="10")
        frame.pack(fill=tk.X, padx=10, pady=10)
        
        # Domain
        ttk.Label(frame, text="Domain:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.domain_var = tk.StringVar(value=self.domain)
        domain_entry = ttk.Entry(frame, textvariable=self.domain_var, width=50)
        domain_entry.grid(row=0, column=1, sticky=(tk.W, tk.E), pady=5, padx=(10, 0))
        
        # Session ID
        ttk.Label(frame, text="Session ID:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.session_id_var = tk.StringVar(value=self.session_id)
        session_id_entry = ttk.Entry(frame, textvariable=self.session_id_var, width=30, show="*")
        session_id_entry.grid(row=1, column=1, sticky=(tk.W, tk.E), pady=5, padx=(10, 0))
        
        # Session Value
        ttk.Label(frame, text="Session Value:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.session_value_var = tk.StringVar(value=self.session_value)
        session_value_entry = ttk.Entry(frame, textvariable=self.session_value_var, width=30, show="*")
        session_value_entry.grid(row=2, column=1, sticky=(tk.W, tk.E), pady=5, padx=(10, 0))

        # Target IP display
        ttk.Label(frame, text="Target IP:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.target_ip_var = tk.StringVar(value="Not tested")
        ttk.Label(frame, textvariable=self.target_ip_var).grid(
            row=3, column=1, sticky=tk.W, pady=5, padx=(10, 0)
        )

        # Test button
        ttk.Button(frame, text="🔍 Test Connection", command=self.test_connection).grid(
            row=4, column=0, columnspan=2, pady=(10, 0)
        )

        # Upload session page shortcut
        ttk.Label(frame, text="Upload Page:").grid(row=5, column=0, sticky=tk.NW, pady=(10, 0))
        link_label = tk.Label(
            frame,
            text=UPLOAD_SESSION_URL or "(UPLOAD_SESSION_URL is not set in .env)",
            fg="#0066cc",
            cursor="hand2",
            justify=tk.LEFT,
            anchor="w",
            font=("TkDefaultFont", 9, "underline"),
        )
        link_label.grid(row=5, column=1, sticky=(tk.W, tk.E), pady=(10, 0), padx=(10, 0))
        link_label.bind("<Button-1>", lambda _event: self.open_upload_session_page())
        
        frame.columnconfigure(1, weight=1)

    def open_upload_session_page(self):
        """Open the upload session page in the default browser."""
        if not UPLOAD_SESSION_URL:
            logger.warning("UPLOAD_SESSION_URL is not set in the environment")
            messagebox.showwarning("Warning", "UPLOAD_SESSION_URL is not set. Please add it to .env")
            return
        webbrowser.open_new(UPLOAD_SESSION_URL)

    def update_target_ip_display(self, hostname, ip_address):
        """Update the resolved target IP shown after an explicit connection test."""
        if hostname and ip_address:
            self.target_ip_var.set(f"{ip_address} ({hostname})")
        elif hostname:
            self.target_ip_var.set(f"Unresolved ({hostname})")
        else:
            self.target_ip_var.set("Not available")
        
    def create_course_settings(self, parent):
        """Create course settings section."""
        frame = ttk.LabelFrame(parent, text="📚 Course Settings", padding="10")
        frame.pack(fill=tk.X, padx=10, pady=10)
        
        # Default Course
        ttk.Label(frame, text="Default Course:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.course_var = tk.StringVar(value=self.default_course)
        course_entry = ttk.Entry(frame, textvariable=self.course_var, width=20)
        course_entry.grid(row=0, column=1, pady=5, padx=(10, 0))
        
        ttk.Button(frame, text="📥 Get Course Info", command=self.get_course_info).grid(
            row=0, column=2, padx=(10, 0)
        )
        
        # Course info display
        info_frame = ttk.Frame(frame)
        info_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=(10, 0))
        
        self.course_title_var = tk.StringVar()
        self.max_page_var = tk.StringVar()
        
        ttk.Label(info_frame, text="Course Name:").grid(row=0, column=0, sticky=tk.W)
        ttk.Label(info_frame, textvariable=self.course_title_var, style='Info.TLabel').grid(
            row=0, column=1, sticky=tk.W, padx=(10, 0)
        )
        
        ttk.Label(info_frame, text="Latest Page:").grid(row=1, column=0, sticky=tk.W, pady=(5, 0))
        ttk.Label(info_frame, textvariable=self.max_page_var, style='Info.TLabel').grid(
            row=1, column=1, sticky=tk.W, padx=(10, 0), pady=(5, 0)
        )
        
    def create_upload_settings(self, parent):
        """Create upload settings section."""
        frame = ttk.LabelFrame(parent, text="⚙️ Upload Settings", padding="10")
        frame.pack(fill=tk.X, padx=10, pady=10)
        
        # View Order settings
        order_frame = ttk.Frame(frame)
        order_frame.pack(fill=tk.X)
        
        ttk.Label(order_frame, text="View Order Initial:").pack(side=tk.LEFT)
        self.view_order_init_var = tk.StringVar(value="0")
        ttk.Entry(order_frame, textvariable=self.view_order_init_var, width=10).pack(
            side=tk.LEFT, padx=(5, 20)
        )
        
        ttk.Label(order_frame, text="Interval:").pack(side=tk.LEFT)
        self.view_order_interval_var = tk.StringVar(value="10")
        ttk.Entry(order_frame, textvariable=self.view_order_interval_var, width=10).pack(
            side=tk.LEFT, padx=5
        )
        
        # Thumbnail option
        self.create_thumbnails_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(frame, text="Create thumbnails when processing videos",
                       variable=self.create_thumbnails_var).pack(pady=(10, 0))
        
        # Concurrent upload settings
        concurrent_frame = ttk.Frame(frame)
        concurrent_frame.pack(fill=tk.X, pady=(10, 0))
        
        ttk.Label(concurrent_frame, text="同時アップロード数:").pack(side=tk.LEFT)
        self.max_concurrent_uploads_var = tk.IntVar(value=self.default_max_concurrent)
        concurrent_spinbox = ttk.Spinbox(
            concurrent_frame, 
            from_=1, 
            to=32, 
            textvariable=self.max_concurrent_uploads_var,
            width=5
        )
        concurrent_spinbox.pack(side=tk.LEFT, padx=(5, 10))
        ttk.Label(concurrent_frame, text="(推奨: CPUコア数, 最大: 32)").pack(side=tk.LEFT)
        
    def create_shortcuts_info(self, parent):
        """Create shortcuts information section."""
        frame = ttk.LabelFrame(parent, text="⌨️ Keyboard Shortcuts", padding="10")
        frame.pack(fill=tk.X, padx=10, pady=10)
        
        shortcuts_text = """• Ctrl+N - 新規行追加 (Add Row)
• Ctrl+O - CSVファイルを開く (Open CSV)
• Ctrl+S - 保存 (Save)
• Ctrl+Q - 終了 (Exit)
• Ctrl+D - 行を複製 (Duplicate Row)
• F5 - ファイルチェック (Check Files)
• Ctrl+U - アップロード (Upload)"""
        
        info_label = ttk.Label(frame, text=shortcuts_text, justify=tk.LEFT)
        info_label.pack(anchor=tk.W)
        
    def create_status_bar(self, parent):
        """Create status bar at bottom of window."""
        status_frame = ttk.Frame(parent)
        status_frame.grid(row=1, column=0, sticky=(tk.W, tk.E))
        
        self.status_var = tk.StringVar(value="Ready")
        status_label = ttk.Label(status_frame, textvariable=self.status_var)
        status_label.pack(side=tk.LEFT, padx=5)
        
        # Progress bar (hidden by default)
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(
            status_frame, 
            variable=self.progress_var,
            mode='determinate',
            length=200
        )
        
    def setup_shortcuts(self):
        """Setup keyboard shortcuts."""
        self.root.bind('<Control-n>', lambda e: self.add_row())
        self.root.bind('<Control-o>', lambda e: self.import_csv())
        self.root.bind('<Control-s>', lambda e: self.save_csv())
        self.root.bind('<Control-q>', lambda e: self.root.quit())
        self.root.bind('<Control-d>', lambda e: self.duplicate_row())
        self.root.bind('<F5>', lambda e: self.check_files())
        self.root.bind('<Control-u>', lambda e: self.upload_data())
        self.root.bind('<Control-r>', lambda e: self.retry_failed())
        
    def create_tooltip(self, widget, text):
        """Create tooltip for widget."""
        def on_enter(event):
            tooltip = tk.Toplevel()
            tooltip.wm_overrideredirect(True)
            tooltip.wm_geometry(f"+{event.x_root+10}+{event.y_root+10}")
            label = tk.Label(tooltip, text=text, background="lightyellow", 
                           relief="solid", borderwidth=1)
            label.pack()
            widget.tooltip = tooltip
            
        def on_leave(event):
            if hasattr(widget, 'tooltip'):
                widget.tooltip.destroy()
                del widget.tooltip
                
        widget.bind('<Enter>', on_enter)
        widget.bind('<Leave>', on_leave)
        
    def show_status(self, message: str, type: str = 'info'):
        """Show status message."""
        self.status_var.set(message)
        if type == 'error':
            logger.error(message)
        else:
            logger.info(message)
            
    def refresh_table(self):
        """Refresh the table display."""
        # Clear existing items
        for item in self.tree.get_children():
            self.tree.delete(item)
        
        # Apply filter if search is active
        search_term = self.search_var.get().lower()
        
        # Add data
        for i, item in enumerate(self.data_manager.data_list):
            # Filter check
            if search_term:
                match = False
                for col in COLUMN_NAMES:
                    value = str(getattr(item, col, "")).lower()
                    if search_term in value:
                        match = True
                        break
                if not match:
                    continue
            
            values = []
            for col in TREE_COLUMN_NAMES:
                value = getattr(item, col, "")
                if value is None:
                    value = ""
                elif col == "status" and value == "":
                    value = "----"
                elif isinstance(value, bool):
                    value = "✓" if value else ""
                elif col in ['movie', 'thumbnail'] and value:
                    # Show only filename
                    value = os.path.basename(str(value))
                values.append(value)
            
            # Add with tags for styling
            tags = []
            if item.status == "成功":
                tags.append("success")
            elif item.status == "失敗":
                tags.append("error")
                
            self.tree.insert("", "end", text=str(i + 1), values=values, tags=tags)
        
        # Configure tag colors
        self.tree.tag_configure("success", foreground="green")
        self.tree.tag_configure("error", foreground="red")
        
    def filter_table(self):
        """Filter table based on search term."""
        self.refresh_table()
        
    def sort_by_column(self, col):
        """Sort table by column."""
        reverse = False
        if hasattr(self, '_last_sort_col') and self._last_sort_col == col:
            reverse = not getattr(self, '_last_sort_reverse', False)
        
        self._last_sort_col = col
        self._last_sort_reverse = reverse
        
        # Sort data
        self.data_manager.data_list.sort(
            key=lambda x: getattr(x, col, ""),
            reverse=reverse
        )
        
        self.refresh_table()
        
    def on_table_select(self, event):
        """Handle table row selection."""
        selection = self.tree.selection()
        if selection:
            item = selection[0]
            # Get row index from text (row number - 1)
            self.current_row = int(self.tree.item(item, "text")) - 1
            self.load_row_to_form(self.current_row)
            
    def load_row_to_form(self, row_index):
        """Load row data into the edit form."""
        if 0 <= row_index < len(self.data_manager.data_list):
            item = self.data_manager.data_list[row_index]
            
            # Load text fields
            for field, widget in self.text_widgets.items():
                value = getattr(item, field, "")
                widget.delete("1.0", tk.END)
                if value:
                    widget.insert("1.0", value)
            
            # Load entry fields
            for field, var in self.entry_widgets.items():
                if not field.endswith("_info"):
                    value = getattr(item, field, "")
                    if value is None:
                        value = ""
                    var.set(str(value))
                    
                    # Update file info
                    if field in ["movie", "thumbnail"] and value:
                        info_var = self.entry_widgets.get(f"{field}_info")
                        if info_var:
                            size = self.get_file_size(str(value))
                            info_var.set(f"Size: {size}")
            
            # Load checkbox fields
            for field, var in self.checkbox_widgets.items():
                value = getattr(item, field, False)
                var.set(bool(value))
                
    def get_file_size(self, filepath: str) -> str:
        """Get human-readable file size."""
        try:
            size = os.path.getsize(filepath)
            for unit in ['B', 'KB', 'MB', 'GB']:
                if size < 1024.0:
                    return f"{size:.1f} {unit}"
                size /= 1024.0
            return f"{size:.1f} TB"
        except:
            return "N/A"
            
    def reset_form(self):
        """Reset the form to match current selection."""
        if self.current_row is not None:
            self.load_row_to_form(self.current_row)
        else:
            self.clear_form()
            
    def clear_form(self):
        """Clear the edit form."""
        # Clear text widgets
        for widget in self.text_widgets.values():
            widget.delete("1.0", tk.END)
        
        # Clear entry widgets
        for var in self.entry_widgets.values():
            var.set("")
        
        # Clear checkboxes
        for var in self.checkbox_widgets.values():
            var.set(False)
        
        self.current_row = None
        
    def get_form_data(self):
        """Get data from the form as UploadDataInfo."""
        data = {}
        
        # Get text fields
        for field, widget in self.text_widgets.items():
            data[field] = widget.get("1.0", tk.END).strip()
            logger.debug(f"Text field {field}: {data[field][:50]}..." if len(data[field]) > 50 else f"Text field {field}: {data[field]}")
        
        # Get entry fields
        for field, var in self.entry_widgets.items():
            if not field.endswith("_info") and field not in ["status", "result_detail", "updated"]:
                value = var.get()
                if field == "view_order":
                    try:
                        data[field] = int(value) if value else 0
                    except ValueError:
                        data[field] = 0
                    logger.debug(f"view_order: raw='{value}', converted={data[field]}")
                else:
                    data[field] = value if value else ""
                logger.debug(f"Entry field {field}: {data.get(field)}")
        
        # Get checkbox fields
        for field, var in self.checkbox_widgets.items():
            data[field] = var.get()
            logger.debug(f"Checkbox field {field}: {data[field]}")
        
        # Set defaults for required fields
        if not data.get("title"):
            logger.error(f"Title is empty or missing: {data.get('title')}")
            raise ValueError("Title is required")
        if not data.get("course"):
            logger.error(f"Course is empty or missing: {data.get('course')}")
            raise ValueError("Course is required")
        if "view_order" not in data:
            logger.error(f"view_order is missing from data: {data.keys()}")
            raise ValueError("View order is required")
        
        # Ensure all required fields are present
        data.setdefault("status", "")
        data.setdefault("result_detail", "")
        data.setdefault("updated", None)
        
        logger.info(f"Form data collected: title={data.get('title')}, course={data.get('course')}, view_order={data.get('view_order')}")
        
        return UploadDataInfo(**data)
        
    def browse_file(self, field, file_types):
        """Browse for a file."""
        filename = filedialog.askopenfilename(
            filetypes=file_types,
            initialdir=self._get_default_dialog_dir(),
        )
        if filename:
            self.entry_widgets[field].set(filename)
            self._remember_dialog_dir(Path(filename).parent)
            info_var = self.entry_widgets.get(f"{field}_info")
            if info_var:
                size = self.get_file_size(filename)
                info_var.set(f"Size: {size}")

    def _get_default_dialog_dir(self) -> str:
        """Return the shared default directory for file dialogs."""
        default_dir = config_manager.get("General", "input_dir", os.getcwd())
        if default_dir and os.path.exists(default_dir):
            return default_dir
        return os.getcwd()

    def _remember_dialog_dir(self, directory: Path) -> None:
        """Persist the last used dialog directory."""
        try:
            config_manager.set("General", "input_dir", str(directory))
        except Exception as exc:
            logger.warning("Failed to save last dialog directory: %s", exc)
                
    def add_row(self):
        """Add a new row."""
        try:
            # Create new item with defaults
            new_item = UploadDataInfo(
                title="New Item",
                course=self.course_var.get() or "default",
                view_order=self.get_next_view_order()
            )
            
            index = self.data_manager.add_item(new_item)
            self.refresh_table()
            
            # Select the new row
            items = self.tree.get_children()
            if items:
                self.tree.selection_set(items[-1])
                self.tree.focus(items[-1])
                self.tree.see(items[-1])
                
            self.show_status("New row added")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to add row: {e}")
            
    def duplicate_row(self):
        """Duplicate the selected row."""
        if self.current_row is not None:
            try:
                item = self.data_manager.get_item(self.current_row)
                if item:
                    # Create a copy
                    new_data = item.to_dict()
                    new_data["title"] = f"{item.title} (Copy)"
                    new_data["status"] = ""
                    new_data["result_detail"] = ""
                    new_item = UploadDataInfo.from_dict(new_data)
                    
                    self.data_manager.add_item(new_item)
                    self.refresh_table()
                    self.show_status("Row duplicated")
                    
            except Exception as e:
                messagebox.showerror("Error", f"Failed to duplicate row: {e}")
        else:
            messagebox.showwarning("Warning", "Please select a row to duplicate")
            
    def delete_row(self):
        """Delete the selected row."""
        if self.current_row is not None:
            item = self.data_manager.get_item(self.current_row)
            if item and messagebox.askyesno("Confirm", f"Delete '{item.title}'?"):
                try:
                    self.data_manager.delete_item(self.current_row)
                    self.refresh_table()
                    self.clear_form()
                    self.show_status("Row deleted")
                except Exception as e:
                    messagebox.showerror("Error", f"Failed to delete row: {e}")
        else:
            messagebox.showwarning("Warning", "Please select a row to delete")
            
    def update_row(self):
        """Update the current row with form data."""
        if self.current_row is not None:
            try:
                # Get form data
                new_item = self.get_form_data()
                
                # Check for duplicates
                validator = FileValidator(self.data_manager.data_list)
                duplicates = validator.check_single_item_duplicates(new_item, self.current_row)
                
                if duplicates:
                    msg = "以下の重複が見つかりました:\n\n" + "\n".join(duplicates) + "\n\n更新を続行しますか？"
                    if not messagebox.askyesno("重複ファイル警告", msg):
                        return
                
                # Keep existing status fields
                existing = self.data_manager.get_item(self.current_row)
                new_item.status = existing.status
                new_item.result_detail = existing.result_detail
                new_item.updated = existing.updated
                
                # Update
                self.data_manager.update_item(self.current_row, new_item)
                self.refresh_table()
                self.show_status("Row updated")
                
            except Exception as e:
                messagebox.showerror("Error", f"Failed to update row: {e}")
        else:
            messagebox.showwarning("Warning", "Please select a row to update")
            
    def clear_all(self):
        """Clear all data."""
        if messagebox.askyesno("Confirm", "Clear all data? This cannot be undone."):
            self.data_manager.clear_all()
            self.refresh_table()
            self.clear_form()
            self.show_status("All data cleared")
            
    def save_csv(self):
        """Save data to CSV."""
        try:
            self.data_manager.save_csv()
            self.show_status(f"Saved to {self.csv_path}", "success")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save: {e}")
            
    def sort_by_view_order(self):
        """Sort data by view order."""
        try:
            self.data_manager.sort_by_view_order()
            self.refresh_table()
            self.show_status("Sorted by view order")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to sort: {e}")
            
    def check_files(self):
        """Check files for issues."""
        # Show progress
        progress = ProgressDialog(self.root, "Checking Files", "Validating files...", 
                                 len(self.data_manager.data_list))
        
        try:
            validator = FileValidator(self.data_manager.data_list)
            
            # Update paths during validation
            for i, item in enumerate(self.data_manager.data_list):
                progress.update(i, f"Checking: {item.title}")
                if progress.cancelled:
                    break
            
            result = validator.validate_all()
            progress.close()
            
            if result.has_errors:
                # Show detailed error dialog
                self.show_validation_errors(result)
            else:
                messagebox.showinfo("File Check Results", 
                                   "✅ All checks passed!\n\n"
                                   "• All files exist\n"
                                   "• No duplicates found\n"
                                   "• All required fields present")
                
        except Exception as e:
            progress.close()
            messagebox.showerror("Error", f"Check failed: {e}")
            
    def show_validation_errors(self, result: FileValidationResult):
        """Show validation errors in a dialog."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Validation Results")
        dialog.geometry("600x400")
        
        # Create notebook for different error types
        notebook = ttk.Notebook(dialog)
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Duplicates tab
        if result.duplicates:
            dup_frame = ttk.Frame(notebook)
            notebook.add(dup_frame, text=f"Duplicates ({len(result.duplicates)})")
            
            text = scrolledtext.ScrolledText(dup_frame, wrap=tk.WORD)
            text.pack(fill=tk.BOTH, expand=True)
            text.insert("1.0", "\n".join(result.duplicates))
            text.config(state='disabled')
        
        # Missing files tab
        if result.missing:
            miss_frame = ttk.Frame(notebook)
            notebook.add(miss_frame, text=f"Missing Files ({len(result.missing)})")
            
            text = scrolledtext.ScrolledText(miss_frame, wrap=tk.WORD)
            text.pack(fill=tk.BOTH, expand=True)
            text.insert("1.0", "\n".join(result.missing))
            text.config(state='disabled')
        
        # Required fields tab
        if result.required_fields:
            req_frame = ttk.Frame(notebook)
            notebook.add(req_frame, text=f"Required Fields ({len(result.required_fields)})")
            
            text = scrolledtext.ScrolledText(req_frame, wrap=tk.WORD)
            text.pack(fill=tk.BOTH, expand=True)
            text.insert("1.0", "\n".join(result.required_fields))
            text.config(state='disabled')
        
        # OK button
        ttk.Button(dialog, text="OK", command=dialog.destroy).pack(pady=10)
        
    def test_connection(self):
        """Test connection to server."""
        try:
            connection = self.workflow.test_connection(
                self.domain_var.get(),
                self.session_id_var.get(),
                self.session_value_var.get(),
            )
            self.update_target_ip_display(connection.hostname, connection.ip_address)

            if connection.result.success:
                ip_info = (
                    f"\nIP: {connection.ip_address} ({connection.hostname})"
                    if connection.hostname and connection.ip_address
                    else ""
                )
                messagebox.showinfo("Connection Test",
                                   f"✅ {connection.result.message}\n\n"
                                   f"Connection successful!{ip_info}")
            else:
                messagebox.showerror("Connection Test", 
                                    f"❌ {connection.result.message}")
                
        except Exception as e:
            messagebox.showerror("Error", f"Connection test failed: {e}")
            
    def get_course_info(self):
        """Get course information from API."""
        try:
            course_id = self.course_var.get()
            if not course_id:
                messagebox.showwarning("Warning", "Please enter a course ID")
                return
            
            api = CourseAPI(
                self.domain_var.get(),
                self.session_id_var.get(),
                self.session_value_var.get()
            )
            
            success, course_info, error_msg = api.get_course_info(course_id)
            
            if success:
                self.course_title_var.set(course_info.course_title)
                self.max_page_var.set(f"{course_info.max_page_title} (Order: {course_info.max_page_view_order})")
                self.view_order_init_var.set(str(course_info.next_view_order))
                
                messagebox.showinfo("Success", 
                    f"✅ Course information retrieved!\n\n"
                    f"Course: {course_info.course_title}\n"
                    f"Latest Page: {course_info.max_page_title}\n"
                    f"Next View Order: {course_info.next_view_order}")
            else:
                messagebox.showerror("Error", f"Failed to get course info:\n{error_msg}")
                
        except Exception as e:
            messagebox.showerror("Error", f"Failed to get course info: {e}")
            
    def get_next_view_order(self):
        """Get the next view order value."""
        try:
            base = int(self.view_order_init_var.get())
            interval = int(self.view_order_interval_var.get())
            
            if self.data_manager.data_list:
                # Get max view order
                max_order = max(item.view_order for item in self.data_manager.data_list)
                return max(base, max_order + interval)
            else:
                return base
                
        except ValueError:
            return 10
            
    def import_csv(self):
        """Import CSV data."""
        filenames = filedialog.askopenfilenames(
            title="Select CSV files to import",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
            initialdir=self._get_default_dialog_dir(),
        )
        
        if not filenames:
            return

        self._remember_dialog_dir(Path(filenames[0]).parent)
        
        try:
            all_imported = []
            missing_results_dirs = []
            base_view_order = int(self.view_order_init_var.get())
            interval = int(self.view_order_interval_var.get())
            
            # Show progress
            progress = ProgressDialog(self.root, "Importing", "Importing CSV files...", 
                                     len(filenames))
            
            row_offset = 0
            for i, filename in enumerate(filenames):
                progress.update(i, f"Importing: {os.path.basename(filename)}")
                if progress.cancelled:
                    break

                results_dir = Path(filename).parent / "results"
                if not results_dir.exists():
                    missing_results_dirs.append(f"{os.path.basename(filename)}: {results_dir}")
                    progress.update(i + 1, f"Skipped: results directory not found for {os.path.basename(filename)}")
                    continue
                    
                imported = self.data_manager.import_from_csv(
                    filename,
                    self.course_var.get(),
                    base_view_order,
                    interval,
                    row_offset
                )
                all_imported.extend(imported)
                row_offset += len(imported)
            
            progress.close()

            if missing_results_dirs:
                messagebox.showerror(
                    "Import Error",
                    "Results directory not found.\n\n"
                    "Uploader expects a results folder next to each imported CSV:\n\n"
                    + "\n".join(missing_results_dirs),
                )
            
            if all_imported and not progress.cancelled:
                # Ask how to handle imported data
                dialog = tk.Toplevel(self.root)
                dialog.title("Import Options")
                dialog.geometry("300x150")
                
                ttk.Label(dialog, text=f"Imported {len(all_imported)} items.\n\n"
                                       "How would you like to proceed?").pack(pady=20)
                
                button_frame = ttk.Frame(dialog)
                button_frame.pack()
                
                choice = tk.StringVar()
                
                def set_choice(value):
                    choice.set(value)
                    dialog.destroy()
                
                ttk.Button(button_frame, text="Add to existing", 
                          command=lambda: set_choice("add")).pack(side=tk.LEFT, padx=5)
                ttk.Button(button_frame, text="Replace all", 
                          command=lambda: set_choice("replace")).pack(side=tk.LEFT, padx=5)
                ttk.Button(button_frame, text="Cancel", 
                          command=lambda: set_choice("cancel")).pack(side=tk.LEFT, padx=5)
                
                dialog.wait_window()
                
                if choice.get() == "add":
                    self.data_manager.data_list.extend(all_imported)
                    self.refresh_table()
                    self.show_status(f"Added {len(all_imported)} items")
                elif choice.get() == "replace":
                    self.data_manager.data_list = all_imported
                    self.refresh_table()
                    self.show_status(f"Replaced with {len(all_imported)} items")
                    
        except Exception as e:
            messagebox.showerror("Import Error", f"Failed to import: {e}")
            
    def upload_data(self):
        """Upload data to server."""
        # Check for issues first
        validator = FileValidator(self.data_manager.data_list)
        result = validator.validate_all()

        if result.has_errors:
            msg = result.format_message(is_upload=True)
            if not messagebox.askyesno("File Issues Detected", msg):
                return

        # Filter items for upload
        upload_items = self.data_manager.filter_for_upload()
        if not upload_items:
            messagebox.showinfo("Info", "No items to upload (all successful)")
            return

        self._execute_upload(upload_items)

    def retry_failed(self):
        """Retry uploading failed items only."""
        # Filter items with status "失敗"
        failed_items = [item for item in self.data_manager.data_list if item.status == "失敗"]
        if not failed_items:
            messagebox.showinfo("Info", "No failed items to retry")
            return

        if not messagebox.askyesno("Retry Failed", f"{len(failed_items)} failed items found.\nRetry uploading?"):
            return

        # Reset status for retry
        for item in failed_items:
            item.status = ""
            item.result_detail = ""

        self._execute_upload(failed_items)

    def _execute_upload(self, upload_items):
        """Execute upload for the given items.

        Args:
            upload_items: List of UploadDataInfo items to upload.
        """
        # Guard against concurrent uploads
        if self._uploading:
            messagebox.showwarning("Warning", "Upload is already in progress.")
            return
        self._uploading = True

        # Build upload URL
        api = CourseAPI(
            self.domain_var.get(),
            self.session_id_var.get(),
            self.session_value_var.get()
        )
        upload_url = api.build_url("upload")

        # Test connection first
        test_result = api.test_connection()
        if not test_result.success:
            self._uploading = False
            messagebox.showerror("Connection Error", test_result.message)
            return

        # Create progress dialog
        progress = ProgressDialog(self.root, "Uploading",
                                 f"Uploading {len(upload_items)} items...",
                                 len(upload_items))

        # Upload in thread to keep UI responsive
        def upload_thread():
            result = self.workflow.execute_upload_batch(
                data_manager=self.data_manager,
                upload_items=upload_items,
                domain=self.domain_var.get(),
                session_id=self.session_id_var.get(),
                session_value=self.session_value_var.get(),
                max_workers=self.max_concurrent_uploads_var.get(),
                per_item_timeout=self.upload_timeout,
                progress_callback=lambda completed, total, status_msg: self.root.after(
                    0,
                    self._handle_upload_progress,
                    progress,
                    completed,
                    total,
                    status_msg,
                ),
                is_cancelled=lambda: progress.cancelled,
            )
            self._uploading = False
            self.root.after(
                0,
                self.upload_complete,
                progress,
                result.success_count,
                result.failure_count,
                result.cancelled,
            )

        # Start upload thread
        thread = threading.Thread(target=upload_thread, daemon=True)
        thread.start()

    def _handle_upload_progress(self, progress, completed, total, status_msg):
        """Reflect per-item upload results in the progress dialog and tree view."""
        progress.update(completed, f"[{completed}/{total}] {status_msg}")
        self.refresh_table()
        
    def upload_complete(self, progress, success_count, failure_count, cancelled=False):
        """Handle upload completion."""
        progress.close()
        self.refresh_table()

        if cancelled:
            messagebox.showinfo(
                "Upload Cancelled",
                f"Upload was cancelled.\n\n"
                f"Completed before cancel:\n"
                f"  Success: {success_count}\n"
                f"  Failed: {failure_count}"
            )
            self.show_status(f"Upload cancelled: {success_count} success, {failure_count} failed")
        else:
            messagebox.showinfo(
                "Upload Complete",
                f"✅ Upload completed!\n\n"
                f"Success: {success_count}\n"
                f"Failed: {failure_count}"
            )
            self.show_status(f"Upload complete: {success_count} success, {failure_count} failed")
        
    def show_about(self):
        """Show about dialog."""
        messagebox.showinfo(
            "About",
            "Video Uploader - Improved\n\n"
            "A modern video upload management tool\n"
            "Built with Python and TKinter\n\n"
            "Version 2.0"
        )
        
    def edit_cell(self):
        """Edit selected cell inline (future enhancement)."""
        pass


def main():
    """Main entry point."""
    root = tk.Tk()
    app = ImprovedUploaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
