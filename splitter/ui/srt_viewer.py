"""
SRT viewer UI component for AI splitter.
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, filedialog, messagebox
from typing import Optional
import logging

logger = logging.getLogger(__name__)


class SRTViewer:
    """SRT file viewer component."""
    
    def __init__(self, parent: tk.Widget):
        """Initialize SRT viewer.
        
        Args:
            parent: Parent widget
        """
        self.parent = parent
        self.srt_content: Optional[str] = None
        
        self._create_widgets()
    
    def _create_widgets(self):
        """Create SRT viewer widgets."""
        # Main frame
        self.frame = ttk.LabelFrame(self.parent, text="Full Transcript (with timestamps)", padding=10)
        self.frame.pack(fill=tk.BOTH, expand=True)
        
        # Configure grid
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(0, weight=1)
        
        # SRT display area
        self.text_widget = scrolledtext.ScrolledText(
            self.frame,
            wrap=tk.WORD,
            width=50,
            height=15,
            font=("Consolas", 9),
            state=tk.DISABLED
        )
        self.text_widget.grid(row=0, column=0, sticky="nsew")
        
        # Export button
        export_frame = ttk.Frame(self.frame)
        export_frame.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        
        ttk.Button(
            export_frame,
            text="SRTをエクスポート",
            command=self._export_srt
        ).pack(side=tk.RIGHT)
    
    def update_content(self, content: str):
        """Update SRT viewer content.
        
        Args:
            content: SRT content to display
        """
        self.srt_content = content
        self.text_widget.config(state=tk.NORMAL)
        self.text_widget.delete(1.0, tk.END)
        self.text_widget.insert(1.0, content)
        self.text_widget.config(state=tk.DISABLED)
    
    def clear(self):
        """Clear SRT viewer content."""
        self.srt_content = None
        self.text_widget.config(state=tk.NORMAL)
        self.text_widget.delete(1.0, tk.END)
        self.text_widget.config(state=tk.DISABLED)
    
    def _export_srt(self):
        """Export SRT file."""
        if not self.srt_content:
            messagebox.showwarning("警告", "エクスポートするSRTデータがありません。")
            return
        
        file_path = filedialog.asksaveasfilename(
            defaultextension=".srt",
            filetypes=[("SRT files", "*.srt"), ("All files", "*.*")]
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(self.srt_content)
                messagebox.showinfo("成功", f"SRTファイルをエクスポートしました:\n{file_path}")
            except Exception as e:
                logger.error(f"SRTエクスポートエラー: {e}")
                messagebox.showerror("エラー", f"SRTファイルのエクスポートに失敗しました:\n{str(e)}")
    
    def get_content(self) -> Optional[str]:
        """Get current SRT content.
        
        Returns:
            SRT content or None
        """
        return self.srt_content