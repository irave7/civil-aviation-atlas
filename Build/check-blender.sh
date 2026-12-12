#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
ln -s "$PWD/App/Resources" "$scratch/Resources"
xcrun swiftc -parse-as-library App/Airport.swift App/AirportSiteCatalog.swift App/BlenderAssetLibrary.swift \
    Build/Checks/AirportLayoutChecks.swift -o "$scratch/check-layouts"
"$scratch/check-layouts"
xcrun swiftc -parse-as-library App/BlenderAssetLibrary.swift Build/Checks/BlenderAssetChecks.swift \
    -o "$scratch/check-models"
"$scratch/check-models"
