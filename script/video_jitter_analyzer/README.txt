================================================================================
                    STANDALONE VIDEO JITTER & FRAME DROP ANALYZER
================================================================================

A lightweight, standalone tool for measuring video jitter, frame arrival 
regularity, dropped frames, and visible lags/stutters in video recordings.

Extracted from and fully compatible with Motorola MME automation test suites 
(video_analyzer / camera_video_jitter).


--------------------------------------------------------------------------------
1. DEPENDENCIES & REQUIREMENTS
--------------------------------------------------------------------------------

Core Execution (Terminal & JSON Report):
  * Python 3.7+
  * NO 3rd-party Python packages required! (Uses standard Python library)
  * NO external binary tools required for MP4/MOV files!
    (The script includes a built-in pure Python MP4 atom parser that reads 
     presentation timestamps directly with microsecond accuracy).

Optional - Plotting Frame Arrival Graph (.PNG):
  * matplotlib (and numpy)
    To install:
      pip install matplotlib

    * Note: If matplotlib is NOT installed, the script will still analyze the 
      video completely and output the full text/JSON report; it will simply 
      skip generating the .png image.

Optional - Non-MP4 Video Formats:
  * ffprobe (part of ffmpeg)
    Only needed if you analyze non-MP4 formats (such as .mkv, .avi, .webm).
    For MP4/MOV files recorded from Android phones/cameras, ffprobe is NOT needed.


--------------------------------------------------------------------------------
2. QUICK START
--------------------------------------------------------------------------------

Place 'video_jitter_analyzer.py' in any directory and run:

  # 1. Basic analysis (auto-detects nominal FPS from video):
  python3 video_jitter_analyzer.py my_video.mp4

  # 2. Specify target nominal FPS (e.g., 30 or 60 fps):
  python3 video_jitter_analyzer.py my_video.mp4 --fps 30

  # 3. Specify output graph filename:
  python3 video_jitter_analyzer.py my_video.mp4 --fps 30 --filename jitter_graph.png

  # 4. Machine-readable JSON output (ideal for CI/CD or automation):
  python3 video_jitter_analyzer.py my_video.mp4 --fps 30 --json


--------------------------------------------------------------------------------
3. COMMAND LINE OPTIONS
--------------------------------------------------------------------------------

  path_video            Path to the video file to analyze (required).
  --fps FPS             Nominal target FPS (e.g., 24, 30, 60). If omitted, 
                        calculated automatically from the video duration and frame count.
  --filename FILENAME   Name/path for the output graph PNG image.
                        (Default: 'frame_drops.png')
  --tol-lower MS        Lower tolerance in ms below nominal frame time (Default: 15).
  --tol-upper MS        Upper tolerance in ms above nominal frame time (Default: 15).
  --json                Output results in JSON format to stdout.
  --show                Open an interactive graphical window showing the plot.


--------------------------------------------------------------------------------
4. USING AS A PYTHON MODULE
--------------------------------------------------------------------------------

You can import and use this script directly in your own Python test scripts:

  from video_jitter_analyzer import get_frame_drop_report, VideoAnalyzer

  # Functional interface (compatible with MME's get_frame_drop_report)
  report = get_frame_drop_report("my_video.mp4", fps=30, filename="output_graph")

  print("Total frames:", report.frames)
  print("Drop events:", report.drops)
  print("Estimated lost frames:", report.total_lost_frames)
  print("Drop rate:", report.rate * 100, "%")
  print("Result:", report.result)          # 'pass', 'warn', or 'fail'
  print("Graph saved to:", report.graph)

  # Inspect detected glitch / lag events
  for event in report.drop_events:
      print(f"Lag at {event.pts_time:.3f}s: interval {event.duration_ms}ms "
            f"(~{event.frames_lost} lost frames)")


--------------------------------------------------------------------------------
5. HOW THE ANALYSIS WORKS & CRITERIA
--------------------------------------------------------------------------------

1. Frame Presentation Timestamp (PTS) Calculation:
   - For every video frame, the exact timestamp is parsed from the container.
   - The interval (delta time in milliseconds) between consecutive frames is 
     measured.

2. Tolerances (matching MME standard JAGUAR-156802):
   - For a 30 FPS video:
       * Expected interval: ~33.3 ms
       * Normal arrival window: [33 - 15, 33 + 15] = [18 ms, 48 ms]
   - For a 60 FPS video:
       * Expected interval: ~16.6 ms
       * Normal arrival window: [16 - 15, 16 + 15] = [1 ms, 31 ms]
   - Any frame interval outside this tolerance window is flagged as an anomaly.

3. Drop Count & Lost Frames:
   - Drop Events: The number of times the frame arrival interval fell outside tolerances.
   - Estimated Lost Frames: If an interval takes e.g. 200 ms in a 30 fps video, 
     it skipped approximately ~5 frames during that freeze.

4. Pass / Fail Thresholds (MME standard):
   - PASS: Frame drop rate <= 1.0%
   - WARN: Frame drop rate > 1.0% and <= 3.0%
   - FAIL: Frame drop rate > 3.0%

5. Detecting Visible Stutter / Lag:
   - The "Detected Glitch / Lag Events" table in the report lists the exact 
     timestamp (in seconds) and freeze duration (in ms).
   - An interval > 100 ms represents a noticeable hitch/stutter to the human eye.


--------------------------------------------------------------------------------
6. EXAMPLE OUTPUT
--------------------------------------------------------------------------------

============================================================
               VIDEO JITTER ANALYSIS REPORT
============================================================
Duration:               12.774 s
Measured FPS:           29.43 fps
Total Frames Analyzed:  376
Drop Events Detected:   2
Estimated Lost Frames:  6
Drop Rate:              0.53 %
Overall Result:         PASS
Graph Saved To:         frame_drops.png
------------------------------------------------------------
Detected Glitch / Lag Events:
  Frame    Timestamp      Interval     Est. Lost Frames
  ----------------------------------------------------
  #222     7.457s         67 ms        ~1 frame(s)
  #260     8.896s         203 ms       ~5 frame(s)
============================================================
