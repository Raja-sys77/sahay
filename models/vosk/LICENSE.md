# Vosk Models License & Attribution

- **Project**: Vosk Offline Speech Recognition API & Models (`alphacephei/vosk-api`, <https://alphacephei.com/vosk/models>)
- **Models Used**:
  - `vosk-model-small-en-us-0.15` (Copyright 2020 Alpha Cephei Inc.)
    - SHA-256 (`.zip`): `30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498`
    - Size: 41,205,931 bytes
  - `vosk-model-small-en-in-0.4` (Indian English model for mobile Vosk applications)
    - SHA-256 (`.zip`): `20663dcac4d5cb783a579c54d98339344a688e4ec6e1b4a4b059fd1235454cc7`
    - Size: 37,573,330 bytes
- **License**: **Apache License, Version 2.0**

## Quoted License Text (Apache-2.0)

```text
Apache License
Version 2.0, January 2004
http://www.apache.org/licenses/

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```

## Vocabulary Verification Note

OpenFST `Gr.fst` symbol-table verification (`results/audio_gesture_assets_verify.json`) confirmed that `"sahay"` and `"nahi"` are absent from the static 152,217-word (`en-us-0.15`) and 72,551-word (`en-in-0.4`) FST vocabularies, while `"sa"`, `"hi"`, `"haan"`, and all English command/digit words are present. Accordingly, `config/commands.yaml` configures `wake_aliases: ["sa hi", "sahai"]` alongside `"sahay"`.
