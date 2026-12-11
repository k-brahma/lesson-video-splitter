from splitter.core.ai.processor import AIProcessor


def test_extract_end_time_slots_keeps_xx_placeholder_and_compact_hour_time():
    processor = AIProcessor()

    slots = processor._extract_end_time_slots(
        "00:24:00\n00:36:10\nxx:xx:xx\n0102:52\n01:20:24"
    )

    assert slots == [1440, 2170, None, 3772, 4824]


def test_extract_end_time_slots_accepts_mmss_placeholder():
    processor = AIProcessor()

    slots = processor._extract_end_time_slots("xx:xx\n03:56\n48:50\n\nの3本にする")

    assert slots == [None, 236, 2930]


def test_standalone_slot_block_ignores_time_range_in_prose():
    processor = AIProcessor()

    slots = processor._extract_end_time_slots(
        "xx:xx\n30:56\n48:50\n\nxx:xx は 10:00-20:00 の間の適切な値で。"
    )

    assert slots == [None, 1856, 2930]


def test_resolve_end_time_slots_preserves_requested_count():
    processor = AIProcessor()
    processor.transcript_segments = [
        {"start_time": 0, "end_time": 1440, "text": "part 1"},
        {"start_time": 1440, "end_time": 2170, "text": "part 2"},
        {"start_time": 2170, "end_time": 2700, "text": "debug follow-up"},
        {"start_time": 2700, "end_time": 3046, "text": "question resolved"},
        {"start_time": 3046, "end_time": 3772, "text": "str method"},
        {"start_time": 3772, "end_time": 4824, "text": "review"},
    ]

    slots = processor._extract_end_time_slots(
        "00:24:00\n00:36:10\nxx:xx:xx\n0102:52\n01:20:24"
    )

    assert processor._resolve_end_time_slots(slots) == [1440, 2170, 3046, 3772, 4824]
