# ThreatLens motion and photo update

## Deploy the free edition

Back up wanted Render evidence before redeploying. Free instance storage is temporary. Extract the updated archive and upload its contents at the existing GitHub repository root. Replace the old files, including Dockerfile and .dockerignore. Verify tinylens.onnx and engine/strikes.py are visible in GitHub, and that .dockerignore includes !tinylens.onnx. Keep the existing admin secrets in Render. Check that Render deployed the new commit. Refresh the app and look for Check a picture under AI detection. No personal recordings, credentials, legacy evidence or external test data are included.

## Demonstration

- For pictures open AI detection, choose a JPEG or PNG under Check a picture, and select Analyze picture. The browser sends a resized copy to the server. The photo itself is not saved as evidence. Only the operator, time and number of detections are logged. Any label can be wrong. A picture is not proof of a real weapon.
- For movement use a consented recorded clip, such as a staged research sample from [UT-Interaction, set 1](https://huggingface.co/datasets/dronefreak/UT-Interaction/tree/main/data/set1). Choose Recorded video and Load & play. No need to act out physical contact. Leave Pose analysis and Possible strikes on, set Process every N frames to 1, and leave the class filter blank. Look for two poses in the feed. Alerts are linked to the source time, not the time it takes the server to analyze the recording.
- Only monitored footage creates incidents. The specialist requires repeated observations and by default at least 0.25 source seconds. Its default confidence cutoff is 0.40. Older saved settings may retain a different value. A specialist detection overrides an overlapping scissors prediction only when its own threshold is met. The base YOLO knife class remains active. Turning off the specialist removes its live detections and leaves the photo tool available.
- The free cloud CPU can miss rapid live motions when the frame rate is low. Recorded input preserves the selected frames even when inference is slower than playback. Each uploaded recording is copied to the server. Use only footage you have permission to process.
- The action rule associates distinct poses to tracked people, compares shoulder-relative wrist movement, arm extension and proximity to a second person's upper body, then checks subsequent body separation. It requires visible shoulders, elbows and wrists. Occlusion, perspective and tracking swaps can cause misses. Gesturing, sports and high-fives may cause false alerts. It is not a trained violence classifier. It cannot establish contact, injury, intent, identity or criminal conduct.

## Test scope

- The lightweight backend previously iterated over the pose model before person detection and skipped pose inference. Ordering is now explicit. In the first staged punch clip, both poses were available on 36 of 36 sampled frames after the fix, versus zero before.
- Development set was the first four punch, four hug and four pointing clips of UT-Interaction set 1 at 10 sampled frames per second. The final rule triggered on three punches and none of the hugs or pointing clips. Pointing samples lacked two simultaneous pose detections. These samples were used to adjust the rule. On additional sequences 5–10 the same rule triggered on four of six punch clips and neither of two additional hugs. These are limited observations. No general accuracy estimate is implied.
- A separate full-pipeline run using all 108 frames of 00_seq1_punch.mp4 generated a possible punch-like motion alert at 2.17 s and six verified evidence files. Windows peak working set during the free-mode check was about 326 MiB. Actual Linux/Render load and phone latency were not tested.
- At the default cutoff, four of ten COCO examples selected for large knife annotations produced a specialist knife label. Nine of ten initial gun-labelled test images in Subh775/WeaponDetection_Grouped produced a gun label. Some nominal knife samples in that grouped dataset also produced gun predictions. No box matching, ground-truth audit or independence from model training data was established. Results on a phone filming a display can differ substantially. A direct JPEG test with COCO val2017 image 2592 returned a knife prediction. A narrow Edge viewport test also displayed that prediction and created no incident.
- Calibration requires more labeled videos from the actual camera and ordinary nonviolent control clips. No recognition guarantee.

## Sources

The specialist is the unmodified quantized ONNX file of [tinylens/weapon-detector-small](https://huggingface.co/tinylens/weapon-detector-small/tree/fdc931a209472ba4cbd4e5653205b9a1f70c5f61/onnx), renamed tinylens.onnx. The publisher lists Apache 2.0, included in Apache-2.0.txt. SHA-256 dee9596d514c7ccfe3f5af7e08d4155bd309802479415bf65dee0d8f7a895afa. Both original YOLO exports remain subject to their own license terms.

Motion samples from M. S. Ryoo and J. K. Aggarwal, UT-Interaction Dataset, ICPR SDHA 2010, via the [research mirror](https://huggingface.co/datasets/dronefreak/UT-Interaction). Photo checks used [Subh775/WeaponDetection_Grouped](https://huggingface.co/datasets/Subh775/WeaponDetection_Grouped) and [COCO](https://cocodataset.org/) images selected using [COCO knife annotations](https://huggingface.co/datasets/thomas-resaro/coco-knife-subset). Test footage and photos are not redistributed.

