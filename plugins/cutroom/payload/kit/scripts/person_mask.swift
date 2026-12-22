// person_mask <image.png | dir of frames> <out dir>   -> grayscale PNG mask per frame (255 = person)
// Apple Vision person segmentation, runs on the Neural Engine. No cloud, no credits.
import Foundation
import Vision
import CoreImage

let args = CommandLine.arguments
guard args.count >= 3 else { print("usage: person_mask <in> <outdir>"); exit(2) }
let inPath = args[1], outDir = args[2]
try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
var isDir: ObjCBool = false
var files: [String] = [inPath]
if FileManager.default.fileExists(atPath: inPath, isDirectory: &isDir), isDir.boolValue {
    files = (try! FileManager.default.contentsOfDirectory(atPath: inPath))
        .filter { $0.hasSuffix(".png") || $0.hasSuffix(".jpg") }.sorted().map { inPath + "/" + $0 }
}
let ctx = CIContext()
let req = VNGeneratePersonSegmentationRequest()
req.qualityLevel = .accurate
req.outputPixelFormat = kCVPixelFormatType_OneComponent8
var n = 0
for f in files {
    guard let img = CIImage(contentsOf: URL(fileURLWithPath: f)) else { continue }
    let handler = VNImageRequestHandler(ciImage: img, options: [:])
    try! handler.perform([req])
    guard let obs = req.results?.first else { continue }
    let mask = CIImage(cvPixelBuffer: obs.pixelBuffer)
    let sx = img.extent.width / mask.extent.width, sy = img.extent.height / mask.extent.height
    let scaled = mask.transformed(by: CGAffineTransform(scaleX: sx, y: sy))
    let name = ((f as NSString).lastPathComponent as NSString).deletingPathExtension + ".png"
    try! ctx.writePNGRepresentation(of: scaled, to: URL(fileURLWithPath: outDir + "/" + name), format: .L8, colorSpace: CGColorSpaceCreateDeviceGray(), options: [:])
    n += 1
}
print("masks written: \(n)")
