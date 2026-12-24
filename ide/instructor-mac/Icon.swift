// Generate the instructor app icon without installed fonts or external artwork.
// swift ide/instructor-mac/Icon.swift Instructor.iconset
import AppKit

enum IconError: Error { case invalidDestination, drawing, encoding }

func render(points: Int, scale: Int) throws -> Data {
    let pixels = points * scale
    guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB),
          let canvas = CGContext(data: nil, width: pixels, height: pixels, bitsPerComponent: 8,
                                 bytesPerRow: 0, space: colorSpace,
                                 bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    else { throw IconError.drawing }
    canvas.translateBy(x: 0, y: CGFloat(pixels))
    canvas.scaleBy(x: CGFloat(pixels) / 1024, y: CGFloat(pixels) / -1024)
    canvas.setShouldAntialias(true)

    // Keep the background inside the transparent macOS icon grid.
    let inset: CGFloat = pixels <= 32 ? 96 : 100
    let bounds = CGRect(x: inset, y: inset, width: 1024 - 2 * inset, height: 1024 - 2 * inset)
    let teal = NSColor(srgbRed: 0.035, green: 0.275, blue: 0.27, alpha: 1).cgColor
    let mint = NSColor(srgbRed: 0.34, green: 0.96, blue: 0.74, alpha: 1).cgColor
    canvas.setFillColor(teal)
    canvas.addPath(CGPath(roundedRect: bounds, cornerWidth: 184, cornerHeight: 184, transform: nil))
    canvas.fillPath()

    // The upward stroke of the check takes the place of the A's crossbar.
    canvas.setLineJoin(.round)
    canvas.setLineCap(.round)
    canvas.setStrokeColor(NSColor.white.cgColor)
    canvas.setLineWidth(pixels <= 32 ? 110 : 100)
    canvas.addLines(between: [CGPoint(x: 268, y: 704), CGPoint(x: 474, y: 288),
                              CGPoint(x: 672, y: 704)])
    canvas.strokePath()

    let check = [CGPoint(x: 462, y: 574), CGPoint(x: 527, y: 639), CGPoint(x: 760, y: 406)]
    canvas.setLineWidth(pixels <= 32 ? 152 : 132)
    canvas.setStrokeColor(teal)
    canvas.addLines(between: check)
    canvas.strokePath()
    canvas.setLineWidth(pixels <= 32 ? 92 : 82)
    canvas.setStrokeColor(mint)
    canvas.addLines(between: check)
    canvas.strokePath()

    guard let image = canvas.makeImage() else { throw IconError.drawing }
    let bitmap = NSBitmapImageRep(cgImage: image)
    bitmap.size = NSSize(width: points, height: points)
    guard let data = bitmap.representation(using: .png, properties: [:]) else { throw IconError.encoding }
    return data
}

func generate() throws {
    guard CommandLine.arguments.count == 2 else { throw IconError.invalidDestination }
    let destination = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    guard destination.pathExtension == "iconset" else { throw IconError.invalidDestination }
    try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: false)
    for points in [16, 32, 128, 256, 512] {
        for scale in [1, 2] {
            let name = "icon_\(points)x\(points)" + (scale == 2 ? "@2x" : "") + ".png"
            try render(points: points, scale: scale).write(to: destination.appendingPathComponent(name),
                                                          options: .withoutOverwriting)
        }
    }
}

do {
    try generate()
} catch {
    FileHandle.standardError.write(Data("Usage: swift ide/instructor-mac/Icon.swift NEW_FOLDER.iconset\n\(error)\n".utf8))
    exit(1)
}
