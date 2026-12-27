# Browser camera and Render setup

See [Live performance](Performance.md) for upgrades and on-device detection.

## Try the linked iQOO on this PC first

Run python app.py, then open http://127.0.0.1:5000 in Edge or Chrome. Refresh after a server update and sign in again. Stop the current camera, click List cameras, allow camera permission, then select I2219 (Windows Virtual Camera) and click Use camera. Unlock the phone and approve any camera prompt. Confirm the scene by moving the phone. The Windows connection screen can itself appear as a video feed. If it persists, open the Windows connected-camera taskbar prompt and check the phone permission. To return to native OpenCV, choose Windows · OpenCV and Use camera.

## Hosted service

The free build uses the two YOLOv8 ONNX exports at 320 pixels on CPU with overlap tracking instead of ByteTrack. Set capture width to 640 or below. Actual Render performance and availability are unverified. The ZIP contains only application code, deployment files, this guide and three ONNX models and the browser runtime. It excludes local accounts, the database, media, logs and Python environments. Keep the repository private. Check model and dependency licenses before distributing. Do not commit passwords.

1. Extract ThreatLens-High-FPS.zip and commit the extracted files to a private Git repository. Ensure render.yaml, Dockerfile, app.py and all three .onnx files are at repository root. Commit .dockerignore too.
2. In Render, create a Blueprint from that repository. Review costs first. The supplied configuration specifies plan free and no disk. Cancel if Render requests payment. Free mode is for temporary tests only. No infrastructure was created during preparation. Refer to the [Blueprint specification](https://render.com/docs/blueprint-spec) and [disk instructions](https://render.com/docs/disks).
3. Enter THREATLENS_ADMIN and THREATLENS_PASSWORD as secret settings when prompted. Use a unique password from a password manager. These initialize the first account only when temporary storage is empty. They do not replace existing credentials. The Windows accounts remain local. A new worker invalidates sessions. The default Render hostname must be present as RENDER_EXTERNAL_HOSTNAME. For a custom domain, adapt the trusted-host list first.
4. Wait for /healthz to return HTTP 200. Open the HTTPS URL on the phone in Chrome, sign in, select Rear or Front, tap Use camera and grant permission. If the phone chooses a different camera, select its exact name via List cameras. Confirm a live scene and rising frame count. Another signed-in device can view the same feed. Never open the laptop's 127.0.0.1 address on the phone.
5. Keep the sending page in the foreground. Stop releases capture. The worker times out after 15 seconds without incoming frames once it is reading. A source switch replaces the shared feed. Use one instance and one Gunicorn worker. Extra workers do not share the capture queue or session key.

## Data handling and validation

All authenticated operators share one monitoring station, history and source controls. Use only in a trusted group. The browser sends unmasked JPEGs over HTTPS for inference. Protected previews are generated on the server. Admin-only originals, annotated clips, uploads, incident metadata and SQLite are temporary under /tmp/threatlens and may disappear during idle shutdown, restart or redeploy. Masking is imperfect. Use only authorized scenes. Do not use this service to retain evidence. Export any authorized files you need before the session ends. The operator review workflow and event limitations in the local guide apply to browser frames.

The browser captures approximately ten frames per second or fewer depending on network latency. One request runs at a time. The worker keeps the latest waiting frame. Timestamps are processing times, not synchronized phone sensor times. Quality and FPS depend on CPU, bandwidth and server load. No audio is captured.

Tested using temporary local HTTPS, a narrow Edge viewport and the Windows I2219 virtual camera. Verified browser selection, frame processing, preview rendering, Stop and camera release. Actual Android browser capture, the Linux Docker build, Render networking and cloud performance remain unverified. The container build checks imports and model loading. Validate those checks and retention on a private deployment before operational use.

## Smooth playback

Sign in as administrator in the browser that opens the source. Select This device or a listed browser camera and Use camera, or upload a browser-playable MP4. Click Smooth view · unmasked to display the local source at its own speed with the AI view in the corner. The large image in this mode is unmasked. Only enable it where authorized. Selecting the mode writes an audit event. Switching away, hiding the tab, stopping, or returning to AI view closes the unmasked player. Masked AI preview remains the default. The evidence settings are unchanged.

The local file player's controls affect only what you watch. The analysis timeline and buttons below it control the AI job. Recorded analysis still processes every frame at stride 1. Live analysis takes the newest available sample, so fast events may be missed. The inset may trail the large picture. Display FPS is measured from browser video callbacks. Analysis FPS counts processed frames separately. Remote viewers, Windows OpenCV mode, unsupported codecs, and saved server recordings without a local file use the AI view.

Earlier build tested locally on Edge using a 30 FPS research recording. The uploaded video displayed at 30 FPS with analysis measured at 3 FPS. The same video supplied as a browser MediaStream displayed at 30 FPS with analysis measured at 1.7 FPS. This was not a physical phone or a Render performance test. The 108-frame uploaded file completed analysis and produced a possible motion incident and a clip.
