import AppKit
import CoreGraphics
import Foundation

struct Theme {
    let bgTop: UInt32
    let bgBottom: UInt32
    let border: UInt32
    let glyph: UInt32
}

struct IconSpec {
    let id: String
    let label: String
    let symbol: String
    let pointSize: CGFloat
    let offsetX: CGFloat
    let offsetY: CGFloat
    let light: Theme
    let dark: Theme
}

func nsColor(_ hex: UInt32, alpha: CGFloat = 1.0) -> NSColor {
    let r = CGFloat((hex >> 16) & 0xFF) / 255.0
    let g = CGFloat((hex >> 8) & 0xFF) / 255.0
    let b = CGFloat(hex & 0xFF) / 255.0
    return NSColor(srgbRed: r, green: g, blue: b, alpha: alpha)
}

func makeRGBBitmap(width: Int, height: Int) -> (NSBitmapImageRep, CGContext) {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: width,
        pixelsHigh: height,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .calibratedRGB,
        bytesPerRow: width * 4,
        bitsPerPixel: 32
    )!
    // Re-tag as sRGB by building a fresh CGContext directly.
    let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!
    let ctx = CGContext(
        data: rep.bitmapData,
        width: width,
        height: height,
        bitsPerComponent: 8,
        bytesPerRow: rep.bytesPerRow,
        space: colorSpace,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    )!
    return (rep, ctx)
}

func drawIcon(ctx: CGContext, spec: IconSpec, theme: Theme, size: CGFloat, clipOuterRadius: CGFloat?) {
    ctx.saveGState()
    let fullRect = CGRect(x: 0, y: 0, width: size, height: size)

    if let r = clipOuterRadius {
        let clipPath = CGPath(roundedRect: fullRect, cornerWidth: r, cornerHeight: r, transform: nil)
        ctx.addPath(clipPath)
        ctx.clip()
    }

    // Subtle vertical gradient (top -> bottom; CoreGraphics origin is bottom-left)
    let colorSpace = CGColorSpace(name: CGColorSpace.sRGB)!
    let grad = CGGradient(
        colorsSpace: colorSpace,
        colors: [nsColor(theme.bgBottom).cgColor, nsColor(theme.bgTop).cgColor] as CFArray,
        locations: [0.0, 1.0]
    )!
    ctx.drawLinearGradient(
        grad,
        start: CGPoint(x: size / 2, y: 0),
        end: CGPoint(x: size / 2, y: size),
        options: []
    )

    // Soft inner stroke sized to stay crisp after Anywhere's 8pt corner clip (32px @4x)
    let scale = size / 120.0
    let inset = 1.5 * scale
    let strokeW = 1.5 * scale
    let innerRadius = 30.5 * scale
    let innerRect = fullRect.insetBy(dx: inset, dy: inset)
    let borderPath = CGPath(roundedRect: innerRect, cornerWidth: innerRadius, cornerHeight: innerRadius, transform: nil)
    ctx.addPath(borderPath)
    ctx.setStrokeColor(nsColor(theme.border).cgColor)
    ctx.setLineWidth(strokeW)
    ctx.strokePath()

    // Draw SF Symbol optically centered
    let scaleRatio = scale
    var cfg = NSImage.SymbolConfiguration(pointSize: spec.pointSize * scaleRatio, weight: .semibold)
    if spec.id == "Drive-Suite" || spec.id == "Reject-All" {
        cfg = cfg.applying(NSImage.SymbolConfiguration(hierarchicalColor: nsColor(theme.glyph)))
    } else {
        cfg = cfg.applying(NSImage.SymbolConfiguration(paletteColors: [nsColor(theme.glyph)]))
    }
    guard let baseImg = NSImage(systemSymbolName: spec.symbol, accessibilityDescription: spec.label),
          let symImg = baseImg.withSymbolConfiguration(cfg) else {
        fatalError("Missing SF Symbol: \(spec.symbol)")
    }

    let repSize = symImg.size
    // Fit nicely inside 70% box while preserving aspect ratio
    let maxBox = size * 0.62
    let ratio = min(maxBox / repSize.width, maxBox / repSize.height)
    let drawW = repSize.width * ratio
    let drawH = repSize.height * ratio
    let drawRect = CGRect(
        x: (size - drawW) / 2.0 + spec.offsetX * scale,
        y: (size - drawH) / 2.0 + spec.offsetY * scale,
        width: drawW,
        height: drawH
    )

    let nsCtx = NSGraphicsContext(cgContext: ctx, flipped: false)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = nsCtx
    symImg.draw(in: drawRect, from: .zero, operation: .sourceOver, fraction: 1.0)
    NSGraphicsContext.restoreGraphicsState()

    ctx.restoreGState()
}

func saveOpaqueRGBPNG(cgImage: CGImage, to url: URL) throws {
    // Strip alpha channel so PNGs are compact, opaque RGB (no white/black halo on clip).
    let w = cgImage.width
    let h = cgImage.height
    let cs = CGColorSpace(name: CGColorSpace.sRGB)!
    let ctx = CGContext(
        data: nil,
        width: w,
        height: h,
        bitsPerComponent: 8,
        bytesPerRow: w * 4,
        space: cs,
        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
    )!
    ctx.draw(cgImage, in: CGRect(x: 0, y: 0, width: w, height: h))
    let rgbImg = ctx.makeImage()!
    let rep = NSBitmapImageRep(cgImage: rgbImg)
    let data = rep.representation(using: .png, properties: [:])!
    try data.write(to: url)
}

func drawText(_ text: String, at point: CGPoint, font: NSFont, color: NSColor) {
    let attrs: [NSAttributedString.Key: Any] = [
        .font: font,
        .foregroundColor: color,
    ]
    NSAttributedString(string: text, attributes: attrs).draw(at: point)
}

let specs: [IconSpec] = [
    IconSpec(
        id: "AI-Suite", label: "AI · 专线", symbol: "sparkles",
        pointSize: 55, offsetX: 0, offsetY: 0.5,
        light: Theme(bgTop: 0xEEF2FF, bgBottom: 0xE5ECFF, border: 0xC7D2FE, glyph: 0x3B5BDB),
        dark:  Theme(bgTop: 0x1B223B, bgBottom: 0x151B30, border: 0x2E3B68, glyph: 0x849FFA)
    ),
    IconSpec(
        id: "Drive-Suite", label: "网盘 · Drive", symbol: "externaldrive.fill.badge.icloud",
        pointSize: 52, offsetX: 0.5, offsetY: 0,
        light: Theme(bgTop: 0xFDF6EC, bgBottom: 0xF8EEDD, border: 0xEED6B3, glyph: 0xC6761A),
        dark:  Theme(bgTop: 0x2C2217, bgBottom: 0x231B12, border: 0x4D3B27, glyph: 0xF2B35E)
    ),
    IconSpec(
        id: "Pinned-Proxy", label: "主力 · 固定", symbol: "paperplane.fill",
        pointSize: 50, offsetX: -1.5, offsetY: -1.0,
        light: Theme(bgTop: 0xECF6FA, bgBottom: 0xE2F0F6, border: 0xB9DFEE, glyph: 0x0E7490),
        dark:  Theme(bgTop: 0x162831, bgBottom: 0x112028, border: 0x264656, glyph: 0x56C2DF)
    ),
    IconSpec(
        id: "Reject-All", label: "拦截 · 净化", symbol: "shield.lefthalf.filled",
        pointSize: 54, offsetX: 0, offsetY: 0,
        light: Theme(bgTop: 0xFDF0EF, bgBottom: 0xF8E5E3, border: 0xF0C4C0, glyph: 0xC64138),
        dark:  Theme(bgTop: 0x2E1B1A, bgBottom: 0x241514, border: 0x522F2D, glyph: 0xF28379)
    ),
    IconSpec(
        id: "Direct-All", label: "直连 · 国内", symbol: "bolt.fill",
        pointSize: 54, offsetX: 0, offsetY: 0,
        light: Theme(bgTop: 0xECF8F2, bgBottom: 0xE1F2E9, border: 0xB9E4CE, glyph: 0x1B8354),
        dark:  Theme(bgTop: 0x152A21, bgBottom: 0x10211A, border: 0x264C3B, glyph: 0x58CE97)
    ),
    IconSpec(
        id: "Global-Proxy", label: "代理 · 国际", symbol: "globe.americas.fill",
        pointSize: 54, offsetX: 0, offsetY: 0,
        light: Theme(bgTop: 0xF3F4F6, bgBottom: 0xE9ECF0, border: 0xD4D9E1, glyph: 0x475569),
        dark:  Theme(bgTop: 0x20252E, bgBottom: 0x191D25, border: 0x363F4F, glyph: 0xA1B2C9)
    ),
]

let args = CommandLine.arguments
guard args.count >= 3 else {
    fputs("Usage: swift gen_icons.swift <icons_dir> <preview_png>\n", stderr)
    exit(2)
}
let iconsDir = URL(fileURLWithPath: args[1], isDirectory: true)
let previewPath = URL(fileURLWithPath: args[2])
try FileManager.default.createDirectory(at: iconsDir, withIntermediateDirectories: true)

for spec in specs {
    for (suffix, theme) in [("light", spec.light), ("dark", spec.dark)] {
        let (rep, ctx) = makeRGBBitmap(width: 120, height: 120)
        drawIcon(ctx: ctx, spec: spec, theme: theme, size: 120, clipOuterRadius: nil)
        let img = ctx.makeImage()!
        _ = rep
        let outURL = iconsDir.appendingPathComponent("\(spec.id)-\(suffix).png")
        try saveOpaqueRGBPNG(cgImage: img, to: outURL)
        let fsize = (try FileManager.default.attributesOfItem(atPath: outURL.path)[.size] as? Int) ?? 0
        print("Wrote \(outURL.lastPathComponent) (\(fsize) bytes)")
    }
}

// Render dual-theme preview sheet showing BOTH large (96px) and real Anywhere list-row (30pt @2x = 60px) previews
let pw = 1080
let ph = 560
let (pRep, pCtx) = makeRGBBitmap(width: pw, height: ph)

// Light half (top)
pCtx.setFillColor(nsColor(0xFFFFFF).cgColor)
pCtx.fill(CGRect(x: 0, y: ph / 2, width: pw, height: ph / 2))
// Dark half (bottom)
pCtx.setFillColor(nsColor(0x1C1C1E).cgColor)
pCtx.fill(CGRect(x: 0, y: 0, width: pw, height: ph / 2))
// Hairline divider
pCtx.setFillColor(nsColor(0xD1D5DB).cgColor)
pCtx.fill(CGRect(x: 0, y: ph / 2 - 1, width: pw, height: 2))

let nsPCtx = NSGraphicsContext(cgContext: pCtx, flipped: false)
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = nsPCtx

let titleFont = NSFont.systemFont(ofSize: 16, weight: .semibold)
let labelFont = NSFont.systemFont(ofSize: 13, weight: .medium)
let subFont = NSFont.systemFont(ofSize: 11, weight: .regular)

drawText("浅色模式（Light Mode）— 上排放大检视 96px，下排实寸 30pt@2x（圆角 8pt）", at: CGPoint(x: 36, y: 520), font: titleFont, color: nsColor(0x111827))
drawText("深色模式（Dark Mode）— 上排放大检视 96px，下排实寸 30pt@2x（圆角 8pt）", at: CGPoint(x: 36, y: 240), font: titleFont, color: nsColor(0xF3F4F6))

let colW = (CGFloat(pw) - 72.0) / CGFloat(specs.count)
for (i, spec) in specs.enumerated() {
    let cx = 36.0 + colW * CGFloat(i) + colW / 2.0

    // Light large 96x96 (clip radius 96 * 8 / 30 = 25.6)
    pCtx.saveGState()
    pCtx.translateBy(x: cx - 48, y: 396)
    drawIcon(ctx: pCtx, spec: spec, theme: spec.light, size: 96, clipOuterRadius: 25.6)
    pCtx.restoreGState()

    // Light real 30pt@2x = 60x60 (clip radius 16)
    pCtx.saveGState()
    pCtx.translateBy(x: cx - 30, y: 318)
    drawIcon(ctx: pCtx, spec: spec, theme: spec.light, size: 60, clipOuterRadius: 16.0)
    pCtx.restoreGState()

    let lw = NSAttributedString(string: spec.label, attributes: [.font: labelFont]).size().width
    drawText(spec.label, at: CGPoint(x: cx - lw / 2, y: 294), font: labelFont, color: nsColor(0x374151))

    // Dark large 96x96
    pCtx.saveGState()
    pCtx.translateBy(x: cx - 48, y: 116)
    drawIcon(ctx: pCtx, spec: spec, theme: spec.dark, size: 96, clipOuterRadius: 25.6)
    pCtx.restoreGState()

    // Dark real 30pt@2x = 60x60
    pCtx.saveGState()
    pCtx.translateBy(x: cx - 30, y: 38)
    drawIcon(ctx: pCtx, spec: spec, theme: spec.dark, size: 60, clipOuterRadius: 16.0)
    pCtx.restoreGState()

    drawText(spec.label, at: CGPoint(x: cx - lw / 2, y: 14), font: labelFont, color: nsColor(0xE5E7EB))
}

_ = subFont
NSGraphicsContext.restoreGraphicsState()

let previewImg = pCtx.makeImage()!
_ = pRep
try saveOpaqueRGBPNG(cgImage: previewImg, to: previewPath)
print("Wrote preview: \(previewPath.path)")
