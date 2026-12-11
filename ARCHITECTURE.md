# Project Architecture

## Directory Structure

The project follows a clean architecture pattern with clear separation of concerns:

```
project_root/
├── splitter/                  # Video/Audio splitting application
│   ├── app/
│   │   └── workflow.py        # GUI-independent workflow (transcribe → AI suggestion)
│   ├── core/                  # Business logic (UI-independent)
│   │   ├── media/            # Media processing functionality
│   │   │   ├── processor.py
│   │   │   ├── file_processor.py
│   │   │   ├── thumbnail.py
│   │   │   └── commands.py
│   │   ├── ai/               # AI-powered features
│   │   │   ├── splitter.py   # AI split suggestions (candidates, validation, regeneration)
│   │   │   ├── provider.py   # Anthropic / Gemini / OpenAI switching
│   │   │   ├── transcribe.py # Audio transcription (AWS Transcribe)
│   │   │   ├── processor.py  # AI processing integration
│   │   │   ├── prompt_loader.py
│   │   │   └── prompts/      # Prompt templates
│   │   └── data/             # Data handling
│   │       ├── csv_handler.py
│   │       ├── models.py
│   │       ├── schema.py
│   │       └── validators.py
│   ├── ui/                   # Tkinter GUI
│   │   ├── main.py
│   │   ├── chat_panel.py
│   │   └── srt_viewer.py
│   └── gui.py                # Main GUI entry point
│
├── uploader/                  # File upload application
│   ├── app/
│   │   └── workflow.py        # GUI-independent upload workflow
│   ├── core/                  # Business logic
│   │   ├── api/              # API interactions
│   │   │   └── course.py
│   │   ├── data/             # Data management
│   │   │   ├── manager.py
│   │   │   └── models.py
│   │   ├── validation/       # File validation
│   │   │   └── file_validator.py
│   │   └── upload_service.py # Multipart upload
│   ├── ui/                   # Tkinter GUI
│   │   └── main.py
│   ├── cli/                  # Command-line interface
│   │   └── uploader.py
│   └── gui.py                # Main GUI entry point
│
├── cutter/                    # CLI: remove a time range from a video
├── mp3_renamer/               # CLI: set MP3 title tags from filenames
│
├── tests/                     # Test suite (mirrors source structure)
│   ├── fixtures/              # Synthetic sample media
│   ├── test_splitter/
│   │   ├── fixtures/
│   │   ├── test_app/
│   │   └── test_core/
│   │       ├── test_media/
│   │       ├── test_ai/
│   │       └── test_data/
│   └── test_uploader/
│       ├── test_app/
│       ├── test_core/
│       │   ├── test_api/
│       │   ├── test_data/
│       │   └── test_validation/
│       └── test_cli/
│
└── common/                    # Shared utilities
    ├── ini.py                # Configuration management
    └── logging_setup.py
```

## Architecture Principles

### 1. Separation of Concerns
- **Core**: Business logic, independent of UI
- **UI**: User interface implementations
- **Tests**: Mirror the source structure for easy navigation

### 2. Dependency Direction
- UI depends on Core
- Core never depends on UI
- Common utilities can be used by both

### 3. Module Organization
- Each module has clear responsibilities
- Related functionality is grouped together
- Deep nesting is avoided (max 3-4 levels)

## Running the Applications

### Splitter GUI
```bash
python -m splitter.gui
# or
python splitter/gui.py
```

### Uploader GUI
```bash
python -m uploader.gui
# or
python uploader/gui.py
```

## Testing

Tests are organized to mirror the source structure:

```bash
# Run all tests
pytest tests/

# Run specific module tests
pytest tests/test_splitter/test_core/test_ai/

# Run with coverage
pytest --cov=splitter --cov=uploader tests/
```

## Import Conventions

### From UI to Core
```python
from splitter.core.ai import AISplitter
from splitter.core.data import load_csv, save_csv
from splitter.core.media import process_files
```

### From Core modules
```python
# Within core, use relative imports where appropriate
from ..data import SplitInfo
from ..media import generate_thumbnails
```

### From Tests
```python
# Always use absolute imports in tests
from splitter.core.ai.splitter import AISplitter
from uploader.core.api.course import CourseAPI
```