#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
xcrun swiftc -O -parse-as-library App/FlightSimulation.swift App/FlightRelief.swift \
    Build/Checks/FlightReliefChecks.swift -o "$scratch/relief"
"$scratch/relief"
