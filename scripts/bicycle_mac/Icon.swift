// Draw an original app mark at each native scale. No external image resources.
import AppKit

let directory = URL(fileURLWithPath: CommandLine.arguments[1])
for width in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let n = width * scale
        let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        let canvas = NSGraphicsContext(bitmapImageRep: image)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = canvas
        let unit = CGFloat(n) / 100
        canvas.cgContext.scaleBy(x: unit, y: unit)
        let tile = NSBezierPath(roundedRect: NSRect(x: 8, y: 8, width: 84, height: 84),
                                xRadius: 19, yRadius: 19)
        NSColor(srgbRed: 0.07, green: 0.28, blue: 0.68, alpha: 1).setFill()
        tile.fill()
        let shape = NSBezierPath()
        shape.lineWidth = 8
        shape.lineCapStyle = .round
        shape.lineJoinStyle = .round
        shape.move(to: NSPoint(x: 24,y: 29))
        shape.line(to: NSPoint(x: 45,y: 73))
        shape.line(to: NSPoint(x: 55,y: 51))
        NSColor.white.setStroke()
        shape.stroke()
        let grade = NSBezierPath()
        grade.lineWidth = 8
        grade.lineCapStyle = .round
        grade.lineJoinStyle = .round
        grade.move(to: NSPoint(x: 44,y: 38))
        grade.line(to: NSPoint(x: 55,y: 27))
        grade.line(to: NSPoint(x: 78,y: 52))
        NSColor(srgbRed: 0.47, green: 0.95, blue: 0.76, alpha: 1).setStroke()
        grade.stroke()
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        let path = directory.appendingPathComponent("icon_\(width)x\(width)\(suffix).png")
        try image.representation(using: .png, properties: [:])!.write(to: path, options: .withoutOverwriting)
    }
}
