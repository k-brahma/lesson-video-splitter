"""Application workflow services for splitter UI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

from splitter.core.ai.processor import AIProcessor
from splitter.core.ai.splitter import AISplitter
from splitter.core.ai.transcribe import TranscribeService

ProgressCallback = Optional[Callable[[str], None]]


@dataclass
class TranscriptBundle:
    """Transcript data loaded or generated for a media file."""

    srt_path: str
    srt_content: str
    segments: List[Dict]


@dataclass
class SuggestionBundle:
    """Split suggestion data produced from transcript data."""

    csv_path: str
    transcript: TranscriptBundle
    used_fallback: bool = False
    generation_message: Optional[str] = None


@dataclass
class AllStepsBundle:
    """Result of the all-in-one splitter workflow."""

    mp3_path: Optional[str]
    suggestion: SuggestionBundle


class SplitterWorkflowService:
    """Thin application layer to keep the Tk UI out of AI/media workflows."""

    def __init__(self):
        self.transcribe_service = TranscribeService()

    def generate_srt(
        self,
        file_path: str,
        keep_mp3: bool = True,
        progress_callback: ProgressCallback = None,
    ) -> TranscriptBundle:
        """Generate transcript assets for a media file."""
        if progress_callback:
            srt_path, segments = self.transcribe_service.transcribe_file(
                file_path,
                keep_mp3=keep_mp3,
                progress_callback=progress_callback,
            )
        else:
            srt_path, segments = self.transcribe_service.transcribe_file(file_path, keep_mp3=keep_mp3)
        srt_content = Path(srt_path).read_text(encoding="utf-8")
        return TranscriptBundle(srt_path=srt_path, srt_content=srt_content, segments=segments)

    def load_existing_srt(self, file_path: str) -> TranscriptBundle:
        """Load and parse an existing sidecar SRT file."""
        srt_path = str(Path(file_path).with_suffix(".srt"))
        ai_splitter = AISplitter(require_api=False)
        segments = ai_splitter.parse_srt_file(srt_path)
        srt_content = Path(srt_path).read_text(encoding="utf-8")
        return TranscriptBundle(srt_path=srt_path, srt_content=srt_content, segments=segments)

    def ensure_transcript(
        self,
        file_path: str,
        current_segments: Optional[List[Dict]] = None,
        current_srt_content: Optional[str] = None,
    ) -> TranscriptBundle:
        """Return transcript data, preferring already-loaded UI state."""
        srt_path = str(Path(file_path).with_suffix(".srt"))
        if current_segments:
            return TranscriptBundle(
                srt_path=srt_path,
                srt_content=current_srt_content or "",
                segments=current_segments,
            )
        return self.load_existing_srt(file_path)

    def generate_suggestions(
        self,
        file_path: str,
        prefix: str = "",
        provider: Optional[str] = None,
        transcript: Optional[TranscriptBundle] = None,
        progress_callback: ProgressCallback = None,
    ) -> SuggestionBundle:
        """Generate split suggestions from transcript data."""
        bundle = transcript or self.ensure_transcript(file_path)
        ai_splitter = AISplitter(provider=provider)
        if prefix:
            ai_splitter.set_filename_prefix(prefix)
        if progress_callback:
            progress_callback(f"字幕セグメントを確認しました: {len(bundle.segments)}件")
            csv_path = ai_splitter.suggest_splits_from_segments(
                bundle.segments,
                file_path,
                progress_callback=progress_callback,
            )
        else:
            csv_path = ai_splitter.suggest_splits_from_segments(bundle.segments, file_path)
        return SuggestionBundle(
            csv_path=csv_path,
            transcript=bundle,
            used_fallback=ai_splitter.last_generation_used_fallback,
            generation_message=ai_splitter.last_generation_message,
        )

    def regenerate_suggestions(
        self,
        file_path: str,
        feedback: str,
        context: str,
        prefix: str = "",
        provider: Optional[str] = None,
        transcript: Optional[TranscriptBundle] = None,
        progress_callback: ProgressCallback = None,
    ) -> SuggestionBundle:
        """Regenerate split suggestions from transcript data and feedback."""
        bundle = transcript or self.ensure_transcript(file_path)
        processor = AIProcessor()
        processor.transcript_segments = bundle.segments
        csv_path = processor.regenerate_suggestion(
            file_path,
            feedback,
            context=context,
            prefix=prefix,
            provider=provider,
            callback=progress_callback,
        )
        return SuggestionBundle(csv_path=csv_path, transcript=bundle)

    def build_split_explanation(
        self,
        csv_path: str,
        feedback: str,
        transcript: Optional[TranscriptBundle] = None,
    ) -> str:
        """Build a chat explanation for the current split CSV."""
        processor = AIProcessor()
        if transcript:
            processor.transcript_segments = transcript.segments
        return processor.build_split_explanation(csv_path, feedback=feedback)

    def run_all_steps(
        self,
        file_path: str,
        prefix: str = "",
        provider: Optional[str] = None,
        progress_callback: ProgressCallback = None,
    ) -> AllStepsBundle:
        """Run MP3 -> SRT -> AI suggestion as a single application workflow."""
        mp3_path = None
        media_path = Path(file_path)
        transcript_input_path = file_path

        if progress_callback:
            progress_callback("ステップ1/3: 音声ファイルの準備を開始します...")

        if media_path.suffix.lower() == ".mp4":
            candidate = media_path.with_suffix(".mp3")
            if not candidate.exists():
                if progress_callback:
                    progress_callback(f"MP3ファイルが見つからないため生成します: {candidate.name}")
                    mp3_path = self.transcribe_service.convert_to_mp3(
                        file_path,
                        progress_callback=progress_callback,
                    )
                else:
                    mp3_path = self.transcribe_service.convert_to_mp3(file_path)
            else:
                mp3_path = str(candidate)
                if progress_callback:
                    progress_callback(f"既存のMP3を利用します: {candidate.name}")
            transcript_input_path = mp3_path
        elif media_path.suffix.lower() == ".mp3" and progress_callback:
            progress_callback(f"入力ファイルはMP3です: {media_path.name}")

        if progress_callback:
            progress_callback("ステップ2/3: AWS TranscribeでSRTを生成しています...")
        transcript = self.generate_srt(
            transcript_input_path,
            keep_mp3=True,
            progress_callback=progress_callback,
        )

        if progress_callback:
            progress_callback("ステップ3/3: AI分割提案を生成しています...")
        suggestion = self.generate_suggestions(
            file_path,
            prefix=prefix,
            provider=provider,
            transcript=transcript,
            progress_callback=progress_callback,
        )
        return AllStepsBundle(mp3_path=mp3_path, suggestion=suggestion)

    def format_transcript_for_viewer(self, segments: List[Dict]) -> str:
        """Reuse AIProcessor transcript formatting for the viewer."""
        processor = AIProcessor()
        return processor.format_full_transcript(segments)

    def build_chat_context(self, history: List[Dict]) -> str:
        """Build compact conversation context for regeneration prompts."""
        processor = AIProcessor()
        return processor.build_chat_context(history)
