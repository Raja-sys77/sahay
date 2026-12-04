#!/usr/bin/env bash
# Download and verify Vosk small English ASR models (Spec §14.2)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

US_ZIP="vosk-model-small-en-us-0.15.zip"
US_DIR="vosk-model-small-en-us-0.15"
US_URL="https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
US_SHA256="30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"

IN_ZIP="vosk-model-small-en-in-0.4.zip"
IN_DIR="vosk-model-small-en-in-0.4"
IN_URL="https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip"
IN_SHA256="20663dcac4d5cb783a579c54d98339344a688e4ec6e1b4a4b059fd1235454cc7"

fetch_and_verify() {
    local zip_file="$1"
    local target_dir="$2"
    local url="$3"
    local expected_sha="$4"

    if [ ! -d "$target_dir" ]; then
        if [ ! -f "$zip_file" ]; then
            echo "Downloading $zip_file..."
            curl -fSL -o "$zip_file" "$url"
        fi
        echo "${expected_sha}  ${zip_file}" | sha256sum -c -
        unzip -q -o "$zip_file"
        rm -f "$zip_file"
    else
        echo "$target_dir already present."
    fi
}

fetch_and_verify "$US_ZIP" "$US_DIR" "$US_URL" "$US_SHA256"

if [ "${DOWNLOAD_EN_IN:-1}" = "1" ]; then
    fetch_and_verify "$IN_ZIP" "$IN_DIR" "$IN_URL" "$IN_SHA256"
fi

echo "Vosk models ready under $DIR"
