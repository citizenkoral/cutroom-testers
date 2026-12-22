// face_rects <dir of frames>  -> JSON lines: {"file":..., "x":..,"y":..,"w":..,"h":..} normalized, origin top-left; largest face per frame
import Foundation
import Vision
import CoreImage
let dir = CommandLine.arguments[1]
let files = (try! FileManager.default.contentsOfDirectory(atPath: dir)).filter { $0.hasSuffix(".png") || $0.hasSuffix(".jpg") }.sorted()
let req = VNDetectFaceRectanglesRequest()
for f in files {
    guard let img = CIImage(contentsOf: URL(fileURLWithPath: dir + "/" + f)) else { continue }
    try! VNImageRequestHandler(ciImage: img, options: [:]).perform([req])
    if let face = (req.results ?? []).max(by: { $0.boundingBox.width * $0.boundingBox.height < $1.boundingBox.width * $1.boundingBox.height }) {
        let b = face.boundingBox   // Vision: origin bottom-left
        print("{\"file\":\"\(f)\",\"x\":\(b.minX),\"y\":\(1 - b.maxY),\"w\":\(b.width),\"h\":\(b.height)}")
    } else { print("{\"file\":\"\(f)\",\"x\":null}") }
}
