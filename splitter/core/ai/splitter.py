"""AIを使用したファイル分割提案サービス."""

import ast
import json
import logging
import math
import os
import re
import subprocess
import unicodedata
from io import StringIO
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from anthropic import Anthropic
import pandas as pd
from .provider import (
    ProviderAPIError,
    build_missing_api_key_message,
    call_provider_text,
    extract_anthropic_text,
    get_ai_provider_api_key,
    get_ai_provider_display_name,
    get_ai_provider_model,
    get_anthropic_model_options,
    get_effective_ai_provider,
)
from .prompt_loader import load_prompt
from splitter.core.media.commands import (
    convert_runtime_path_for_ffmpeg,
    resolve_ffmpeg_executable,
)
from splitter.core.data.schema import (
    COLUMN_COMMENT,
    COLUMN_CONFIDENCE,
    COLUMN_END_TIME,
    COLUMN_FILENAME,
    COLUMN_ID,
    COLUMN_TITLE,
)

logger = logging.getLogger(__name__)

ProgressCallback = Optional[Callable[[str], None]]


def _emit_progress(callback: ProgressCallback, message: str) -> None:
    """Emit a progress message when the caller is interested in updates."""
    if callback:
        callback(message)


class AISplitter:
    """AI provider を使ってテキスト起こしデータから分割提案を生成"""

    MAX_RETRY_COUNT = 2
    # 推論トークンも出力上限に含まれる provider があるため、JSON が途中で
    # 切れないよう余裕を持たせる（4000 では長尺動画の応答が途切れていた）。
    ANTHROPIC_MAX_OUTPUT_TOKENS = 8000
    MAX_OUTPUT_TOKENS = 16000
    TITLE_MAX_LENGTH = 24
    IDEAL_SEGMENT_SECONDS = 300
    MIN_SEGMENT_SECONDS = 45
    BOUNDARY_SNAP_TOLERANCE_SECONDS = 30
    CANDIDATE_WINDOW_SIZE = 5
    PROMPT_CHAR_BUDGET = 120000
    PROMPT_COMPACT_TRANSCRIPT_SEGMENTS = 160
    PROMPT_COMPACT_TRANSCRIPT_TEXT_LIMIT = 120
    PROMPT_DEFAULT_CANDIDATE_LIMIT = 120
    PROMPT_DEFAULT_CANDIDATE_TEXT_LIMIT = 140
    DEFAULT_MIN_SEGMENT_COUNT_RATIO = 0.6
    DEFAULT_MAX_SEGMENT_COUNT_RATIO = 1.6
    MAX_SEGMENT_DURATION_RATIO = 2.4
    # Explicit user limits are hard constraints.  A tolerance here previously
    # allowed an exact 20:00 segment even when the user requested "20分未満".
    DURATION_GUIDANCE_TOLERANCE_SECONDS = 0

    def __init__(self, provider: Optional[str] = None, require_api: bool = True):
        """サービスの初期化"""
        self.provider = get_effective_ai_provider(provider)
        self.provider_label = get_ai_provider_display_name(self.provider)
        self.model = get_ai_provider_model(self.provider)
        self.api_key = get_ai_provider_api_key(self.provider)
        self.client = None

        if require_api:
            if not self.api_key:
                raise ValueError(build_missing_api_key_message(self.provider))
            if self.provider == "anthropic":
                self.client = Anthropic(api_key=self.api_key)
        self.filename_prefix = None
        self.use_ai_filenames = False  # Keep filenames deterministic across providers.
        self.last_generation_used_fallback = False
        self.last_generation_message: Optional[str] = None
        self.last_generation_error_detail: Optional[str] = None
        self.last_prompt_text: Optional[str] = None

    def set_filename_prefix(self, prefix: str):
        """ファイル名のプレフィックスを設定"""
        # 半角英数字とアンダースコアのみを残す
        self.filename_prefix = re.sub(r'[^a-zA-Z0-9_]', '_', prefix).strip('_')

    def parse_srt_file(self, srt_path: str) -> List[Dict]:
        """
        SRTファイルを解析してセグメントリストを作成
        
        Args:
            srt_path: SRTファイルのパス
            
        Returns:
            セグメントのリスト
        """
        segments = []

        with open(srt_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # SRTファイルをブロックごとに分割
        blocks = content.strip().split('\n\n')

        for block in blocks:
            lines = block.strip().split('\n')
            if len(lines) >= 3:
                # タイムスタンプを解析
                time_match = re.match(r'(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})', lines[1])
                if time_match:
                    start_time = self._srt_time_to_seconds(time_match.group(1))
                    end_time = self._srt_time_to_seconds(time_match.group(2))
                    text = ' '.join(lines[2:])
                    
                    segments.append({
                        'start_time': start_time,
                        'end_time': end_time,
                        'text': text
                    })

        return segments

    def _srt_time_to_seconds(self, srt_time: str) -> float:
        """
        SRT形式の時刻を秒数に変換
        
        Args:
            srt_time: SRT形式の時刻文字列 (HH:MM:SS,mmm)
            
        Returns:
            秒数
        """
        time_part, millis = srt_time.split(',')
        hours, minutes, seconds = map(int, time_part.split(':'))
        total_seconds = hours * 3600 + minutes * 60 + seconds + int(millis) / 1000
        return total_seconds

    def get_plain_text_in_range(self, segments: List[Dict], start_time: float, end_time: float) -> str:
        """Get plain text within time range from segments.
        
        Args:
            segments: List of transcript segments
            start_time: Start time in seconds
            end_time: End time in seconds
            
        Returns:
            Plain text content within the time range
        """
        text_parts = []
        for segment in segments:
            seg_start = segment.get('start_time', 0)

            # Check if segment is within range
            if seg_start >= start_time and seg_start < end_time:
                text_parts.append(segment.get('text', ''))
            elif seg_start >= end_time:
                break

        return ' '.join(text_parts)

    def _seconds_to_hhmmss(self, seconds: float) -> str:
        """
        秒数をHH:MM:SS形式に変換
        
        Args:
            seconds: 秒数
            
        Returns:
            HH:MM:SS形式の文字列
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    def _hhmmss_to_seconds(self, value: str) -> int:
        """HH:MM:SS形式の文字列を秒数に変換."""
        parts = value.split(":")
        if len(parts) != 3:
            raise ValueError(f"Invalid time format: {value}")
        hours, minutes, seconds = map(int, parts)
        return hours * 3600 + minutes * 60 + seconds

    def _call_model(self, prompt: str) -> str:
        """Call the configured provider and return the raw text response."""
        if self.provider == "anthropic":
            if self.client is None:
                if not self.api_key:
                    raise ValueError(build_missing_api_key_message(self.provider))
                self.client = Anthropic(api_key=self.api_key)
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.ANTHROPIC_MAX_OUTPUT_TOKENS,
                messages=[
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                **get_anthropic_model_options(self.model),
            )
            return extract_anthropic_text(response)

        return call_provider_text(
            self.provider,
            self.model,
            self.api_key or "",
            user_prompt=prompt,
            max_output_tokens=self.MAX_OUTPUT_TOKENS,
            temperature=0.3,
        )

    def _extract_csv_total_duration(self, csv_text: str) -> int:
        """Return the final end time from a split CSV prompt payload."""
        df = pd.read_csv(StringIO(csv_text or ""))
        if df.empty or COLUMN_END_TIME not in df.columns:
            raise ValueError("CSVに終了時刻がありません")
        return self._hhmmss_to_seconds(str(df.iloc[-1][COLUMN_END_TIME]).strip())

    def _validate_csv_regeneration_suggestions(
        self,
        suggestions: List[Dict],
        total_duration: int,
        expected_count_bounds: Optional[tuple[int, int]] = None,
        expected_duration_bounds: Optional[tuple[Optional[int], Optional[int]]] = None,
    ) -> List[str]:
        """Validate a CSV-based regeneration response without transcript context."""
        reasons: List[str] = []
        if not suggestions:
            return ["提案が空です。"]

        if expected_count_bounds:
            min_count, max_count = expected_count_bounds
            if len(suggestions) < min_count:
                reasons.append(f"セグメント数が少なすぎます。少なくとも {min_count} 件以上にしてください。")
            if len(suggestions) > max_count:
                reasons.append(f"セグメント数が多すぎます。{max_count} 件以内に収めてください。")

        previous_end = 0
        minimum_duration = None
        maximum_duration = None
        if expected_duration_bounds:
            minimum_duration, maximum_duration = expected_duration_bounds
        for idx, suggestion in enumerate(suggestions):
            title = (suggestion.get("title") or "").strip()
            if not title:
                reasons.append(f"{idx + 1}件目の title が空です。")

            try:
                end_time = self._hhmmss_to_seconds(str(suggestion["end_time"]).strip())
            except Exception:
                reasons.append(f"{idx + 1}件目の end_time が不正です。")
                continue

            if end_time <= previous_end:
                reasons.append("終了時刻が単調増加していません。")
            if end_time > total_duration:
                reasons.append("動画の長さを超える終了時刻があります。")

            segment_duration = end_time - previous_end
            if minimum_duration is not None and segment_duration < minimum_duration:
                reasons.append(
                    f"ユーザー指定の最短長さを下回るセグメントがあります。各セグメントを {self._seconds_to_hhmmss(minimum_duration)} 以上にしてください。"
                )
            if maximum_duration is not None and segment_duration > maximum_duration:
                reasons.append(
                    f"ユーザー指定の最長長さを超えるセグメントがあります。各セグメントを {self._seconds_to_hhmmss(maximum_duration)} 以下にしてください。"
                )
            previous_end = end_time

        if previous_end != total_duration:
            reasons.append("最後の end_time が元CSVの最後の終了時刻と一致していません。")

        return reasons

    def generate_split_suggestions_from_csv(
        self,
        csv_text: str,
        feedback: str,
        conversation_context: str = "",
        progress_callback: ProgressCallback = None,
    ) -> List[Dict]:
        """Regenerate split suggestions from the current CSV and a user request."""
        self.last_generation_used_fallback = False
        self.last_generation_message = None
        self.last_generation_error_detail = None

        total_duration = self._extract_csv_total_duration(csv_text)
        expected_count_bounds = self._resolve_segment_count_bounds(
            total_duration,
            conversation_context or "",
            feedback or "",
        )
        expected_duration_bounds = self._resolve_duration_bounds(
            conversation_context or "",
            feedback or "",
        )
        segment_count_guidance = self._build_segment_count_guidance(
            total_duration,
            conversation_context or "",
            feedback or "",
        )
        duration_guidance = self._build_duration_guidance(
            conversation_context or "",
            feedback or "",
        )
        self._ensure_constraints_are_feasible(
            total_duration,
            expected_count_bounds,
            expected_duration_bounds,
        )
        base_prompt = f"""現在のCSVを、ユーザーの要求に従って修正してください。
CSVの内容をベースにし、要求に関係ない部分はできるだけ維持してください。
出力はJSON配列のみ。説明文、Markdown、コードブロックは禁止。

ルール:
- end_time は昇順にする
- 最後の end_time は元CSVの最後の end_time と同じにする
- IDは001から振り直す
- 過去の会話で確定し、今回取り消されていない条件も同時に守る
- 本数: {segment_count_guidance}
- 各セグメントの長さ: {duration_guidance}
- 本数と長さは必須条件として同時に満たす。片方を守るためにもう片方を変更しない
- 等間隔や丸い時刻へ機械的に分けず、話題転換・説明の完了・文末を優先する
- 出力前に、本数と全区間の長さを自分で再計算して条件違反がないことを確認する

# 過去の会話
{conversation_context or "なし"}

# 現在のCSV
{csv_text}

# ユーザーの要求
{feedback or "なし"}

# JSON出力スキーマ
[
  {{
    "id": "001",
    "title": "内容が分かる短いタイトル",
    "filename_slug": "english_snake_case",
    "end_time": "HH:MM:SS",
    "description": "この区間の説明",
    "confidence": "high|medium|low"
  }}
]"""

        prompt = base_prompt
        validation_errors: List[str] = []
        suggestions: Optional[List[Dict]] = None
        try:
            for attempt in range(self.MAX_RETRY_COUNT + 1):
                if attempt == 0:
                    _emit_progress(progress_callback, f"{self.provider_label}にCSV再提案を依頼しています...")
                else:
                    _emit_progress(progress_callback, f"CSV再提案を再生成しています... ({attempt + 1}回目)")

                self.last_prompt_text = prompt
                response_text = self._call_model(prompt)
                try:
                    raw_suggestions = self._extract_json_list(response_text)
                except ValueError as parse_error:
                    validation_errors = [str(parse_error)]
                    prompt = (
                        f"{base_prompt}\n\n"
                        "前回の応答はJSONとして解析できませんでした。"
                        f" エラー: {parse_error}\n"
                        "JSON配列のみを返してください。"
                    )
                    continue

                normalized = self._normalize_suggestions(raw_suggestions, total_duration)
                validation_errors = self._validate_csv_regeneration_suggestions(
                    normalized,
                    total_duration,
                    expected_count_bounds=expected_count_bounds,
                    expected_duration_bounds=expected_duration_bounds,
                )
                if not validation_errors:
                    suggestions = normalized
                    break

                prompt = (
                    f"{base_prompt}\n\n"
                    "前回の提案は採用できませんでした。以下を修正してやり直してください。\n"
                    f"{chr(10).join(f'- {reason}' for reason in validation_errors)}"
                )

            if suggestions is None:
                self.last_generation_used_fallback = True
                self.last_generation_error_detail = "; ".join(validation_errors) or "AI提案が要件を満たしませんでした。"
                self.last_generation_message = (
                    "AIが要望を満たすCSV再提案を返せませんでした。"
                    f" 理由: {self.last_generation_error_detail}"
                )
                _emit_progress(progress_callback, self.last_generation_message)
                return []

            self._apply_filenames(suggestions, [])
            self.last_generation_message = f"CSV再提案を作成しました: {len(suggestions)}件"
            _emit_progress(progress_callback, self.last_generation_message)
            return suggestions
        except Exception as exc:
            logger.error("CSV再提案の生成に失敗: %s", exc, exc_info=True)
            self.last_generation_used_fallback = True
            self.last_generation_error_detail = self._format_provider_error(exc)
            self.last_generation_message = (
                "CSV再提案の生成に失敗しました。"
                f" 理由: {self.last_generation_error_detail}"
            )
            _emit_progress(progress_callback, self.last_generation_message)
            return []

    def _build_transcript_text(self, segments: List[Dict]) -> str:
        """Build a structured transcript view for the prompt."""
        lines = []
        previous_end = 0.0
        for idx, seg in enumerate(segments, start=1):
            start_time = float(seg.get("start_time", 0))
            end_time = float(seg.get("end_time", start_time))
            gap = max(0.0, start_time - previous_end)
            duration = max(0.0, end_time - start_time)
            text = (seg.get("text", "") or "").replace("\n", " ").strip()
            lines.append(
                f"{idx:04d}. start={self._seconds_to_hhmmss(start_time)} "
                f"end={self._seconds_to_hhmmss(end_time)} "
                f"duration={duration:.1f}s gap_from_prev={gap:.1f}s text={text}"
            )
            previous_end = end_time
        return "\n".join(lines)

    def _shorten_text_for_prompt(self, text: str, limit: int) -> str:
        """Normalize and truncate text used inside prompts."""
        normalized = re.sub(r'\s+', ' ', text or '').strip()
        if limit <= 0 or len(normalized) <= limit:
            return normalized
        return f"{normalized[: max(0, limit - 6)].rstrip()} ...省略"

    def _build_compact_transcript_text(
        self,
        segments: List[Dict],
        max_segments: int,
        text_limit: int,
    ) -> str:
        """Build a compact transcript excerpt for long videos."""
        if len(segments) <= max_segments:
            return self._build_transcript_text(segments)

        selected_indices = set()
        previous_end = 0.0
        transition_keywords = (
            "次に", "では", "ここから", "続いて", "一方", "まとめ",
            "結論", "ということで", "さて", "ポイント", "最後に",
        )

        for idx, seg in enumerate(segments):
            start_time = float(seg.get("start_time", 0))
            gap = max(0.0, start_time - previous_end)
            text = (seg.get("text", "") or "").strip()
            if gap >= 2.5 or any(keyword in text for keyword in transition_keywords):
                selected_indices.add(idx)
            previous_end = float(seg.get("end_time", start_time))

        edge_count = min(6, len(segments))
        selected_indices.update(range(edge_count))
        selected_indices.update(range(max(0, len(segments) - edge_count), len(segments)))

        if len(selected_indices) < max_segments:
            step = max(1, len(segments) // max(1, max_segments - len(selected_indices)))
            for idx in range(0, len(segments), step):
                selected_indices.add(idx)
                if len(selected_indices) >= max_segments:
                    break

        ordered_indices = sorted(selected_indices)
        if len(ordered_indices) > max_segments:
            sampled = []
            stride = len(ordered_indices) / max_segments
            position = 0.0
            while len(sampled) < max_segments:
                sampled.append(ordered_indices[min(int(position), len(ordered_indices) - 1)])
                position += stride
            ordered_indices = sorted(set(sampled))

        lines = ["長尺動画のため、字幕全文ではなく代表的な抜粋を掲載します。"]
        previous_idx = None
        previous_end = 0.0
        for idx in ordered_indices:
            if previous_idx is not None and idx - previous_idx > 1:
                lines.append(f"... {idx - previous_idx - 1}セグメント省略 ...")

            seg = segments[idx]
            start_time = float(seg.get("start_time", 0))
            end_time = float(seg.get("end_time", start_time))
            gap = max(0.0, start_time - previous_end)
            duration = max(0.0, end_time - start_time)
            text = self._shorten_text_for_prompt(seg.get("text", "") or "", text_limit)
            lines.append(
                f"{idx + 1:04d}. start={self._seconds_to_hhmmss(start_time)} "
                f"end={self._seconds_to_hhmmss(end_time)} "
                f"duration={duration:.1f}s gap_from_prev={gap:.1f}s text={text}"
            )
            previous_idx = idx
            previous_end = end_time

        return "\n".join(lines)

    def _score_boundary(self, prev_segment: Dict, next_segment: Optional[Dict]) -> float:
        """Heuristically score a subtitle boundary as a split candidate."""
        score = 0.0
        prev_text = (prev_segment.get("text", "") or "").strip()
        next_text = ((next_segment or {}).get("text", "") or "").strip()
        gap_to_next = 0.0
        if next_segment is not None:
            gap_to_next = max(0.0, float(next_segment.get("start_time", 0)) - float(prev_segment.get("end_time", 0)))

        score += min(gap_to_next, 3.0) * 1.6

        if prev_text.endswith(("。", "！", "？", ".", "!", "?")):
            score += 2.0
        elif prev_text.endswith(("、", ",", "…", "ー")):
            score -= 0.8

        transition_keywords = (
            "次に", "では", "ここから", "続いて", "一方で", "まとめ", "結論",
            "ということで", "さて", "では次", "ポイント", "最後に"
        )
        if any(keyword in next_text for keyword in transition_keywords):
            score += 1.5
        if any(keyword in prev_text for keyword in ("まとめ", "結論", "以上", "最後に")):
            score += 1.2

        return round(score, 2)

    def _build_boundary_candidates(self, segments: List[Dict]) -> List[Dict]:
        """Create candidate split boundaries from subtitle boundaries."""
        if len(segments) < 2:
            return []

        candidates = []
        for idx in range(len(segments) - 1):
            prev_segment = segments[idx]
            next_segment = segments[idx + 1]
            boundary_second = int(round(float(prev_segment.get("end_time", 0))))
            prev_parts = []
            next_parts = []

            for offset in range(max(0, idx - self.CANDIDATE_WINDOW_SIZE + 1), idx + 1):
                prev_parts.append((segments[offset].get("text", "") or "").strip())
            for offset in range(idx + 1, min(len(segments), idx + 1 + self.CANDIDATE_WINDOW_SIZE)):
                next_parts.append((segments[offset].get("text", "") or "").strip())

            candidate = {
                "time_seconds": boundary_second,
                "timecode": self._seconds_to_hhmmss(boundary_second),
                "gap_to_next": round(max(0.0, float(next_segment.get("start_time", 0)) - float(prev_segment.get("end_time", 0))), 1),
                "prev_text": " ".join(filter(None, prev_parts)),
                "next_text": " ".join(filter(None, next_parts)),
                "score": self._score_boundary(prev_segment, next_segment),
            }
            candidates.append(candidate)

        deduped = {}
        for candidate in candidates:
            time_seconds = candidate["time_seconds"]
            existing = deduped.get(time_seconds)
            if existing is None or candidate["score"] > existing["score"]:
                deduped[time_seconds] = candidate

        return [deduped[key] for key in sorted(deduped)]

    def _build_candidates_text(self, candidates: List[Dict]) -> str:
        """Format boundary candidates for the prompt."""
        if not candidates:
            return "候補境界なし"

        lines = []
        for candidate in candidates:
            lines.append(
                f"- time={candidate['timecode']} score={candidate['score']:.2f} gap={candidate['gap_to_next']:.1f}s\n"
                f"  prev={candidate['prev_text']}\n"
                f"  next={candidate['next_text']}"
            )
        return "\n".join(lines)

    def _build_candidates_prompt_text(
        self,
        candidates: List[Dict],
        total_candidates: int,
        text_limit: int,
    ) -> str:
        """Format selected candidates for the prompt with shortened context."""
        if not candidates:
            return "候補境界なし"

        lines = []
        if total_candidates > len(candidates):
            lines.append(
                f"全候補 {total_candidates} 件のうち、スコアと時間帯のバランスを見て "
                f"{len(candidates)} 件に絞って掲載しています。"
            )

        for candidate in candidates:
            lines.append(
                f"- time={candidate['timecode']} score={candidate['score']:.2f} gap={candidate['gap_to_next']:.1f}s\n"
                f"  prev={self._shorten_text_for_prompt(candidate['prev_text'], text_limit)}\n"
                f"  next={self._shorten_text_for_prompt(candidate['next_text'], text_limit)}"
            )

        return "\n".join(lines)

    def _select_prompt_candidates(
        self,
        candidates: List[Dict],
        total_duration: int,
        limit: int,
    ) -> List[Dict]:
        """Select a balanced subset of candidates for the prompt."""
        if len(candidates) <= limit:
            return candidates

        selected: Dict[int, Dict] = {}
        bucket_count = max(12, min(limit // 2, 24))
        total_duration = max(1, total_duration)

        for bucket_index in range(bucket_count):
            bucket_start = (total_duration * bucket_index) // bucket_count
            bucket_end = (total_duration * (bucket_index + 1)) // bucket_count
            bucket_candidates = [
                candidate for candidate in candidates
                if bucket_start <= candidate["time_seconds"] < bucket_end
            ]
            if not bucket_candidates:
                continue

            best = max(
                bucket_candidates,
                key=lambda candidate: (candidate["score"], candidate["gap_to_next"]),
            )
            selected[best["time_seconds"]] = best

        ranked_candidates = sorted(
            candidates,
            key=lambda candidate: (candidate["score"], candidate["gap_to_next"]),
            reverse=True,
        )
        for candidate in ranked_candidates:
            if len(selected) >= limit:
                break
            selected.setdefault(candidate["time_seconds"], candidate)

        return [selected[key] for key in sorted(selected)[:limit]]

    def _build_generation_prompt(
        self,
        segments: List[Dict],
        candidates: List[Dict],
        video_title: str,
        total_duration: int,
        conversation_context: str,
        additional_instruction: str,
        segment_count_guidance: str,
        duration_guidance: str,
        target_segment_count: Optional[int] = None,
    ) -> str:
        """Build a prompt, compressing transcript/candidates if necessary."""
        if target_segment_count is None:
            target_segment_count = self._estimate_target_segment_count(total_duration)
        prompt_variants = (
            {
                "transcript_mode": "full",
                "candidate_limit": min(len(candidates), 180),
                "candidate_text_limit": 220,
            },
            {
                "transcript_mode": "compact",
                "candidate_limit": min(len(candidates), 140),
                "candidate_text_limit": 160,
            },
            {
                "transcript_mode": "compact",
                "candidate_limit": min(len(candidates), self.PROMPT_DEFAULT_CANDIDATE_LIMIT),
                "candidate_text_limit": self.PROMPT_DEFAULT_CANDIDATE_TEXT_LIMIT,
            },
            {
                "transcript_mode": "summary",
                "candidate_limit": min(len(candidates), 80),
                "candidate_text_limit": 100,
            },
        )

        last_prompt = ""
        for variant in prompt_variants:
            transcript_mode = variant["transcript_mode"]
            if transcript_mode == "full":
                transcript_text = self._build_transcript_text(segments)
            elif transcript_mode == "compact":
                transcript_text = self._build_compact_transcript_text(
                    segments,
                    max_segments=self.PROMPT_COMPACT_TRANSCRIPT_SEGMENTS,
                    text_limit=self.PROMPT_COMPACT_TRANSCRIPT_TEXT_LIMIT,
                )
            else:
                transcript_text = (
                    "長尺動画のため字幕全文は省略します。候補境界一覧の prev / next / gap を優先して判断してください。"
                )

            prompt_candidates = self._select_prompt_candidates(
                candidates,
                total_duration,
                max(1, variant["candidate_limit"]),
            )
            candidates_text = self._build_candidates_prompt_text(
                prompt_candidates,
                total_candidates=len(candidates),
                text_limit=variant["candidate_text_limit"],
            )

            prompt = load_prompt(
                "split_suggestions.txt",
                video_title=video_title,
                transcript_text=transcript_text,
                candidates_text=candidates_text,
                total_duration=self._seconds_to_hhmmss(total_duration),
                target_segment_count=target_segment_count,
                segment_count_guidance=segment_count_guidance,
                duration_guidance=duration_guidance,
                conversation_context=conversation_context or "なし",
                additional_instruction=additional_instruction or "なし",
            )
            last_prompt = prompt
            if len(prompt) <= self.PROMPT_CHAR_BUDGET:
                return prompt

        return last_prompt

    def _format_provider_error(self, error: Exception) -> str:
        """Format provider errors into a compact user-facing detail."""
        message = str(error).strip() or error.__class__.__name__
        status_match = re.search(r"Error code:\s*(\d+)", message)
        detail_match = re.search(r"'message': '([^']+)'", message)
        detail = detail_match.group(1) if detail_match else message

        if isinstance(error, ProviderAPIError):
            return str(error)

        module_name = error.__class__.__module__
        if module_name.startswith("anthropic"):
            if status_match:
                return f"Anthropic {status_match.group(1)} / {detail}"
            return f"Anthropic / {detail}"

        return detail

    def _estimate_target_segment_count(self, total_duration: float) -> int:
        """Estimate a reasonable fallback segment count."""
        if total_duration <= 0:
            return 1
        return max(1, round(total_duration / self.IDEAL_SEGMENT_SECONDS))

    def _extract_requested_segment_count_bounds(self, text: str) -> Optional[tuple[int, int]]:
        """Extract preferred segment-count bounds from prompt instructions."""
        normalized = unicodedata.normalize("NFKC", text or "")
        range_patterns = (
            r'(?<![:\d])(\d+)\s*個から\s*(\d+)\s*個のセグメント',
            r'(?<![:\d])(\d+)\s*[-〜~]\s*(\d+)\s*本(?!\s*[目日])',
            r'(?<![:\d])(\d+)\s*本\s*(?:か|または|もしくは)\s*(\d+)\s*本(?!\s*[目日])',
        )
        for pattern in range_patterns:
            match = re.search(pattern, normalized)
            if match:
                left = int(match.group(1))
                right = int(match.group(2))
                lower = min(left, right)
                upper = max(left, right)
                if lower > 0:
                    return lower, upper

        max_match = re.search(r'最大(?:でも)?\s*(\d+)\s*本(?!\s*[目日])', normalized)
        if max_match:
            upper = int(max_match.group(1))
            if upper > 0:
                return 1, upper

        upper_bound_patterns = (
            r'(?<![:\d])(\d+)\s*本(?:くらい|ぐらい)?まで(?:に分割)?',
            r'(?<![:\d])(\d+)\s*本以内',
        )
        for pattern in upper_bound_patterns:
            match = re.search(pattern, normalized)
            if match:
                upper = int(match.group(1))
                if upper > 0:
                    return 1, upper

        exact_patterns = (
            r'(?<![:\d])(\d+)\s*個のセグメント',
            r'(?<![:\d])(\d+)\s*本(?:くらい|ぐらい|で|に|まで)?(?!\s*[目日])',
        )
        for pattern in exact_patterns:
            match = re.search(pattern, normalized)
            if match:
                count = int(match.group(1))
                if count > 0:
                    return count, count

        return None

    def _resolve_segment_count_bounds(
        self,
        total_duration: int,
        conversation_context: str,
        additional_instruction: str,
    ) -> tuple[int, int]:
        """Resolve expected segment-count bounds from user instructions or defaults."""
        for text in (additional_instruction, conversation_context):
            explicit_bounds = self._extract_requested_segment_count_bounds(text)
            if explicit_bounds:
                return explicit_bounds

        target_count = self._estimate_target_segment_count(total_duration)
        lower = max(1, int(math.floor(target_count * self.DEFAULT_MIN_SEGMENT_COUNT_RATIO)))
        upper = max(
            lower,
            target_count + 2,
            int(math.ceil(target_count * self.DEFAULT_MAX_SEGMENT_COUNT_RATIO)),
        )
        return lower, upper

    def _build_segment_count_guidance(
        self,
        total_duration: int,
        conversation_context: str,
        additional_instruction: str,
    ) -> str:
        """Build human-readable segment-count guidance for the prompt."""
        bounds = self._resolve_segment_count_bounds(
            total_duration,
            conversation_context,
            additional_instruction,
        )
        target_count = self._estimate_target_segment_count(total_duration)
        if bounds[0] == bounds[1]:
            return f"ユーザー指定は {bounds[0]} 本。原則としてこの本数に合わせる"
        if (
            self._extract_requested_segment_count_bounds(additional_instruction or "")
            or self._extract_requested_segment_count_bounds(conversation_context or "")
        ):
            return f"ユーザー指定レンジは {bounds[0]}〜{bounds[1]} 本。この範囲から外れない"
        return (
            f"明示指定なし。自然な切れ目を優先しつつ、おおむね {target_count} 本前後。"
            f" 少なすぎても多すぎても避け、特に {bounds[0]} 本未満の大括りは不可"
        )

    def _extract_requested_duration_bounds(self, text: str) -> tuple[Optional[int], Optional[int]]:
        """Extract explicit per-segment min/max duration constraints in seconds."""
        normalized = text or ""
        minimum_seconds: Optional[int] = None
        maximum_seconds: Optional[int] = None

        min_patterns = (
            r'(?:最低|最短|短くても|少なくとも)\s*(\d+)\s*分',
            r'(\d+)\s*分以上',
        )
        max_patterns = (
            r'(?:最大(?:でも)?|最長|長くても|多くても)\s*(\d+)\s*分',
            r'(\d+)\s*分以下',
            r'(\d+)\s*分くらいまで',
        )

        range_match = re.search(
            r'(\d+)\s*分\s*(?:から|〜|~|～|-)\s*(\d+)\s*分',
            normalized,
        )
        if range_match:
            left = int(range_match.group(1)) * 60
            right = int(range_match.group(2)) * 60
            minimum_seconds = min(left, right)
            maximum_seconds = max(left, right)

        for pattern in min_patterns:
            match = re.search(pattern, normalized)
            if match:
                minimum_seconds = int(match.group(1)) * 60
                break

        for pattern in max_patterns:
            match = re.search(pattern, normalized)
            if match:
                maximum_seconds = int(match.group(1)) * 60
                break

        exclusive_max_patterns = (
            r'(\d+)\s*分未満',
            r'(\d+)\s*分より(?:も)?短(?:く|い)',
        )
        for pattern in exclusive_max_patterns:
            match = re.search(pattern, normalized)
            if match:
                maximum_seconds = max(0, int(match.group(1)) * 60 - 1)
                break

        return minimum_seconds, maximum_seconds

    def _ensure_constraints_are_feasible(
        self,
        total_duration: int,
        count_bounds: tuple[int, int],
        duration_bounds: tuple[Optional[int], Optional[int]],
    ) -> None:
        """Reject contradictory hard constraints before asking the model."""
        minimum_duration, maximum_duration = duration_bounds
        feasible_counts = []
        for count in range(count_bounds[0], count_bounds[1] + 1):
            minimum_total = count * (minimum_duration or 0)
            maximum_total = count * (maximum_duration if maximum_duration is not None else total_duration)
            if minimum_total <= total_duration <= maximum_total:
                feasible_counts.append(count)

        if feasible_counts:
            return

        count_text = (
            str(count_bounds[0])
            if count_bounds[0] == count_bounds[1]
            else f"{count_bounds[0]}〜{count_bounds[1]}"
        )
        raise ValueError(
            f"指定された本数（{count_text}本）と各セグメントの長さを、"
            f"動画全体 {self._seconds_to_hhmmss(total_duration)} で同時に満たせません。"
        )

    def _resolve_duration_bounds(
        self,
        conversation_context: str,
        additional_instruction: str,
    ) -> tuple[Optional[int], Optional[int]]:
        """Resolve explicit per-segment duration constraints from user instructions."""
        minimum_seconds: Optional[int] = None
        maximum_seconds: Optional[int] = None

        for text in (additional_instruction, conversation_context):
            min_value, max_value = self._extract_requested_duration_bounds(text)
            if min_value is not None and minimum_seconds is None:
                minimum_seconds = min_value
            if max_value is not None and maximum_seconds is None:
                maximum_seconds = max_value

        return minimum_seconds, maximum_seconds

    def _build_duration_guidance(
        self,
        conversation_context: str,
        additional_instruction: str,
    ) -> str:
        """Build human-readable duration guidance for the prompt."""
        min_seconds, max_seconds = self._resolve_duration_bounds(
            conversation_context,
            additional_instruction,
        )
        if min_seconds is None and max_seconds is None:
            return "明示指定なし"
        if min_seconds is not None and max_seconds is not None:
            return (
                f"必須: 各セグメントは {self._seconds_to_hhmmss(min_seconds)} 以上 "
                f"{self._seconds_to_hhmmss(max_seconds)} 以下"
            )
        if min_seconds is not None:
            return f"必須: 各セグメントは {self._seconds_to_hhmmss(min_seconds)} 以上"
        return f"必須: 各セグメントは {self._seconds_to_hhmmss(max_seconds)} 以下"

    def _quarter_minute_bias_ratio(self, times: List[int]) -> float:
        """Return the share of times that sit on 15-second boundaries."""
        if not times:
            return 0.0
        hits = sum(1 for value in times if value % 15 == 0)
        return hits / len(times)

    def _validate_suggestions(
        self,
        suggestions: List[Dict],
        segments: List[Dict],
        candidates: List[Dict],
        expected_count_bounds: Optional[tuple[int, int]] = None,
        expected_duration_bounds: Optional[tuple[Optional[int], Optional[int]]] = None,
    ) -> List[str]:
        """Validate AI output and return a list of rejection reasons."""
        reasons: List[str] = []
        if not suggestions:
            return ["提案が空です。"]

        total_duration = int(round(float(segments[-1].get("end_time", 0))))
        candidate_seconds = {candidate["time_seconds"] for candidate in candidates}
        if expected_count_bounds:
            min_count, max_count = expected_count_bounds
            if len(suggestions) < min_count:
                reasons.append(
                    f"セグメント数が少なすぎます。少なくとも {min_count} 件以上の、もっと具体的な章立てにしてください。"
                )
            if len(suggestions) > max_count:
                reasons.append(
                    f"セグメント数が多すぎます。{max_count} 件以内に収めてください。"
                )

        previous_end = 0
        interior_times: List[int] = []
        average_duration = total_duration / max(1, len(suggestions))
        minimum_duration = None
        maximum_duration = None
        if expected_duration_bounds:
            minimum_duration, maximum_duration = expected_duration_bounds
        for idx, suggestion in enumerate(suggestions):
            title = (suggestion.get("title") or "").strip()
            if re.match(
                r'^(?:パート|part|Part|セクション|section|Section|チャプター|chapter|区切り|segment|Segment|セグメント)\s*[_-]?\d+$',
                title,
            ):
                reasons.append("タイトルが汎用的すぎます。内容が分かる具体的なタイトルにしてください。")

            try:
                end_time = self._hhmmss_to_seconds(suggestion["end_time"])
            except Exception:
                reasons.append(f"{idx + 1}件目の end_time が不正です。")
                continue

            if end_time <= previous_end:
                reasons.append("終了時刻が単調増加していません。")
            if end_time > total_duration:
                reasons.append("動画の長さを超える終了時刻があります。")

            segment_duration = end_time - previous_end
            if len(suggestions) > 1 and total_duration >= 180 and segment_duration < self.MIN_SEGMENT_SECONDS:
                reasons.append("短すぎるセグメントがあります。")
            if minimum_duration is not None and segment_duration + self.DURATION_GUIDANCE_TOLERANCE_SECONDS < minimum_duration:
                reasons.append(
                    f"ユーザー指定の最短長さを下回るセグメントがあります。各セグメントを {self._seconds_to_hhmmss(minimum_duration)} 以上にしてください。"
                )
            if maximum_duration is not None and segment_duration - self.DURATION_GUIDANCE_TOLERANCE_SECONDS > maximum_duration:
                reasons.append(
                    f"ユーザー指定の最長長さを超えるセグメントがあります。各セグメントを {self._seconds_to_hhmmss(maximum_duration)} 以下にしてください。"
                )
            if (
                len(suggestions) >= 3
                and segment_duration > max(900, average_duration * self.MAX_SEGMENT_DURATION_RATIO)
            ):
                reasons.append("長すぎて複数の別話題を抱え込んだセグメントがあります。もっと細かく分けてください。")

            if idx < len(suggestions) - 1:
                interior_times.append(end_time)
                if candidate_seconds and end_time not in candidate_seconds:
                    nearest_distance = min(abs(end_time - candidate) for candidate in candidate_seconds)
                    if nearest_distance > 2:
                        reasons.append("字幕境界への補正後も不自然に離れた時刻が含まれています。")

            previous_end = end_time

        if previous_end != total_duration:
            reasons.append("最後の end_time が動画末尾と一致していません。")

        candidate_bias_ratio = self._quarter_minute_bias_ratio(sorted(candidate_seconds))
        if (
            len(interior_times) >= 2
            and self._quarter_minute_bias_ratio(interior_times) >= 0.8
            and candidate_bias_ratio < 0.6
        ):
            reasons.append("00/15/30/45 秒への偏りが強すぎます。")

        return reasons

    def _normalize_suggestions(
        self,
        raw_suggestions: List[Dict],
        total_duration: int,
    ) -> List[Dict]:
        """Normalize AI output into the internal suggestion schema."""
        normalized = []
        for idx, suggestion in enumerate(raw_suggestions, start=1):
            end_time = suggestion.get("end_time") or self._seconds_to_hhmmss(total_duration)
            title = re.sub(r"\s+", " ", (suggestion.get("title") or f"パート {idx}")).strip()
            description = (
                suggestion.get("description")
                or suggestion.get("comment")
                or ""
            ).strip()
            filename_slug = self._sanitize_filename_slug(
                suggestion.get("filename_slug")
                or suggestion.get("filename")
                or ""
            )
            if self._is_generic_filename_slug(filename_slug):
                filename_slug = ""
            confidence = (suggestion.get("confidence") or "").strip().lower()
            if confidence not in {"high", "medium", "low"}:
                confidence = ""

            normalized.append(
                {
                    "id": f"{idx:03d}",
                    "title": title or f"パート {idx}",
                    "end_time": end_time,
                    "comment": description,
                    "filename_slug": filename_slug,
                    "confidence": confidence,
                }
            )

        if normalized:
            normalized[-1]["end_time"] = self._seconds_to_hhmmss(total_duration)
        return normalized

    def _snap_to_candidate_boundary(
        self,
        target_time: int,
        candidate_seconds: List[int],
        previous_end: int,
    ) -> int:
        """Snap a proposed split time to the nearest eligible subtitle boundary."""
        eligible = [candidate for candidate in candidate_seconds if candidate > previous_end]
        if not eligible:
            return target_time

        nearest = min(eligible, key=lambda candidate: (abs(candidate - target_time), candidate))
        if abs(nearest - target_time) > self.BOUNDARY_SNAP_TOLERANCE_SECONDS:
            return target_time
        return nearest

    def _snap_suggestions_to_candidate_boundaries(
        self,
        suggestions: List[Dict],
        candidates: List[Dict],
        total_duration: int,
    ) -> List[Dict]:
        """Snap interior split points to nearby subtitle boundaries before validation."""
        if not suggestions or not candidates:
            return suggestions

        candidate_seconds = sorted({candidate["time_seconds"] for candidate in candidates})
        snapped: List[Dict] = []
        previous_end = 0

        for idx, suggestion in enumerate(suggestions):
            updated = dict(suggestion)
            if idx == len(suggestions) - 1:
                updated["end_time"] = self._seconds_to_hhmmss(total_duration)
                snapped.append(updated)
                break

            try:
                end_time = self._hhmmss_to_seconds(updated["end_time"])
            except Exception:
                snapped.append(updated)
                continue

            snapped_time = self._snap_to_candidate_boundary(end_time, candidate_seconds, previous_end)
            updated["end_time"] = self._seconds_to_hhmmss(snapped_time)
            previous_end = snapped_time
            snapped.append(updated)

        return snapped

    def _sanitize_filename_slug(self, raw_value: str) -> str:
        """Normalize an AI-provided filename slug."""
        value = (raw_value or "").strip().lower()
        value = re.sub(r"^\d+[_-]+", "", value)
        value = value.replace("-", "_")
        value = re.sub(r"\s+", "_", value)
        value = re.sub(r"[^a-z0-9_]", "_", value)
        value = re.sub(r"_+", "_", value).strip("_")
        return value

    def _is_generic_filename_slug(self, value: str) -> bool:
        """Return True when the slug is too generic to be useful."""
        if not value or value.isdigit():
            return True

        generic_patterns = (
            r"(?:segment|section|part|chapter|clip|file|title|content|untitled)(?:_\d{1,3})?",
            r"section_[a-z]$",
        )
        return any(re.fullmatch(pattern, value) for pattern in generic_patterns)

    def _compose_output_filename(self, filename_slug: str, fallback_index: int) -> str:
        """Compose the final output filename with prefix and numbering."""
        if self.filename_prefix:
            return f"{self.filename_prefix}_{fallback_index:02d}_{filename_slug}"
        return f"{fallback_index:03d}_{filename_slug}"

    def _generate_title_based_filename(self, suggestion: Dict, fallback_index: int) -> str:
        """Generate a sanitized filename from AI slug or suggestion title."""
        explicit_slug = self._sanitize_filename_slug(suggestion.get("filename_slug", ""))
        if explicit_slug and not self._is_generic_filename_slug(explicit_slug):
            return self._compose_output_filename(explicit_slug, fallback_index)

        safe_title = (suggestion.get("title") or "").strip()
        keyword_mapping = [
            (r"イントロ", "intro"),
            (r"前回|復習", "review"),
            (r"今回|導入|テーマ紹介|テーマ", "intro"),
            (r"オープニング|開始", "opening"),
            (r"メイン|本編", "main"),
            (r"環境設定|環境構築|セットアップ", "setup"),
            (r"トラブルシューティング|トラブル対応|問題解決|エラー対応", "troubleshooting"),
            (r"画像処理", "image_processing"),
            (r"OCR", "ocr"),
            (r"理論", "theory"),
            (r"デモンストレーション|デモ", "demo"),
            (r"実行", "execution"),
            (r"開発ノウハウ|開発手法|AI活用|実践", "development"),
            (r"エンディング", "ending"),
            (r"Google\s*Vision\s*API|Vision\s*API", "vision_api"),
            (r"Google\s*Cloud|Cloud", "cloud"),
            (r"APIキー", "api_key"),
            (r"アカウント", "account"),
            (r"アプリケーション|アプリ", "app"),
            (r"課題提示|宿題", "assignment"),
            (r"まとめ", "summary"),
            (r"次回予告", "next_steps"),
            (r"結論", "conclusion"),
            (r"前半", "first_half"),
            (r"後半", "second_half"),
            (r"章", "chapter"),
            (r"セクション", "section"),
            (r"パート", "part"),
        ]

        matched_parts = []
        for pattern, slug in keyword_mapping:
            match = re.search(pattern, safe_title, flags=re.IGNORECASE)
            if match:
                matched_parts.append((match.start(), slug))

        filename_parts = []
        for _, slug in sorted(matched_parts, key=lambda item: item[0]):
            if slug not in filename_parts:
                filename_parts.append(slug)

        if not filename_parts:
            ascii_words = re.findall(r"[A-Za-z0-9]+", safe_title)
            filename_parts = [word.lower() for word in ascii_words]

        filename = "_".join(filename_parts)
        filename = re.sub(r"_+", "_", filename).strip("_")

        if not filename or filename.isdigit():
            filename = f"segment_{fallback_index:03d}"

        return self._compose_output_filename(filename, fallback_index)

    def _single_segment_filename(self) -> str:
        """Return a deterministic filename for single-segment fallback output."""
        if self.filename_prefix:
            return f"{self.filename_prefix}_01_full"
        return "001_full"

    def _build_single_segment_suggestion(
        self,
        total_duration: int,
        title: str = "全編",
        comment: str = "音声が検出されなかったため、全編を1セグメントとして扱います。",
    ) -> List[Dict]:
        """Create a single full-length suggestion for silent media."""
        return [
            {
                "id": "001",
                "filename": self._single_segment_filename(),
                "title": title,
                "end_time": self._seconds_to_hhmmss(max(1, total_duration)),
                "comment": comment,
                "confidence": "high",
            }
        ]

    def _get_media_duration_seconds(self, media_path: str) -> int:
        """Read media duration using ffmpeg stderr output."""
        ffmpeg_command = resolve_ffmpeg_executable()
        runtime_path = convert_runtime_path_for_ffmpeg(media_path, ffmpeg_command)
        result = subprocess.run(
            [ffmpeg_command, "-i", runtime_path],
            capture_output=True,
            text=True,
            check=False,
        )
        output = "\n".join(part for part in [result.stdout, result.stderr] if part)
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
        if not match:
            raise ValueError(f"動画の長さを取得できませんでした: {media_path}")

        hours = int(match.group(1))
        minutes = int(match.group(2))
        seconds = float(match.group(3))
        return max(1, int(round(hours * 3600 + minutes * 60 + seconds)))

    def _derive_fallback_title(self, text: str, part_num: int) -> str:
        """Build a reasonable title from transcript text for fallback suggestions."""
        normalized = re.sub(r'\s+', ' ', text or '').replace('--', ' ').strip()
        if not normalized:
            return f"セクション {part_num}"

        for separator in ('。', '！', '？', '.', '!', '?'):
            normalized = normalized.split(separator)[0].strip()

        clauses = [chunk.strip() for chunk in re.split(r'[、,]', normalized) if chunk.strip()]
        candidate = clauses[0] if clauses else normalized

        fillers = (
            "えー", "えっと", "あの", "その", "まあ", "ま", "うん",
            "はい", "じゃあ", "さて", "さてさて", "ということで",
        )
        changed = True
        while candidate and changed:
            changed = False
            for filler in fillers:
                if candidate.startswith(filler):
                    candidate = candidate[len(filler):].lstrip(" 、。,.　")
                    changed = True

        candidate = re.sub(r'^[^0-9A-Za-zぁ-んァ-ヶ一-龥]+', '', candidate)
        candidate = re.sub(r'[^0-9A-Za-zぁ-んァ-ヶ一-龥ー\s]', ' ', candidate)
        candidate = re.sub(r'\s+', ' ', candidate).strip()

        if len(candidate) < 4:
            return f"セクション {part_num}"
        return candidate[:30]

    def _apply_filenames(self, suggestions: List[Dict], segments: List[Dict]) -> None:
        """Populate filenames for suggestions."""
        for idx, suggestion in enumerate(suggestions, start=1):
            suggestion['filename'] = self._generate_title_based_filename(suggestion, idx)

    def _parse_json_candidate(self, candidate: str) -> Any:
        """Parse a JSON-like candidate, tolerating common model formatting mistakes."""
        cleaned = (candidate or "").strip().lstrip("\ufeff")
        if not cleaned:
            raise ValueError("empty JSON candidate")

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            repaired = re.sub(r",\s*([}\]])", r"\1", cleaned)
            if repaired != cleaned:
                try:
                    return json.loads(repaired)
                except json.JSONDecodeError:
                    pass

        return ast.literal_eval(cleaned)

    def _coerce_json_payload_to_list(self, payload: Any) -> List[Dict]:
        """Coerce a parsed model payload into the suggestion list schema."""
        if isinstance(payload, list):
            if all(isinstance(item, dict) for item in payload):
                return payload
            raise ValueError("AIレスポンスの配列要素がオブジェクトではありません")

        if isinstance(payload, dict):
            for key in ("suggestions", "splits", "segments", "items", "data", "result"):
                value = payload.get(key)
                if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                    return value
            list_values = [
                value for value in payload.values()
                if isinstance(value, list) and all(isinstance(item, dict) for item in value)
            ]
            if len(list_values) == 1:
                return list_values[0]

        raise ValueError("AIレスポンスが分割提案の配列ではありません")

    def _iter_balanced_json_candidates(self, text: str, opening: str, closing: str) -> List[str]:
        """Return balanced JSON-looking substrings while respecting quoted strings."""
        candidates: List[str] = []
        start_index: Optional[int] = None
        depth = 0
        in_string = False
        escape_next = False

        for index, char in enumerate(text):
            if in_string:
                if escape_next:
                    escape_next = False
                elif char == "\\":
                    escape_next = True
                elif char == '"':
                    in_string = False
                continue

            if char == '"':
                in_string = True
                continue

            if char == opening:
                if depth == 0:
                    start_index = index
                depth += 1
            elif char == closing and depth > 0:
                depth -= 1
                if depth == 0 and start_index is not None:
                    candidates.append(text[start_index:index + 1])
                    start_index = None

        return candidates

    def _extract_json_list(self, response_text: str) -> List[Dict]:
        """Extract and parse the first usable suggestion list from a model response."""
        text = (response_text or "").strip()
        if not text:
            raise ValueError("AIレスポンスが空です")

        candidates: List[str] = [text]
        candidates.extend(
            match.group(1).strip()
            for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
        )
        candidates.extend(self._iter_balanced_json_candidates(text, "[", "]"))
        candidates.extend(self._iter_balanced_json_candidates(text, "{", "}"))

        seen = set()
        errors: List[str] = []
        for candidate in candidates:
            candidate = candidate.strip()
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                payload = self._parse_json_candidate(candidate)
                return self._coerce_json_payload_to_list(payload)
            except Exception as exc:
                errors.append(str(exc))

        detail = errors[-1] if errors else "JSON候補が見つかりませんでした"
        raise ValueError(f"AIレスポンスからJSONを抽出できませんでした: {detail}")

    def generate_split_suggestions(
        self,
        segments: List[Dict],
        video_title: str = "動画",
        conversation_context: str = "",
        additional_instruction: str = "",
        progress_callback: ProgressCallback = None,
        user_request: Optional[str] = None,
    ) -> List[Dict]:
        """
        AIを使用して分割提案を生成
        
        Args:
            segments: タイムスタンプ付きセグメントのリスト
            video_title: 動画のタイトル
            conversation_context: 過去の会話
            additional_instruction: AIへ渡す追加指示（CSV などの付帯情報を含んでよい）
            user_request: 本数・長さの制約を読み取る対象となるユーザーの要望文。
                省略時は additional_instruction 全体から読み取る。
            
        Returns:
            分割提案のリスト
        """
        if not segments:
            return []

        # 本数・長さの制約は、CSV 表などを含む additional_instruction ではなく
        # ユーザーの要望文だけから読み取る（表中の "00:45:51 本日の…" 等の誤検出を防ぐ）。
        constraint_text = additional_instruction if user_request is None else user_request

        self.last_generation_used_fallback = False
        self.last_generation_message = None
        self.last_generation_error_detail = None

        _emit_progress(progress_callback, f"字幕を解析しています... ({len(segments)}セグメント)")

        total_duration = int(round(float(segments[-1].get("end_time", 0))))
        candidates = self._build_boundary_candidates(segments)
        expected_count_bounds = self._resolve_segment_count_bounds(
            total_duration,
            conversation_context or "",
            constraint_text or "",
        )
        expected_duration_bounds = self._resolve_duration_bounds(
            conversation_context or "",
            constraint_text or "",
        )
        self._ensure_constraints_are_feasible(
            total_duration,
            expected_count_bounds,
            expected_duration_bounds,
        )
        segment_count_guidance = self._build_segment_count_guidance(
            total_duration,
            conversation_context or "",
            constraint_text or "",
        )
        duration_guidance = self._build_duration_guidance(
            conversation_context or "",
            constraint_text or "",
        )
        # ユーザーが本数を指定している場合は、目安の本数・自動分割案もその範囲に合わせる。
        target_segment_count = min(
            max(self._estimate_target_segment_count(total_duration), expected_count_bounds[0]),
            expected_count_bounds[1],
        )
        base_prompt = self._build_generation_prompt(
            segments,
            candidates,
            video_title=video_title,
            total_duration=total_duration,
            conversation_context=conversation_context or "なし",
            additional_instruction=additional_instruction or "なし",
            segment_count_guidance=segment_count_guidance,
            duration_guidance=duration_guidance,
            target_segment_count=target_segment_count,
        )

        try:
            prompt = base_prompt
            validation_errors: List[str] = []
            suggestions: Optional[List[Dict]] = None

            for attempt in range(self.MAX_RETRY_COUNT + 1):
                if attempt == 0:
                    _emit_progress(progress_callback, f"{self.provider_label}に分割案の生成を依頼しています...")
                else:
                    _emit_progress(progress_callback, f"AI提案を再生成しています... ({attempt + 1}回目)")
                self.last_prompt_text = prompt
                response_text = self._call_model(prompt)
                try:
                    raw_suggestions = self._extract_json_list(response_text)
                except ValueError as parse_error:
                    validation_errors = [str(parse_error)]
                    logger.warning("AI分割提案のJSON抽出に失敗しました: %s", parse_error)
                    prompt = (
                        f"{base_prompt}\n\n"
                        "前回の応答はJSONとして解析できませんでした。"
                        f" エラー: {parse_error}\n"
                        "説明文、Markdown、コードフェンス、箇条書きは禁止です。"
                        " 必ずJSON配列のみを返してください。"
                    )
                    continue
                normalized = self._normalize_suggestions(raw_suggestions, total_duration)
                normalized = self._snap_suggestions_to_candidate_boundaries(
                    normalized,
                    candidates,
                    total_duration,
                )
                validation_errors = self._validate_suggestions(
                    normalized,
                    segments,
                    candidates,
                    expected_count_bounds=expected_count_bounds,
                    expected_duration_bounds=expected_duration_bounds,
                )

                if not validation_errors:
                    suggestions = normalized
                    break

                logger.warning("AI分割提案を再生成します: %s", "; ".join(validation_errors))
                prompt = (
                    f"{base_prompt}\n\n"
                    "前回の提案は採用不可でした。以下を修正してやり直してください。\n"
                    f"{chr(10).join(f'- {reason}' for reason in validation_errors)}\n"
                    "ユーザーの明示指示を優先しつつ、各 end_time は最も近い字幕境界に合わせてください。"
                    " 最後の end_time は必ず動画末尾にしてください。"
                )

            if suggestions is None:
                logger.error("AI提案の検証に失敗したため、SRT境界ベースのfallbackを使用します")
                self.last_generation_used_fallback = True
                self.last_generation_error_detail = "; ".join(validation_errors) or "AI提案が要件を満たしませんでした。"
                self.last_generation_message = (
                    "AI提案が要件を満たさなかったため、自動分割案に切り替えました。"
                    f" 理由: {self.last_generation_error_detail}"
                )
                _emit_progress(progress_callback, self.last_generation_message)
                return self._generate_default_suggestions(segments, target_segment_count)

            self._apply_filenames(suggestions, segments)
            self.last_generation_message = f"AI分割案を作成しました: {len(suggestions)}件"
            _emit_progress(progress_callback, f"AI分割案を作成しました: {len(suggestions)}件")
            return suggestions

        except Exception as e:
            logger.error(f"AI分割提案の生成に失敗: {e}", exc_info=True)
            self.last_generation_used_fallback = True
            self.last_generation_error_detail = self._format_provider_error(e)
            self.last_generation_message = (
                "AI提案の生成に失敗したため、自動分割案に切り替えました。"
                f" 理由: {self.last_generation_error_detail}"
            )
            _emit_progress(progress_callback, self.last_generation_message)
            return self._generate_default_suggestions(segments, target_segment_count)

    def _generate_default_suggestions(
        self,
        segments: List[Dict],
        target_segment_count: Optional[int] = None,
    ) -> List[Dict]:
        """
        デフォルトの分割提案を生成（SRT境界ベース）
        
        Args:
            segments: セグメントのリスト
            target_segment_count: 分割本数。省略時は動画の長さから見積もる
            
        Returns:
            デフォルトの分割提案
        """
        if not segments:
            return []

        total_duration = int(round(float(segments[-1]['end_time'])))
        candidates = self._build_boundary_candidates(segments)
        if target_segment_count is None:
            target_segment_count = self._estimate_target_segment_count(total_duration)
        selected_times: List[int] = []
        previous_time = 0

        if target_segment_count > 1 and candidates:
            for split_index in range(1, target_segment_count):
                expected_time = int(round(total_duration * split_index / target_segment_count))
                remaining_splits = target_segment_count - split_index
                remaining_min_end = total_duration - remaining_splits * self.MIN_SEGMENT_SECONDS

                eligible = [
                    candidate for candidate in candidates
                    if previous_time + self.MIN_SEGMENT_SECONDS <= candidate["time_seconds"] <= remaining_min_end
                    and candidate["time_seconds"] not in selected_times
                ]
                if not eligible:
                    continue

                best_candidate = max(
                    eligible,
                    key=lambda candidate: candidate["score"] - (abs(candidate["time_seconds"] - expected_time) / 45.0),
                )
                selected_times.append(best_candidate["time_seconds"])
                previous_time = best_candidate["time_seconds"]

        segment_ends = sorted(selected_times)
        if not segment_ends or segment_ends[-1] != total_duration:
            segment_ends.append(total_duration)

        suggestions = []
        previous_end = 0
        for part_num, end_time in enumerate(segment_ends, start=1):
            segment_text = self.get_plain_text_in_range(segments, previous_end, end_time)
            title = self._derive_fallback_title(segment_text, part_num)
            suggestion = {
                'id': f"{part_num:03d}",
                'title': title,
                'end_time': self._seconds_to_hhmmss(end_time),
                'comment': (
                    f"自動分割案: {self._seconds_to_hhmmss(previous_end)} - "
                    f"{self._seconds_to_hhmmss(end_time)}"
                ),
                'confidence': '',
            }
            suggestion['filename'] = self._generate_title_based_filename(suggestion, part_num)
            suggestions.append({
                'id': suggestion['id'],
                'filename': suggestion['filename'],
                'title': suggestion['title'],
                'end_time': suggestion['end_time'],
                'comment': suggestion['comment'],
                'confidence': suggestion['confidence'],
            })
            previous_end = end_time

        return suggestions

    def build_suggestions_from_end_times(
        self,
        segments: List[Dict],
        end_times: List[int],
        comment_prefix: str = "ユーザー指定区切り",
    ) -> List[Dict]:
        """Build suggestions directly from explicit end times."""
        if not segments:
            return []

        total_duration = int(round(float(segments[-1]["end_time"])))
        normalized_end_times = sorted({int(value) for value in end_times if int(value) > 0})
        if not normalized_end_times:
            raise ValueError("有効な終了時刻が指定されていません。")
        total_duration = max(total_duration, normalized_end_times[-1])

        if normalized_end_times[-1] != total_duration:
            normalized_end_times.append(total_duration)

        suggestions = []
        previous_end = 0
        for part_num, end_time in enumerate(normalized_end_times, start=1):
            if end_time <= previous_end:
                raise ValueError("終了時刻は前の区切りより後ろである必要があります。")

            segment_text = self.get_plain_text_in_range(segments, previous_end, end_time)
            title = self._derive_fallback_title(segment_text, part_num)
            suggestion = {
                "id": f"{part_num:03d}",
                "title": title,
                "end_time": self._seconds_to_hhmmss(end_time),
                "comment": (
                    f"{comment_prefix}: {self._seconds_to_hhmmss(previous_end)} - "
                    f"{self._seconds_to_hhmmss(end_time)}"
                ),
                "confidence": "high",
            }
            suggestion["filename"] = self._generate_title_based_filename(suggestion, part_num)
            suggestions.append(suggestion)
            previous_end = end_time

        return suggestions

    def _build_fixed_time_metadata_prompt(
        self,
        base_suggestions: List[Dict],
        segments: List[Dict],
        video_title: str,
        instruction: str,
        context: str,
    ) -> str:
        """Build a prompt that asks only for metadata for fixed split ranges."""
        range_lines = []
        previous_end = 0
        for suggestion in base_suggestions:
            end_time = self._hhmmss_to_seconds(suggestion["end_time"])
            transcript = self._shorten_text_for_prompt(
                self.get_plain_text_in_range(segments, previous_end, end_time),
                1800,
            )
            range_lines.append(
                f"- id={suggestion['id']} start={self._seconds_to_hhmmss(previous_end)} "
                f"end={suggestion['end_time']}\n"
                f"  transcript={transcript}"
            )
            previous_end = end_time

        return (
            f"動画「{video_title}」について、固定済み分割範囲のタイトルとコメントだけを作成してください。\n"
            "重要: 分割数、id、end_time は絶対に変更しないでください。統合、削除、追加は禁止です。\n"
            "各範囲に対して title / filename_slug / description / confidence だけを書いてください。\n"
            "title は短く具体的な日本語、description は動画説明欄に使える自然な日本語にしてください。\n"
            "filename_slug は半角英小文字・数字・アンダースコアのみの具体的な英語 snake_case にしてください。\n"
            "confidence は high / medium / low のいずれかです。\n\n"
            f"過去の文脈:\n{context or 'なし'}\n\n"
            f"ユーザーの最新要望:\n{instruction or 'なし'}\n\n"
            "固定済み分割範囲:\n"
            f"{chr(10).join(range_lines)}\n\n"
            "出力は必ずJSON配列のみです。説明文、Markdown、コードフェンスは禁止です。\n"
            "配列の要素数は固定済み分割範囲と同じにしてください。\n"
        )

    def generate_fixed_time_suggestions(
        self,
        segments: List[Dict],
        end_times: List[int],
        video_title: str = "動画",
        instruction: str = "",
        context: str = "",
        progress_callback: ProgressCallback = None,
    ) -> List[Dict]:
        """Generate suggestions for user-fixed end times without letting AI change timings."""
        base_suggestions = self.build_suggestions_from_end_times(segments, end_times)
        if not base_suggestions:
            return []

        self.last_generation_used_fallback = False
        self.last_generation_message = None
        self.last_generation_error_detail = None

        try:
            _emit_progress(progress_callback, f"{self.provider_label}に固定時刻のタイトル生成を依頼しています...")
            prompt = self._build_fixed_time_metadata_prompt(
                base_suggestions,
                segments,
                video_title,
                instruction=instruction,
                context=context,
            )
            self.last_prompt_text = prompt
            metadata_items = self._extract_json_list(self._call_model(prompt))
            if len(metadata_items) != len(base_suggestions):
                raise ValueError(
                    f"固定範囲は {len(base_suggestions)} 件ですが、AI応答は {len(metadata_items)} 件でした"
                )

            enhanced = []
            for idx, base in enumerate(base_suggestions, start=1):
                metadata = metadata_items[idx - 1]
                title = re.sub(r"\s+", " ", (metadata.get("title") or base["title"])).strip()
                title = title[: self.TITLE_MAX_LENGTH].rstrip(" ・-/") or base["title"]
                comment = (
                    metadata.get("description")
                    or metadata.get("comment")
                    or base.get("comment", "")
                ).strip()
                confidence = (metadata.get("confidence") or "medium").strip().lower()
                if confidence not in {"high", "medium", "low"}:
                    confidence = "medium"
                suggestion = {
                    "id": base["id"],
                    "title": title,
                    "end_time": base["end_time"],
                    "comment": comment,
                    "filename_slug": metadata.get("filename_slug") or metadata.get("filename") or "",
                    "confidence": confidence,
                }
                suggestion["filename"] = self._generate_title_based_filename(suggestion, idx)
                enhanced.append(suggestion)

            self.last_generation_message = f"固定時刻に基づく再提案を作成しました: {len(enhanced)}件"
            return enhanced
        except Exception as exc:
            logger.warning("固定時刻のメタデータ生成に失敗したため、固定時刻の自動タイトルを使用します: %s", exc, exc_info=True)
            self.last_generation_error_detail = str(exc)
            self.last_generation_message = (
                "固定時刻どおりにCSVを作成しました。"
                f" タイトル生成のAI応答は採用できませんでした: {exc}"
            )
            return base_suggestions

    def create_csv_from_suggestions(
        self,
        suggestions: List[Dict],
        output_path: str,
        progress_callback: ProgressCallback = None,
    ) -> str:
        """
        分割提案からCSVファイルを作成
        
        Args:
            suggestions: 分割提案のリスト
            output_path: 出力CSVファイルのパス
            
        Returns:
            作成したCSVファイルのパス
        """
        # DataFrameに変換
        df_data = []
        for suggestion in suggestions:
            df_data.append({
                COLUMN_ID: str(suggestion['id']),  # 文字列として保存
                COLUMN_FILENAME: suggestion['filename'],
                COLUMN_TITLE: suggestion['title'],
                COLUMN_END_TIME: suggestion['end_time'],
                COLUMN_COMMENT: suggestion.get('comment', ''),
                COLUMN_CONFIDENCE: suggestion.get('confidence', ''),
            })
        
        df = pd.DataFrame(df_data)
        
        # CSVファイルを保存
        df.to_csv(output_path, index=False, encoding='utf-8')
        logger.info(f"分割提案CSVを保存しました: {output_path}")
        _emit_progress(progress_callback, f"CSVを保存しました: {Path(output_path).name}")
        
        return output_path
    
    def suggest_splits_from_srt(self, srt_path: str, video_path: str) -> str:
        """
        SRTファイルから分割提案を生成してCSVファイルを作成
        
        Args:
            srt_path: SRTファイルのパス
            video_path: 動画ファイルのパス
            
        Returns:
            作成したCSVファイルのパス
        """
        # SRTファイルを解析
        segments = self.parse_srt_file(srt_path)
        
        if not segments:
            raise ValueError("SRTファイルからセグメントを抽出できませんでした")
        
        # 動画タイトルを取得
        video_title = Path(video_path).stem
        
        # AI分割提案を生成
        suggestions = self.generate_split_suggestions(segments, video_title)
        self._save_last_prompt_for_media(video_path, "ai_suggestion")
        
        # CSVファイルのパスを決定
        csv_path = Path(video_path).with_suffix('.csv')
        
        # CSVファイルを作成
        self.create_csv_from_suggestions(suggestions, str(csv_path))
        
        return str(csv_path)

    def _save_last_prompt_for_media(
        self,
        media_path: str,
        purpose: str,
        progress_callback: ProgressCallback = None,
    ) -> Optional[Path]:
        """Save the final prompt sent to AI next to the media file."""
        if not isinstance(self.last_prompt_text, str) or not self.last_prompt_text:
            return None
        prompt_path = Path(media_path).with_suffix(f".{purpose}.prompt.txt")
        try:
            prompt_path.write_text(self.last_prompt_text, encoding="utf-8")
            logger.info("AI prompt saved: %s", prompt_path)
            _emit_progress(progress_callback, f"AI prompt保存: {prompt_path.name}")
            return prompt_path
        except OSError as exc:
            logger.warning("AI prompt could not be saved to %s: %s", prompt_path, exc)
            return None
    
    def generate_ai_filename(self, content: str, index: int) -> str:
        """Generate AI-based filename from content.
        
        Args:
            content: Text content of the segment
            index: Segment index (for numbering)
            
        Returns:
            AI-generated filename (alphanumeric only, no extension)
        """
        try:
            prompt = load_prompt(
                "filename_generation.txt",
                content=content[:500],
            )

            if self.provider == "anthropic":
                if self.client is None:
                    if not self.api_key:
                        raise ValueError(build_missing_api_key_message(self.provider))
                    self.client = Anthropic(api_key=self.api_key)
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=50,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                    **get_anthropic_model_options(self.model),
                )
                filename = extract_anthropic_text(response).strip()
            else:
                filename = call_provider_text(
                    self.provider,
                    self.model,
                    self.api_key or "",
                    user_prompt=prompt,
                    max_output_tokens=50,
                    temperature=0.3,
                ).strip()
            # Sanitize filename
            filename = re.sub(r'[^a-zA-Z0-9_]', '_', filename)
            filename = re.sub(r'_+', '_', filename)
            filename = filename.strip('_').lower()
            
            return filename
            
        except Exception as e:
            logger.warning(f"AI filename generation failed: {e}")
            return f"segment_{index:02d}"
    
    def generate_ai_filenames_parallel(self, segments_data: List[Dict]) -> List[str]:
        """Generate AI filenames for multiple segments in parallel.
        
        Args:
            segments_data: List of dicts with 'content' and 'index' keys
            
        Returns:
            List of generated filenames
        """
        filenames = [None] * len(segments_data)

        for data in sorted(segments_data, key=lambda item: item["index"]):
            index = data["index"]
            try:
                filenames[index] = self.generate_ai_filename(data["content"], index)
            except Exception as e:
                logger.warning(f"Failed to generate filename for segment {index}: {e}")
                filenames[index] = f"segment_{index:02d}"

        return filenames
    
    def suggest_splits_from_segments(
        self,
        segments: List[Dict],
        video_path: str,
        progress_callback: ProgressCallback = None,
    ) -> str:
        """
        タイムスタンプ付きセグメントから分割提案を生成してCSVファイルを作成
        
        Args:
            segments: タイムスタンプ付きセグメントのリスト
            video_path: 動画ファイルのパス
            
        Returns:
            作成したCSVファイルのパス
        """
        self.last_generation_used_fallback = False
        self.last_generation_message = None
        self.last_generation_error_detail = None

        if not segments:
            total_duration = self._get_media_duration_seconds(video_path)
            suggestions = self._build_single_segment_suggestion(total_duration)
            csv_path = Path(video_path).with_suffix('.csv')
            self.create_csv_from_suggestions(
                suggestions,
                str(csv_path),
                progress_callback=progress_callback,
            )
            self.last_generation_used_fallback = True
            self.last_generation_message = "音声が検出されなかったため、全編1セグメントのCSVを保存しました。"
            _emit_progress(progress_callback, self.last_generation_message)
            return str(csv_path)
        
        # 動画タイトルを取得
        video_title = Path(video_path).stem
        
        # AI分割提案を生成
        suggestions = self.generate_split_suggestions(
            segments,
            video_title,
            progress_callback=progress_callback,
        )
        self._save_last_prompt_for_media(
            video_path,
            "ai_suggestion",
            progress_callback=progress_callback,
        )
        
        # CSVファイルのパスを決定
        csv_path = Path(video_path).with_suffix('.csv')
        
        # CSVファイルを作成
        self.create_csv_from_suggestions(
            suggestions,
            str(csv_path),
            progress_callback=progress_callback,
        )
        
        return str(csv_path)
