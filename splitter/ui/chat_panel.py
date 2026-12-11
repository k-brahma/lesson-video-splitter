"""
Chat panel UI component for AI splitter.
"""

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from pathlib import Path
from typing import List, Dict, Optional, Callable
import threading
import json
import logging
from datetime import datetime

from splitter.core.ai.provider import format_ai_sender_label

logger = logging.getLogger(__name__)


class ChatPanel:
    """Chat panel component for AI interactions."""
    
    def __init__(self, parent: tk.Widget):
        """Initialize chat panel.
        
        Args:
            parent: Parent widget
        """
        self.parent = parent
        self.chat_history: List[Dict[str, str]] = []
        self.current_file: Optional[str] = None
        
        # Callbacks
        self.on_consultation: Optional[Callable] = None
        self.on_re_suggestion: Optional[Callable] = None
        
        self._create_widgets()
    
    def _create_widgets(self):
        """Create chat panel widgets."""
        # Main frame
        self.frame = ttk.Frame(self.parent)
        self.frame.pack(fill=tk.BOTH, expand=True)
        
        # Configure grid
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(0, weight=1)
        
        # Chat display area
        self.chat_display = scrolledtext.ScrolledText(
            self.frame,
            wrap=tk.WORD,
            width=50,
            height=20,
            font=("Yu Gothic UI", 10),
            state=tk.DISABLED
        )
        self.chat_display.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        
        # Configure text tags for styling
        self.chat_display.tag_config("user", foreground="#0066cc", font=("Yu Gothic UI", 10, "bold"))
        self.chat_display.tag_config("ai", foreground="#006600", font=("Yu Gothic UI", 10, "bold"))
        self.chat_display.tag_config("system", foreground="#cc0000", font=("Yu Gothic UI", 10, "italic"))
        self.chat_display.tag_config("timestamp", foreground="#999999", font=("Yu Gothic UI", 9))
        
        # Input frame with label
        input_label = ttk.Label(self.frame, text="メッセージ入力 (Ctrl+Enterで送信):", font=("Yu Gothic UI", 9))
        input_label.grid(row=1, column=0, sticky="w", padx=5, pady=(5, 2))
        
        # Input container
        input_frame = ttk.Frame(self.frame)
        input_frame.grid(row=2, column=0, sticky="ew", padx=5, pady=(0, 5))
        input_frame.columnconfigure(0, weight=1)
        
        # Multi-line chat input with frame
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
        
        # Bind Ctrl+Enter for consultation, Shift+Enter for re-suggestion
        self.chat_input.bind("<Control-Return>", lambda e: self._handle_consultation())
        self.chat_input.bind("<Shift-Return>", lambda e: self._handle_re_suggestion())
        
        # Buttons container (vertical)
        button_frame = ttk.Frame(input_frame)
        button_frame.pack(side=tk.LEFT, fill=tk.Y)
        
        # Style buttons
        style = ttk.Style()
        style.configure("Consult.TButton", foreground="blue")
        style.configure("Suggest.TButton", foreground="green")
        
        # Chat buttons
        ttk.Button(
            button_frame, 
            text="相談\n(Ctrl+Enter)", 
            command=self._handle_consultation,
            style="Consult.TButton"
        ).pack(pady=(0, 5))
        
        ttk.Button(
            button_frame, 
            text="再提案\n(Shift+Enter)", 
            command=self._handle_re_suggestion,
            style="Suggest.TButton"
        ).pack()
        
        # Initial message
        self.add_message("system", "AIアシスタントへようこそ！動画ファイルを選択して「AI分割提案」ボタンをクリックすると、自動的にテキスト起こしと分割提案を行います。")
    
    def _handle_consultation(self):
        """Handle consultation button click."""
        message = self.chat_input.get("1.0", tk.END).strip()
        if not message:
            return
        
        # Add user message
        self.add_message("user", message)
        self.chat_input.delete("1.0", tk.END)
        
        # Save chat history
        self.save_history()
        
        # Call callback if set
        if self.on_consultation:
            self.on_consultation(message)
        
        # Return 'break' to prevent default behavior of Ctrl+Enter
        return "break"
    
    def _handle_re_suggestion(self):
        """Handle re-suggestion button click."""
        message = self.chat_input.get("1.0", tk.END).strip()
        if not message:
            messagebox.showinfo("情報", "再提案の要望を入力してください。")
            return
        
        # Add user message
        self.add_message("user", message)
        self.chat_input.delete("1.0", tk.END)
        
        # Save chat history
        self.save_history()
        
        # Call callback if set
        if self.on_re_suggestion:
            self.on_re_suggestion(message)
        
        # Return 'break' to prevent default behavior of Shift+Enter
        return "break"
    
    def _get_sender_label(self, entry: Dict[str, str]) -> str:
        """Return the rendered sender label for a chat entry."""
        sender = entry.get("sender", "system")
        if sender == "user":
            return "あなた"
        if sender == "ai":
            return format_ai_sender_label(entry.get("provider"), entry.get("model"))
        return "システム"

    def _render_message(self, entry: Dict[str, str]):
        """Render a chat entry in the display widget."""
        sender = entry.get("sender", "system")
        timestamp = entry.get("timestamp", "")
        message = entry.get("message", "")

        self.chat_display.insert(tk.END, f"[{timestamp}] ", "timestamp")
        self.chat_display.insert(
            tk.END,
            f"{self._get_sender_label(entry)}: ",
            sender if sender in {"user", "ai", "system"} else "system",
        )
        text_tag = f"{sender}_text" if sender in {"user", "ai", "system"} else "system_text"
        self.chat_display.insert(tk.END, f"{message}\n", text_tag)
        self.chat_display.insert(tk.END, "\n")

    def add_message(
        self,
        sender: str,
        message: str,
        provider: Optional[str] = None,
        model: Optional[str] = None,
    ):
        """Add message to chat display.
        
        Args:
            sender: Message sender ('user', 'ai', 'system')
            message: Message text
        """
        # Add timestamp
        timestamp = datetime.now().strftime("%H:%M")
        entry = {
            "sender": sender,
            "message": message,
            "timestamp": timestamp,
        }
        if sender == "ai":
            if provider:
                entry["provider"] = provider
            if model:
                entry["model"] = model
        
        def update_display():
            self.chat_display.config(state=tk.NORMAL)
            self._render_message(entry)
            
            # Auto scroll to bottom
            self.chat_display.see(tk.END)
            self.chat_display.config(state=tk.DISABLED)
        
        # Update chat history with timestamp
        self.chat_history.append(entry)
        
        # Update display in GUI thread
        if threading.current_thread() == threading.main_thread():
            update_display()
        else:
            self.frame.after(0, update_display)
    
    def clear_history(self):
        """Clear chat history."""
        self.chat_display.config(state=tk.NORMAL)
        self.chat_display.delete(1.0, tk.END)
        self.chat_display.config(state=tk.DISABLED)
        self.chat_history.clear()
        self.add_message("system", "チャット履歴をクリアしました。")
        self.save_history()
    
    def save_history(self):
        """Save chat history to JSON file."""
        if not self.current_file:
            return
        
        chat_path = Path(self.current_file).with_suffix('.chat.json')
        try:
            with open(chat_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'file': self.current_file,
                    'history': self.chat_history,
                    'timestamp': datetime.now().isoformat()
                }, f, ensure_ascii=False, indent=2)
            logger.info(f"Chat history saved to: {chat_path}")
        except Exception as e:
            logger.error(f"Failed to save chat history: {e}")
    
    def load_history(self, file_path: str):
        """Load chat history from JSON file.
        
        Args:
            file_path: Path to the video/audio file
        """
        self.current_file = file_path
        if not file_path:
            return
        
        chat_path = Path(file_path).with_suffix('.chat.json')
        if not chat_path.exists():
            return
        
        try:
            with open(chat_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Check if it's for the same file
            if data.get('file') == file_path:
                self.chat_history = data.get('history', [])
                
                # Restore chat display
                self.chat_display.config(state=tk.NORMAL)
                self.chat_display.delete(1.0, tk.END)
                
                for msg in self.chat_history:
                    self._render_message(msg)
                
                self.chat_display.config(state=tk.DISABLED)
                self.chat_display.see(tk.END)
                
                logger.info(f"Chat history loaded from: {chat_path}")
        except Exception as e:
            logger.error(f"Failed to load chat history: {e}")
    
    def get_recent_context(self, max_messages: int = 10) -> str:
        """Get recent conversation context.
        
        Args:
            max_messages: Maximum number of messages to include
            
        Returns:
            Formatted context string
        """
        if not self.chat_history:
            return ""
        
        recent_history = self.chat_history[-max_messages:]
        context = "\n".join([
            f"{msg['sender']}: {msg['message']}"
            for msg in recent_history
            if msg['sender'] in ['user', 'ai']
        ])
        
        if context:
            return f"\n\nこれまでの会話:\n{context}\n\n"
        return ""
    
    def set_consultation_callback(self, callback: Callable):
        """Set callback for consultation button.
        
        Args:
            callback: Function to call with message
        """
        self.on_consultation = callback
    
    def set_re_suggestion_callback(self, callback: Callable):
        """Set callback for re-suggestion button.
        
        Args:
            callback: Function to call with message
        """
        self.on_re_suggestion = callback
