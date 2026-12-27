# Live performance

## Updating the existing Render service

Back up any incidents you need before redeploying. Free service storage is temporary. Extract ThreatLens-High-FPS.zip and put its contents in the existing repository root on main. Keep Dockerfile, Dockerfile.dockerignore, render.yaml, the three ONNX files and app.py together. Include static/ort and engine/capture.py. Keep passwords in Render's environment settings. Check Events on the existing web service. If auto-deploy is off, use Manual Deploy → Deploy latest commit. Refresh the browser after the new deploy becomes Live.

## Choosing a view

- The default AI view follows server inference and privacy settings. Its FPS depends on server resources and upload latency. Live capture uses a one-frame slot, so under load it discards earlier frames. Stride 1 is recommended for motion detection.
- On the browser that opened the camera, sign in as administrator, choose This device or a listed camera, then Use camera → Smooth view · unmasked. Only use this where viewing the original is authorized. The main video is unmasked, including when the server masks faces. Camera frames still go to the server. Other viewers and stored evidence follow server settings.
- The local video shows display FPS. Device YOLO FPS measures fresh general object results in the browser. D IDs are local. The first use downloads about 28 MB for ONNX Runtime Web and YOLO. A worker runs one inference at a time and hides results older than 400 ms. Allow time to load. If unsupported, use a current browser with WebAssembly SIMD and OffscreenCanvas. The inset still provides server results.
- Server analysis FPS covers detections, pose when applicable, tracking and redaction. Only the server evaluates specialist weapon detections, movement alerts and evidence. Brief gestures and objects can be missed. Use recorded input with stride 1 to examine every frame.
- Live weapon scan interval defaults to 0.5 seconds between scan starts. Set it to 0 to scan every processed frame at higher CPU cost. The specialist model retains its original 640 input. Skipped scans cannot confirm an alert. Increasing the interval can hurt detection.
- On Windows, choose CPU and size 320 for the supplied ONNX exports. Custom PyTorch models require the full local installation. The PyTorch path uses streaming results and ByteTrack. CUDA device 0 enables FP16 when available. CPU ONNX uses the compatible model precision. The hosted Docker package targets CPU only.

## Implementation references

[ONNX Runtime Web performance](https://onnxruntime.ai/docs/tutorials/web/performance-diagnosis.html) · [ONNX Runtime float16](https://onnxruntime.ai/docs/performance/model-optimizations/float16.html) · [Ultralytics prediction settings](https://docs.ultralytics.com/modes/predict/) · [Render plans](https://render.com/docs/blueprint-spec)

Browser runtime files come from onnxruntime-web 1.31.1. The license is in static/ort/LICENSE.
