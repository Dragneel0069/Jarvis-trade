# Personal Jarvis

PersonalJarvis.exe starts at Windows sign-in. Say **Hey Jarvis**, wait for the acknowledgement and give one command. Ctrl+Alt+J starts a request. Ctrl+Alt+M pauses or resumes listening.

| Voice command | Action |
|---|---|
| Jarvis trading open / Open Jarvis trading / Open dashboard | Run Start.bat |
| Profit and loss | Today's journal closed net and current floating P/L |
| Open positions | Count, status and up to five positions |
| Ready setups / Trading status / Show Bitcoin chart | Read scanner data or open the chart |
| Play song Without Me / Tum Hi Ho gaana bajao | Look up the named song on YouTube Music |
| Stop music | Pause the matching Chrome media session if available |
| Google search London opening range | Open search in Chrome |

Speech recognition and spoken replies run locally. Named songs and explicit searches go online. No chat fallback or spoken order actions. Use the Chrome tab to pause if Windows cannot match the track. Check status.txt for listener status and actions.log for route timing. No audio or transcripts are logged.

## Voice ID


Open the tray menu and select Set up voice ID. When the room is quiet press Start. Read the displayed phrase once on each LISTENING prompt. Three short samples and two extended samples build the profile. A sixth sample checks it. The setup window does not record before Start. Raw samples stay in memory. Only the embeddings are persisted, protected by Windows DPAPI in %LOCALAPPDATA%/TradingJarvis/voice.dpapi. To reset, remove that file while signed in to your own account and repeat setup. Missing or unreadable profiles block voice activation.

The speaker gate uses sherpa-onnx 2.0.4 and the local CAMPPlus VoxCeleb model from https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models with pywin32 for DPAPI. The gate verifies the wake audio and standalone media stop. It does not authenticate the next spoken question separately. Tray and keyboard shortcuts stay available. Voice ID does not detect playback attacks. Use Ctrl+Alt+M to pause in meetings.
