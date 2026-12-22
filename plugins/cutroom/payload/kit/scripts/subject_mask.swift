// subject_mask <image> <out.png>   -> grayscale PNG mask (255 = subject) of every foreground subject in the photo
// Apple Vision foreground instance mask (the Photos "lift subject" model, macOS 14+): people, pets, products, objects.
// person_mask only finds people; use this one for a camera, a mug, a book, a dog. Runs locally, no credits.
import Foundation
import Vision
import CoreImage

let args = CommandLine.arguments
guard args.count >= 3 else { print("usage: subject_mask <image> <out.png>"); exit(2) }
guard let img = CIImage(contentsOf: URL(fileURLWithPath: args[1])) else { print("subject_mask: cannot read \(args[1])"); exit(1) }
let handler = VNImageRequestHandler(ciImage: img, options: [:])
let req = VNGenerateForegroundInstanceMaskRequest()
do { try handler.perform([req]) } catch { print("subject_mask: \(error)"); exit(1) }
guard let obs = req.results?.first, !obs.allInstances.isEmpty else { print("subject_mask: no subject found"); exit(3) }
let buf = try! obs.generateScaledMaskForImage(forInstances: obs.allInstances, from: handler)
let mask = CIImage(cvPixelBuffer: buf)
let ctx = CIContext()
try! ctx.writePNGRepresentation(of: mask, to: URL(fileURLWithPath: args[2]), format: .L8, colorSpace: CGColorSpaceCreateDeviceGray(), options: [:])
print("subject_mask: \(obs.allInstances.count) subject(s) -> \(args[2])")
