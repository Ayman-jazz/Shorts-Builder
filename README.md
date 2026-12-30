# Shorts Builder

[![Shorts Builder Banner](https://github.com/Ayman-jazz/Shorts-Builder/raw/main/banner.png.png)](https://github.com/Ayman-jazz/Shorts-Builder/blob/main/banner.png.png)

[![Shorts Builder Interface](https://github.com/Ayman-jazz/Shorts-Builder/raw/main/home-screen.webp)](https://github.com/Ayman-jazz/Shorts-Builder/blob/main/home-screen.webp)
[![Python Check](https://github.com/Ayman-jazz/Shorts-Builder/actions/workflows/python-check.yml/badge.svg)](https://github.com/Ayman-jazz/Shorts-Builder/actions/workflows/python-check.yml)

### Turn Long Videos into YouTube Shorts

Shorts Builder is an independent software project designed to simplify the creation of short-form videos from longer video content.

The application combines local video processing with AI-assisted tools to help users detect interesting moments, create vertical clips, and prepare content for platforms such as YouTube Shorts.

**Project Status: In Development**

## Overview

Shorts Builder aims to make short-form video creation easier through an accessible workflow that combines video processing, automated analysis, and AI-assisted features.

The project is being developed with a focus on local processing, flexibility, and continuous improvement.

## Features

- **Video Processing:** Work with longer videos and create shorter clips.
- **AI-Assisted Analysis:** Use local AI models to assist with video analysis.
- **Shorts Creation:** Generate vertical videos suitable for short-form platforms.
- **Peak Moment Detection:** Identify potential interesting moments in video content.
- **Manual & Automatic Workflows:** Support different approaches to selecting video segments.
- **Metadata Generation:** Assist in preparing titles, descriptions, and hashtags.
- **Local Processing:** Keep processing local whenever possible.

*Features and workflows are subject to change as development continues.*

## Technologies

- Python
- Streamlit
- FFmpeg
- Ollama
- Qwen 2.5
- yt-dlp

## Installation

### Requirements

Before running Shorts Builder, make sure you have:

- Python 3.14
- FFmpeg
- Ollama
- The required Python packages listed in `requirements.txt`

### Setup

1. Clone the repository:

   ```bash
   git clone https://github.com/Ayman-jazz/Shorts-Builder.git
   ```

2. Open the project folder:

   ```bash
   cd Shorts-Builder
   ```

3. Install the required dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Make sure FFmpeg and Ollama are installed and configured.

5. Start the application:

   ```bash
   streamlit run main.py
   ```

6. Open the local URL displayed in your terminal.

## Project Goals

- Simplify short-form video creation.
- Improve the detection and selection of interesting video moments.
- Explore practical AI-assisted video workflows.
- Generate relevant metadata for short videos.
- Provide a flexible and user-friendly experience.
- Keep processing local whenever possible.

## Project Status

**In Development**

Shorts Builder is an independent personal project. Features and capabilities are actively being developed, tested, and improved.

## Support the Project

If you find this project interesting and would like to support its development, you can contribute through PayPal.

[💛 Support Shorts Builder](https://paypal.me/olgansoul)

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
