"""
Tkinter-based UI components.
"""

from .chat_panel import ChatPanel
from .srt_viewer import SRTViewer
from .main import SplitterAIApp, main

__all__ = [
    'ChatPanel',
    'SRTViewer',
    'SplitterAIApp',
    'main',
]