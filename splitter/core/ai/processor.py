"""
AI processing module for video/audio splitting.
"""

import os
import json
import re
import logging
from pathlib import Path
from typing import List, Dict, Optional
from datetime import datetime
from anthropic import Anthropic

from .transcribe import TranscribeService
from .provider import (
    build_missing_api_key_message,
    call_provider_text,
    extract_anthropic_text,
    get_ai_provider_api_key,
    get_ai_provider_model,
    get_anthropic_model_options,
    get_effective_ai_provider,
)
from .splitter import AISplitter
from .prompt_loader import load_prompt
from splitter.core.data.schema import (
    COLUMN_COMMENT,
    COLUMN_END_TIME,
    COLUMN_TITLE,
    CONTEXT_COLUMN_NAMES,
)

logger = logging.getLogger(__name__)


def _sanitize_history_message(sender: str, message: str) -> str:
    """Drop quoted noise and normalize chat messages before prompt use."""
    lines = []
    for raw_line in (message or "").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith(">"):
            continue
        lines.append(raw_line)

    normalized = re.sub(r"\s+", " ", "\n".join(lines)).strip()
    if sender == "ai":
        boilerplate_patterns = (
            r"^再提案を生成しました。「.*」に基づいて新しい分割案を作成しました。$",
            r"^AI分割提案を生成しました。内容を確認してください。$",
            r"^一括処理が完了しました！",
        )
        if any(re.match(pattern, normalized) for pattern in boilerplate_patterns):
            return ""
    return normalized


def _normalize_conversation_history(
    conversation_history: Optional[List[Dict]],
    latest_user_message: Optional[str] = None,
    max_messages: int = 12,
) -> List[Dict[str, str]]:
    """Keep only user and assistant turns and trim duplicate latest input."""
    normalized: List[Dict[str, str]] = []

    for item in conversation_history or []:
        sender = item.get("sender")
        message = _sanitize_history_message(sender or "", (item.get("message") or ""))
        if not message:
            continue
        if sender == "user":
            normalized.append({"role": "user", "content": message})
        elif sender == "ai":
            normalized.append({"role": "assistant", "content": message})

    if latest_user_message and normalized:
        last_message = normalized[-1]
        latest_message = _sanitize_history_message("user", latest_user_message)
        if last_message["role"] == "user" and last_message["content"] == latest_message:
            normalized.pop()

    return normalized[-max_messages:]


def _format_conversation_context(conversation_history: Optional[List[Dict]]) -> str:
    """Format recent conversation as plain text for regeneration prompts."""
    normalized = _normalize_conversation_history(conversation_history)
    if not normalized:
        return "なし"

    lines = []
    for item in normalized:
        speaker = "user" if item["role"] == "user" else "ai"
        lines.append(f"{speaker}: {item['content']}")
    return "\n".join(lines)


class AIProcessor:
    """Manages AI processing for splitting suggestions."""
    
    def __init__(self):
        """Initialize AI processor."""
        self.transcript_segments: List[Dict] = []
        self.current_file: Optional[str] = None

    def _load_csv_context(self, csv_path: Optional[str]) -> str:
        """Load the current CSV split plan as prompt context."""
        if not csv_path or not os.path.exists(csv_path):
            return ""

        try:
            import pandas as pd

            df = pd.read_csv(csv_path)
            columns = getattr(df, "columns", [])
            if not isinstance(columns, (list, tuple, pd.Index)):
                columns = []
            available_columns = [column for column in CONTEXT_COLUMN_NAMES if column in columns]
            if available_columns:
                df = df[available_columns]
            return f"\n\n現在の分割案（CSV）:\n{df.to_string(index=False)}\n"
        except Exception as e:
            logger.warning(f"CSV読み込みエラー: {e}")
            return ""

    def _load_csv_prompt_text(self, csv_path: Optional[str]) -> str:
        """Load the current split plan as literal CSV for regeneration prompts."""
        if not csv_path or not os.path.exists(csv_path):
            return ""

        try:
            import pandas as pd

            df = pd.read_csv(csv_path).fillna("")
            columns = getattr(df, "columns", [])
            if not isinstance(columns, (list, tuple, pd.Index)):
                columns = []
            available_columns = [column for column in CONTEXT_COLUMN_NAMES if column in columns]
            if available_columns:
                df = df[available_columns]
            return df.to_csv(index=False).strip()
        except Exception as e:
            logger.warning(f"CSV読み込みエラー: {e}")
            return ""

    def build_chat_context(self, conversation_history: Optional[List[Dict]]) -> str:
        """Build compact conversation context for regeneration prompts."""
        return _format_conversation_context(conversation_history)

    def _parse_time_token_to_seconds(self, token: str) -> int:
        """Convert MM:SS, HH:MM:SS, or compact HHMM:SS text into seconds."""
        parts = [int(part) for part in token.split(":")]
        if len(parts) == 2:
            left, seconds = parts
            if len(token.split(":")[0]) in (3, 4):
                hours = left // 100
                minutes = left % 100
                return hours * 3600 + minutes * 60 + seconds
            minutes = left
            return minutes * 60 + seconds
        if len(parts) == 3:
            hours, minutes, seconds = parts
            return hours * 3600 + minutes * 60 + seconds
        raise ValueError(f"Unsupported time token: {token}")

    def _seconds_to_hhmmss(self, seconds: int) -> str:
        """Convert integer seconds into HH:MM:SS."""
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _trim_for_chat(self, text: str, max_length: int = 90) -> str:
        """Return compact one-line text suitable for chat explanations."""
        normalized = re.sub(r"\s+", " ", text or "").strip()
        if len(normalized) <= max_length:
            return normalized
        return f"{normalized[: max_length - 1].rstrip()}…"

    def _segments_in_time_range(self, start_time: int, end_time: int) -> List[Dict]:
        """Return transcript segments contained in a split range."""
        if not self.transcript_segments:
            return []

        selected = []
        for segment in self.transcript_segments:
            segment_start = float(segment.get("start_time", 0) or 0)
            segment_end = float(segment.get("end_time", segment_start) or segment_start)
            if segment_start >= end_time:
                break
            if segment_end > start_time and segment_start < end_time:
                selected.append(segment)
        return selected

    def build_split_explanation(self, csv_path: str, feedback: str = "") -> str:
        """Build a chat explanation of how the current CSV splits transcript chunks."""
        try:
            import pandas as pd

            if not csv_path or not os.path.exists(csv_path):
                return f"再提案を生成しました。「{feedback}」に基づいて新しい分割案を作成しました。"

            df = pd.read_csv(csv_path).fillna("")
            if COLUMN_END_TIME not in df.columns:
                return f"再提案を生成しました。「{feedback}」に基づいて新しい分割案を作成しました。"

            total_count = len(df.index)
            if feedback:
                lead = f"「{feedback}」に合わせて、全体を{total_count}本にまとめ直しました。"
            else:
                lead = f"全体を{total_count}本にまとめ直しました。"
            lines = [lead]

            previous_end = 0
            segment_summaries = []
            for index, row in df.iterrows():
                try:
                    end_time = self._parse_time_token_to_seconds(str(row[COLUMN_END_TIME]).strip())
                except Exception:
                    continue

                range_segments = self._segments_in_time_range(previous_end, end_time)
                segment_count = len(range_segments)
                title = str(row.get(COLUMN_TITLE, "") or "").strip() or f"chunk {index + 1}"
                comment = str(row.get(COLUMN_COMMENT, "") or "").strip()
                summary = (
                    f"{index + 1}本目は{self._seconds_to_hhmmss(previous_end)}から"
                    f"{self._seconds_to_hhmmss(end_time)}までを「{title}」として扱っています"
                )
                if comment:
                    summary += f"。{self._trim_for_chat(comment, 70)}"
                elif segment_count:
                    summary += f"。字幕{segment_count}件分のまとまりです"
                segment_summaries.append(summary)

                previous_end = end_time

            if segment_summaries:
                if len(segment_summaries) == 1:
                    lines.append(segment_summaries[0] + "。")
                else:
                    lines.append(" ".join(f"{summary}。" for summary in segment_summaries))
                lines.append("細かい話題は残しつつ、近い流れのものは同じchunkに寄せています。")

            return "\n\n".join(lines)
        except Exception as e:
            logger.warning(f"分割説明の生成に失敗: {e}", exc_info=True)
            return f"再提案を生成しました。「{feedback}」に基づいて新しい分割案を作成しました。"

    def _extract_explicit_end_times(self, feedback: str) -> List[int]:
        """Extract explicit split end times from user feedback."""
        tokens = [
            token
            for token in self._extract_end_time_slot_tokens(feedback)
            if not self._is_unknown_time_slot(token)
        ]
        return [self._parse_time_token_to_seconds(token) for token in tokens]

    def _extract_end_time_slot_tokens(self, feedback: str) -> List[str]:
        """Extract ordered end-time slots, including xx:xx:xx placeholders."""
        token_pattern = (
            r"(?<![0-9A-Za-z])"
            r"(?:\d{1,2}:\d{2}:\d{2}|\d{3,4}:\d{2}|\d{1,2}:\d{2}|x{1,2}:x{2}(?::x{2})?)"
            r"(?![0-9A-Za-z])"
        )
        standalone_pattern = re.compile(
            rf"^\s*({token_pattern})\s*$",
            re.IGNORECASE | re.MULTILINE,
        )
        standalone_tokens = standalone_pattern.findall(feedback or "")
        if standalone_tokens:
            # A block of one-token-per-line values is the user's slot list.
            # Times mentioned in surrounding prose (for example the bounds in
            # "xx:xx は 10:00-20:00 の間") are constraints, not extra slots.
            return standalone_tokens

        pattern = re.compile(
            token_pattern,
            re.IGNORECASE,
        )
        return pattern.findall(feedback or "")

    def _is_unknown_time_slot(self, token: str) -> bool:
        """Return True when a token is an explicit placeholder such as xx:xx:xx."""
        return bool(
            re.fullmatch(r"x{1,2}:x{2}(?::x{2})?", token.strip(), re.IGNORECASE)
        )

    def _extract_end_time_slots(self, feedback: str) -> List[Optional[int]]:
        """Extract requested split slots, preserving unknown placeholders."""
        slots: List[Optional[int]] = []
        for token in self._extract_end_time_slot_tokens(feedback):
            if self._is_unknown_time_slot(token):
                slots.append(None)
            else:
                slots.append(self._parse_time_token_to_seconds(token))
        return slots

    def _nearest_segment_boundary(self, lower: int, upper: int, target: float) -> int:
        """Pick the nearest transcript boundary for an unspecified split slot."""
        candidates = []
        for segment in self.transcript_segments:
            end_time = int(round(float(segment.get("end_time", 0) or 0)))
            if lower < end_time < upper:
                candidates.append(end_time)

        if candidates:
            return min(candidates, key=lambda value: (abs(value - target), value))

        fallback = int(round(target))
        return max(lower + 1, min(upper - 1, fallback))

    def _resolve_end_time_slots(self, slots: List[Optional[int]]) -> List[int]:
        """Resolve xx placeholders into concrete end times while preserving slot count."""
        if not slots:
            return []
        if all(value is not None for value in slots):
            return [int(value) for value in slots if value is not None]
        if not self.transcript_segments:
            raise ValueError("字幕セグメントがないため未指定の分割時刻を補完できません。")

        total_duration = int(round(float(self.transcript_segments[-1].get("end_time", 0) or 0)))
        fixed_values = [int(value) for value in slots if value is not None]
        if fixed_values:
            total_duration = max(total_duration, max(fixed_values))

        resolved: List[Optional[int]] = list(slots)
        index = 0
        while index < len(resolved):
            if resolved[index] is not None:
                index += 1
                continue

            run_start = index
            while index < len(resolved) and resolved[index] is None:
                index += 1
            run_end = index
            missing_count = run_end - run_start

            lower = int(resolved[run_start - 1]) if run_start > 0 and resolved[run_start - 1] is not None else 0
            run_lower = lower
            upper = (
                int(resolved[run_end])
                if run_end < len(resolved) and resolved[run_end] is not None
                else total_duration
            )
            if upper <= lower + missing_count:
                raise ValueError("未指定の分割時刻を補完できるだけの時間幅がありません。")

            for offset in range(missing_count):
                target = run_lower + ((upper - run_lower) * (offset + 1) / (missing_count + 1))
                boundary = self._nearest_segment_boundary(lower, upper, target)
                while boundary in resolved:
                    boundary += 1
                if not lower < boundary < upper:
                    boundary = max(lower + 1, min(upper - 1, int(round(target))))
                resolved[run_start + offset] = boundary
                lower = boundary

        concrete = [int(value) for value in resolved if value is not None]
        if concrete != sorted(concrete) or len(concrete) != len(set(concrete)):
            raise ValueError("終了時刻は重複せず昇順で指定してください。")
        return concrete

    def _format_resolved_slot_note(
        self,
        raw_slots: List[Optional[int]],
        resolved_end_times: List[int],
    ) -> str:
        """Describe system-filled placeholder slots for the AI metadata prompt."""
        if not raw_slots or all(value is not None for value in raw_slots):
            return ""

        lines = []
        for index, (raw_value, resolved_value) in enumerate(zip(raw_slots, resolved_end_times), start=1):
            if raw_value is None:
                lines.append(f"- {index}本目の xx:xx:xx -> {self._seconds_to_hhmmss(resolved_value)}")
        return (
            "ユーザーの xx:xx:xx は、指定本数を維持するための未指定スロットです。"
            "以下の補完済み end_time を固定値として扱ってください。\n"
            + "\n".join(lines)
            + "\n\n"
        )

    def _build_explicit_end_time_instruction(self, explicit_end_times: List[int]) -> str:
        """Return prompt guidance when the user specified exact end times."""
        if not explicit_end_times:
            return ""

        time_lines = "\n".join(
            f"- {self._seconds_to_hhmmss(seconds)}"
            for seconds in explicit_end_times
        )
        return (
            "ユーザーは終了時刻を明示しています。以下の end_time をそのまま採用してください。\n"
            "end_time の変更・追加・削除は禁止です。タイトルと説明文だけを内容に合わせて丁寧に作り直してください。\n"
            f"{time_lines}\n\n"
        )

    def get_chat_history_path(self, media_file: str) -> Path:
        """Return the sidecar chat history path for a media file."""
        return Path(media_file).with_suffix(".chat.json")

    def save_chat_history(self, media_file: str, history: List[Dict]) -> Path:
        """Persist chat history next to the selected media file."""
        chat_path = self.get_chat_history_path(media_file)
        with open(chat_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "file": media_file,
                    "history": history,
                    "timestamp": datetime.now().isoformat(),
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
        return chat_path

    def load_chat_history(self, history_file: str) -> Dict:
        """Load chat history JSON from disk."""
        with open(history_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def _prompt_path_for_media(self, file_path: str, purpose: str) -> Path:
        """Return the sidecar path used to inspect the last AI prompt."""
        return Path(file_path).with_suffix(f".{purpose}.prompt.txt")

    def _save_prompt_text(self, file_path: str, purpose: str, prompt_text: Optional[str], callback=None) -> Optional[Path]:
        """Save the final prompt sent to AI next to the media file."""
        if not isinstance(prompt_text, str) or not prompt_text:
            return None

        prompt_path = self._prompt_path_for_media(file_path, purpose)
        try:
            prompt_path.write_text(prompt_text, encoding="utf-8")
            logger.info("AI prompt saved: %s", prompt_path)
            if callback:
                callback(f"AI prompt保存: {prompt_path.name}")
            return prompt_path
        except OSError as exc:
            logger.warning("AI prompt could not be saved to %s: %s", prompt_path, exc)
            return None
        
    def convert_to_mp3(self, video_path: str, callback=None) -> str:
        """Convert video to MP3.
        
        Args:
            video_path: Path to video file
            callback: Optional callback function for progress updates
            
        Returns:
            Path to MP3 file
        """
        try:
            if callback:
                callback("MP3生成中...")
            
            transcribe_service = TranscribeService()
            mp3_path = transcribe_service.convert_to_mp3(video_path)
            
            if callback:
                callback(f"MP3生成完了: {Path(mp3_path).name}")
            
            return mp3_path
            
        except Exception as e:
            logger.error(f"MP3変換エラー: {e}", exc_info=True)
            if callback:
                callback(f"エラー: {str(e)}")
            raise
    
    def generate_srt(self, file_path: str, callback=None) -> str:
        """Generate SRT file from audio/video.
        
        Args:
            file_path: Path to audio/video file
            callback: Optional callback function for progress updates
            
        Returns:
            Path to SRT file
        """
        try:
            if callback:
                callback("SRT生成中...")
            
            # Check if MP3 exists, if not convert
            mp3_path = str(Path(file_path).with_suffix('.mp3'))
            if not os.path.exists(mp3_path):
                if file_path.endswith('.mp4'):
                    mp3_path = self.convert_to_mp3(file_path)
                else:
                    mp3_path = file_path
            
            # Transcribe
            transcribe_service = TranscribeService()
            
            # Upload to S3
            if callback:
                callback("S3にアップロード中...")
            s3_url = transcribe_service.upload_to_s3(mp3_path)
            
            # Start transcription
            if callback:
                callback("文字起こし開始...")
            job_name = transcribe_service.start_transcription(s3_url)
            
            # Wait for completion
            if callback:
                callback("文字起こし処理中...")
            transcript = transcribe_service.wait_for_transcription(job_name)
            
            # Parse and save
            segments = transcribe_service.parse_aws_transcript(transcript)
            self.transcript_segments = segments
            
            srt_path = str(Path(file_path).with_suffix('.srt'))
            srt_content = transcribe_service.generate_srt_from_segments(segments)
            
            with open(srt_path, 'w', encoding='utf-8') as f:
                f.write(srt_content)
            
            if callback:
                callback(f"SRT生成完了: {Path(srt_path).name}")
            
            return srt_path
            
        except Exception as e:
            logger.error(f"SRT生成エラー: {e}", exc_info=True)
            if callback:
                callback(f"エラー: {str(e)}")
            raise
    
    def generate_ai_suggestion(self, 
                             file_path: str, 
                             prefix: str = "",
                             provider: Optional[str] = None,
                             callback=None) -> str:
        """Generate AI splitting suggestions.
        
        Args:
            file_path: Path to video/audio file
            prefix: Filename prefix
            callback: Optional callback function for progress updates
            
        Returns:
            Path to CSV file
        """
        try:
            if callback:
                callback("AI提案生成中...")
            
            # Generate SRT if needed
            srt_path = str(Path(file_path).with_suffix('.srt'))
            if not os.path.exists(srt_path):
                srt_path = self.generate_srt(file_path, callback)
            
            # Create AI splitter
            ai_splitter = AISplitter(provider=provider)
            
            # Set prefix if provided
            if prefix:
                ai_splitter.set_filename_prefix(prefix)
            
            # Load segments if not loaded
            if not self.transcript_segments:
                self.transcript_segments = ai_splitter.parse_srt_file(srt_path)
            
            # Generate suggestions
            video_title = Path(file_path).stem
            suggestions = ai_splitter.generate_split_suggestions(
                self.transcript_segments, 
                video_title
            )
            self._save_prompt_text(file_path, "ai_suggestion", ai_splitter.last_prompt_text, callback)

            csv_path = str(Path(file_path).with_suffix('.csv'))
            if ai_splitter.last_generation_used_fallback:
                detail = ai_splitter.last_generation_error_detail or ai_splitter.last_generation_message
                if os.path.exists(csv_path):
                    raise RuntimeError(
                        "AI提案の生成に失敗したため、既存CSVは更新していません。"
                        + (f" 理由: {detail}" if detail else "")
                    )
                if callback:
                    callback(ai_splitter.last_generation_message or "AI提案の生成に失敗したため、自動分割案を保存します。")

            # Save to CSV. A fallback is saved only when no CSV exists yet.
            ai_splitter.create_csv_from_suggestions(suggestions, csv_path)
            
            if callback and not ai_splitter.last_generation_used_fallback:
                callback(f"AI提案完了: {Path(csv_path).name}")
            
            return csv_path
            
        except Exception as e:
            logger.error(f"AI提案エラー: {e}", exc_info=True)
            if callback:
                callback(f"エラー: {str(e)}")
            raise
    
    def regenerate_suggestion(self,
                            file_path: str,
                            feedback: str,
                            context: str = "",
                            prefix: str = "",
                            provider: Optional[str] = None,
                            callback=None) -> str:
        """Regenerate AI suggestions with user feedback.
        
        Args:
            file_path: Path to video/audio file
            feedback: User feedback
            context: Conversation context
            prefix: Filename prefix
            callback: Optional callback function for progress updates
            
        Returns:
            Path to CSV file
        """
        try:
            if callback:
                callback("再提案を生成中...")
            
            # Load SRT if needed
            srt_path = str(Path(file_path).with_suffix('.srt'))
            if not os.path.exists(srt_path):
                raise ValueError("SRTファイルが見つかりません。まず「② SRT生成」を実行してください。")
            
            # Create AI splitter
            ai_splitter = AISplitter(provider=provider)
            
            # Set prefix if provided
            if prefix:
                ai_splitter.set_filename_prefix(prefix)
            
            # Load segments if not loaded
            if not self.transcript_segments:
                self.transcript_segments = ai_splitter.parse_srt_file(srt_path)

            csv_path = str(Path(file_path).with_suffix('.csv'))
            explicit_slots = self._extract_end_time_slots(feedback)
            explicit_end_times = self._resolve_end_time_slots(explicit_slots)

            requested_count_bounds = ai_splitter._extract_requested_segment_count_bounds(feedback)
            if (
                explicit_slots
                and isinstance(requested_count_bounds, tuple)
                and len(requested_count_bounds) == 2
            ):
                minimum_count, maximum_count = requested_count_bounds
                transcript_end = int(round(float(self.transcript_segments[-1].get("end_time", 0) or 0)))
                output_count = len(set(explicit_end_times))
                if explicit_end_times and explicit_end_times[-1] < transcript_end:
                    output_count += 1
                if not minimum_count <= output_count <= maximum_count:
                    count_text = (
                        str(minimum_count)
                        if minimum_count == maximum_count
                        else f"{minimum_count}〜{maximum_count}"
                    )
                    raise ValueError(
                        f"指定本数は {count_text}本ですが、"
                        f"終了時刻から作られる区間は {output_count} 本です。"
                        " 未指定の枠は xx:xx と書いて、本数と同じ数の終了時刻を並べてください。"
                    )

            # Parse feedback
            enhanced_feedback = self._parse_feedback(feedback)

            csv_context = self._load_csv_context(csv_path)
            explicit_end_time_instruction = (
                self._format_resolved_slot_note(explicit_slots, explicit_end_times)
                + self._build_explicit_end_time_instruction(explicit_end_times)
            )
            boundary_guidance = (
                "明示された終了時刻は固定です。字幕境界の都合で end_time をずらさず、タイトルと説明文の品質向上に集中してください。\n"
                if explicit_end_times else
                "字幕境界は却下理由ではなく、要望を満たした上で end_time を最も近い自然な字幕境界へ合わせるために使ってください。\n"
            )
            additional_instruction = (
                f"{csv_context}"
                f"{explicit_end_time_instruction}"
                "現在のCSV分割案がある場合は、それをベースに必要な箇所だけ修正してください。\n"
                "ユーザーが明示していない分割タイミングや既存セグメントは勝手に壊さないでください。\n\n"
                f"ユーザーからの最新の要望:\n{enhanced_feedback}\n\n"
                "ユーザーの明示指示が最優先です。\n"
                f"{boundary_guidance}"
                "必ず要望通りに分割してください。"
            )

            # Generate suggestions with context
            video_title = Path(file_path).stem
            if explicit_end_times:
                suggestions = ai_splitter.generate_fixed_time_suggestions(
                    self.transcript_segments,
                    explicit_end_times,
                    video_title,
                    instruction=additional_instruction,
                    context=context or "なし",
                    progress_callback=callback,
                )
            else:
                # A regeneration may change split boundaries.  Always give the model
                # the transcript and boundary candidates; the CSV alone does not
                # contain enough information to honor requests such as "split at
                # natural topic changes".
                suggestions = ai_splitter.generate_split_suggestions(
                    self.transcript_segments,
                    video_title,
                    conversation_context=context or "なし",
                    additional_instruction=additional_instruction,
                    progress_callback=callback,
                    user_request=feedback,
                )
            self._save_prompt_text(file_path, "regenerate", ai_splitter.last_prompt_text, callback)

            if ai_splitter.last_generation_used_fallback:
                detail = ai_splitter.last_generation_error_detail or ai_splitter.last_generation_message
                provider_label = getattr(ai_splitter, "provider_label", "")
                model = getattr(ai_splitter, "model", "")
                ai_label = (
                    f"{provider_label} {model}".strip()
                    if isinstance(provider_label, str) and isinstance(model, str)
                    else ""
                )
                raise RuntimeError(
                    "AIが要望を満たす再提案を返せなかったため、CSVは更新していません。"
                    + (f" 使用AI: {ai_label}." if ai_label else "")
                    + (f" 理由: {detail}" if detail else "")
                )
            
            # Save to CSV
            ai_splitter.create_csv_from_suggestions(suggestions, csv_path)
            
            if callback:
                callback(f"再提案完了")
            
            return csv_path
            
        except Exception as e:
            logger.error(f"再提案エラー: {e}", exc_info=True)
            if callback:
                callback(f"エラー: {str(e)}")
            raise
    
    def _parse_feedback(self, feedback: str) -> str:
        """Parse and enhance user feedback for better AI understanding.
        
        Args:
            feedback: User feedback
            
        Returns:
            Enhanced feedback
        """
        enhanced = feedback
        original_feedback = feedback

        guidance = []
        if re.search(r'\d+:\d+', original_feedback) or re.search(r'\d+分\d+秒', enhanced):
            guidance.append("指定された時刻は優先し、その前後の字幕境界を確認して最も自然な切れ目に合わせてください。")

        if re.search(r'\d+\s*本(?!目)', original_feedback) or re.search(r'\d+個のセグメント', enhanced):
            guidance.append("指定本数は必須条件です。話の区切りを優先しつつ、その本数を変えず、各分割点を自然な境界から選んでください。均等長は優先しません。")

        if re.search(r'\d+\s*[-〜~]\s*\d+\s*本(?!目)', original_feedback) or re.search(r'\d+個から\d+個のセグメント', enhanced):
            guidance.append("指定された本数の範囲内に収めてください。超過も不足も避けてください。")

        if re.search(r'\d+分(?:ごと|毎)(?:に分けて)?', original_feedback) or re.search(r'目安に分割', enhanced):
            guidance.append("時間間隔は目安です。実際の話題転換や文の終わりがある字幕境界を優先してください。")

        if "タイトル" in original_feedback:
            guidance.append("各タイトルは内容が分かる具体的な日本語にしてください。『パート1』のような連番だけの題名は禁止です。")

        if guidance:
            enhanced += "\n" + "\n".join(guidance)

        return enhanced
    
    def format_full_transcript(self, segments: List[Dict]) -> str:
        """Format segments as Full Transcript with timestamps.
        
        Args:
            segments: List of transcript segments
            
        Returns:
            Formatted transcript
        """
        if not segments:
            return "No transcript available"
        
        transcript_lines = []
        for segment in segments:
            start_time = self._seconds_to_timestamp(segment.get('start_time', 0))
            text = segment.get('text', '')
            transcript_lines.append(f"[{start_time}] {text}")
        
        return "\n".join(transcript_lines)
    
    def _seconds_to_timestamp(self, seconds: float) -> str:
        """Convert seconds to timestamp format.
        
        Args:
            seconds: Time in seconds
            
        Returns:
            Timestamp string (HH:MM:SS)
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    
    def get_plain_text_in_range(self, start_time: float, end_time: float) -> str:
        """Get plain text within time range (without timestamps).
        
        Args:
            start_time: Start time in seconds
            end_time: End time in seconds
            
        Returns:
            Plain text content within the time range
        """
        if not self.transcript_segments:
            return ""
        
        text_parts = []
        for segment in self.transcript_segments:
            seg_start = segment.get('start_time', 0)
            seg_end = segment.get('end_time', 0)
            
            # Check if segment is within range
            if seg_start >= start_time and seg_start < end_time:
                text_parts.append(segment.get('text', ''))
            elif seg_start >= end_time:
                break
        
        return ' '.join(text_parts)
    
    def process_consultation(
        self,
        question: str,
        srt_path: str = None,
        csv_path: str = None,
        callback=None,
        conversation_history: Optional[List[Dict]] = None,
        provider: Optional[str] = None,
    ) -> str:
        """Process consultation question about the video content.
        
        Args:
            question: User's question
            srt_path: Path to SRT file
            csv_path: Path to CSV file with split suggestions
            callback: Optional callback function
            
        Returns:
            AI response
        """
        try:
            if not srt_path or not os.path.exists(srt_path):
                return "まず動画ファイルを選択して、「② SRT生成」または「③ AI提案」でテキスト起こしを実行してください。"
            
            # Load transcript if needed
            if not self.transcript_segments:
                ai_splitter = AISplitter(provider=provider, require_api=False)
                self.transcript_segments = ai_splitter.parse_srt_file(srt_path)
            
            # Format transcript for context
            transcript_text = self.format_full_transcript(self.transcript_segments)
            
            # Load CSV if exists
            csv_context = self._load_csv_context(csv_path)
            
            effective_provider = get_effective_ai_provider(provider)
            api_key = get_ai_provider_api_key(effective_provider)
            if not api_key:
                return build_missing_api_key_message(effective_provider)

            context_message = load_prompt(
                "consultation_context.txt",
                segment_count=len(self.transcript_segments),
                transcript_text=transcript_text,
                csv_context=csv_context or "",
            )
            history_messages = _normalize_conversation_history(
                conversation_history,
                latest_user_message=question,
            )
            messages = list(history_messages)
            messages.append({"role": "user", "content": f"ユーザーの最新の質問:\n{question}"})

            system_prompt = (
                f"{load_prompt('consultation_system.txt')}\n\n"
                f"{context_message}"
            )
            prompt_debug_text = (
                f"[system]\n{system_prompt}\n\n"
                + "\n\n".join(
                    f"[{message['role']}]\n{message['content']}"
                    for message in messages
                )
            )
            self._save_prompt_text(srt_path, "consultation", prompt_debug_text, callback)

            if effective_provider == "anthropic":
                client = Anthropic(api_key=api_key)
                model = get_ai_provider_model(effective_provider)
                response = client.messages.create(
                    model=model,
                    system=system_prompt,
                    max_tokens=1000,
                    messages=messages,
                    **get_anthropic_model_options(model),
                )
                return extract_anthropic_text(response)

            return call_provider_text(
                effective_provider,
                get_ai_provider_model(effective_provider),
                api_key,
                system_prompt=system_prompt,
                messages=messages,
                # 推論トークンも上限に含まれるため、回答が途切れないよう余裕を持たせる
                max_output_tokens=4000,
                temperature=0.3,
            )
            
        except Exception as e:
            logger.error(f"相談処理エラー: {e}", exc_info=True)
            return f"エラーが発生しました: {str(e)}"
