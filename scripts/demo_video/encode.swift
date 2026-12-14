// Składa film z klatek JPEG i ścieżek lektora (macOS AVFoundation, bez ffmpeg).
// swift encode.swift <plan.json> <wyjście.mp4>
// plan.json: {"fps":30,"width":1920,"height":1080,"frames":["/abs/f_000001.jpg",...],
//             "audio":[{"file":"/abs/01.mp3","at":0.45},...]}
import AVFoundation
import CoreImage
import Foundation
import ImageIO

struct Clip: Decodable { let file: String; let at: Double }
struct Plan: Decodable { let fps: Int32; let width: Int; let height: Int; let frames: [String]; let audio: [Clip] }

func fail(_ m: String) -> Never { FileHandle.standardError.write((m + "\n").data(using: .utf8)!); exit(1) }

let args = CommandLine.arguments
guard args.count == 3 else { fail("użycie: encode.swift plan.json out.mp4") }
let plan = try! JSONDecoder().decode(Plan.self, from: Data(contentsOf: URL(fileURLWithPath: args[1])))
let outURL = URL(fileURLWithPath: args[2])
let tmp = FileManager.default.temporaryDirectory
let videoURL = outURL.deletingPathExtension().appendingPathExtension("video.mov")
let audioURL = outURL.deletingPathExtension().appendingPathExtension("audio.m4a")
for u in [videoURL, audioURL, outURL] { try? FileManager.default.removeItem(at: u) }
_ = tmp

// ---------------------------------------------------------------- 1. wideo
let writer = try! AVAssetWriter(outputURL: videoURL, fileType: .mov)
let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
    AVVideoCodecKey: AVVideoCodecType.h264,
    AVVideoWidthKey: plan.width, AVVideoHeightKey: plan.height,
    AVVideoCompressionPropertiesKey: [
        AVVideoAverageBitRateKey: 18_000_000,
        AVVideoProfileLevelKey: AVVideoProfileLevelH264HighAutoLevel,
        AVVideoMaxKeyFrameIntervalKey: 60,
        AVVideoExpectedSourceFrameRateKey: plan.fps,
    ],
    AVVideoColorPropertiesKey: [
        AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
        AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
        AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
    ],
])
input.expectsMediaDataInRealTime = false
let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
    kCVPixelBufferWidthKey as String: plan.width, kCVPixelBufferHeightKey as String: plan.height,
])
writer.add(input)
writer.startWriting()
writer.startSession(atSourceTime: .zero)

let srgb = CGColorSpace(name: CGColorSpace.sRGB)!
var cache: (String, CGImage)? = nil
func image(_ path: String) -> CGImage {
    if let c = cache, c.0 == path { return c.1 }
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("nie mogę wczytać \(path)") }
    cache = (path, img)
    return img
}

for (i, path) in plan.frames.enumerated() {
    while !input.isReadyForMoreMediaData { usleep(2000) }
    var pb: CVPixelBuffer?
    CVPixelBufferPoolCreatePixelBuffer(nil, adaptor.pixelBufferPool!, &pb)
    guard let buf = pb else { fail("brak bufora") }
    CVPixelBufferLockBaseAddress(buf, [])
    let ctx = CGContext(data: CVPixelBufferGetBaseAddress(buf), width: plan.width, height: plan.height, bitsPerComponent: 8,
                        bytesPerRow: CVPixelBufferGetBytesPerRow(buf), space: srgb,
                        bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)!
    ctx.interpolationQuality = .high
    ctx.draw(image(path), in: CGRect(x: 0, y: 0, width: plan.width, height: plan.height))
    CVPixelBufferUnlockBaseAddress(buf, [])
    adaptor.append(buf, withPresentationTime: CMTime(value: CMTimeValue(i), timescale: plan.fps))
    if i % 600 == 0 { print("klatka \(i)/\(plan.frames.count)") }
}
input.markAsFinished()
let sem = DispatchSemaphore(value: 0)
writer.finishWriting { sem.signal() }
sem.wait()
if writer.status != .completed { fail("zapis wideo: \(String(describing: writer.error))") }
let total = CMTime(value: CMTimeValue(plan.frames.count), timescale: plan.fps)

// ---------------------------------------------------------------- 2. lektor -> AAC
let mix = AVMutableComposition()
let aTrack = mix.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)!
for c in plan.audio {
    let asset = AVURLAsset(url: URL(fileURLWithPath: c.file))
    guard let t = asset.tracks(withMediaType: .audio).first else { fail("brak audio w \(c.file)") }
    var r = t.timeRange
    let at = CMTime(seconds: c.at, preferredTimescale: 48000)
    if CMTimeAdd(at, r.duration) > total { r.duration = CMTimeSubtract(total, at) }
    try! aTrack.insertTimeRange(r, of: t, at: at)
}
func export(_ asset: AVAsset, _ preset: String, _ url: URL, _ type: AVFileType) {
    let ex = AVAssetExportSession(asset: asset, presetName: preset)!
    ex.outputURL = url
    ex.outputFileType = type
    let s = DispatchSemaphore(value: 0)
    ex.exportAsynchronously { s.signal() }
    s.wait()
    if ex.status != .completed { fail("eksport \(url.lastPathComponent): \(String(describing: ex.error))") }
}
export(mix, AVAssetExportPresetAppleM4A, audioURL, .m4a)

// ---------------------------------------------------------------- 3. mux (bez ponownego kodowania)
let final = AVMutableComposition()
let v = AVURLAsset(url: videoURL), a = AVURLAsset(url: audioURL)
let vt = final.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid)!
try! vt.insertTimeRange(CMTimeRange(start: .zero, duration: total), of: v.tracks(withMediaType: .video)[0], at: .zero)
let at = final.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid)!
let asrc = a.tracks(withMediaType: .audio)[0]
try! at.insertTimeRange(CMTimeRange(start: .zero, duration: min(asrc.timeRange.duration, total)), of: asrc, at: .zero)
export(final, AVAssetExportPresetPassthrough, outURL, .mp4)
for u in [videoURL, audioURL] { try? FileManager.default.removeItem(at: u) }
print("OK \(outURL.path) \(String(format: "%.1f", total.seconds)) s")
