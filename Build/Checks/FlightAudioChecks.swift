// Run from the repository root with xcrun swift Build/Checks/FlightAudioChecks.swift.
// Read the whole AAC stream through Apple's decoder without activating audio output.
import AVFoundation
import Foundation

let resources = URL(fileURLWithPath: "App/Resources", isDirectory: true)
let catalogue = try Data(contentsOf: resources.appendingPathComponent("Narration/flight-transcripts.json"))
let captions = try JSONDecoder().decode([String: String].self, from: catalogue)
let folders = ["narration": "Narration", "carrier": "CarrierCabin", "route": "RouteVoices", "challenge": "ChallengeVoices"]
// Keep these calls short enough to leave space for the next event at double speed.
let timeLimits = ["rotate": 1.55, "taxiOut": 3.0, "goAround": 2.35, "roll": 2.2,
                  "flare": 1.8, "touchdown": 2.4, "gearDown": 4.2]
var count = 0
for (key, text) in captions {
    let parts = key.split(separator: "-").map(String.init)
    guard let kind = parts.first, let folder = folders[kind], !text.isEmpty else { fatalError("Invalid caption: \(key)") }
    let url = resources.appendingPathComponent(folder).appendingPathComponent(key + ".m4a")
    let file = try AVAudioFile(forReading: url)
    guard file.length > 0, let pcm = AVAudioPCMBuffer(pcmFormat: file.processingFormat,
                                                      frameCapacity: AVAudioFrameCount(file.length)) else {
        fatalError("Cannot allocate audio buffer: \(key)")
    }
    try file.read(into: pcm)
    let duration = Double(pcm.frameLength) / file.processingFormat.sampleRate
    if kind == "narration", let stage = parts.last, let limit = timeLimits[stage] {
        precondition(duration <= limit, "Callout too long: \(key), \(duration) seconds")
    }
    guard let channel = pcm.floatChannelData?[0], pcm.frameLength > 0 else { fatalError("Empty recording: \(key)") }
    let samples = UnsafeBufferPointer(start: channel, count: Int(pcm.frameLength))
    var energy = 0.0
    for sample in samples {
        precondition(sample.isFinite && abs(sample) < 1, "Clipping or invalid sample: \(key)")
        energy += Double(sample * sample)
    }
    precondition(energy / Double(samples.count) > 0.00012, "Recording too quiet: \(key)")
    count += 1
}
precondition(count > 0, "No flight recordings in the transcription catalogue")
print("Decoded and checked \(count) flight recordings")
